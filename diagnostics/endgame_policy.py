"""Phase 8E opt-in experiment. Adjust projected values only, never the Q network's inputs."""
from contextlib import contextmanager
from dataclasses import replace
from time import monotonic

import torch

from battlemind import competitive, runner
from battlemind.environment import ROOT
from battlemind.planning.models import REPLIES, validate
from battlemind.schema import DecisionSnapshot
from .endgame_model import Leaves, load
from .endgame_results import BASE, NEW, FOES, PACKS
from .live_search import Bundle, VALUE, correct
from .phase6_collect import packs
from .phase7_budget import read
from .phase7_replay import plan
from .qvalue_data import inputs
from .transfer_panel import registered as original, teams


class Endgame:
    def __init__(self, bundle, correction):
        if not isinstance(bundle, Bundle) or correction.kind != "capacity":
            raise ValueError("Expected Phase 8E bundle")
        self.version = NEW+"-v1"
        self.frozen = bundle
        forecasts = bundle.models.forecasts
        self.models = replace(bundle.models, forecasts=replace(forecasts, value=Leaves(forecasts.value, correction)))

    @torch.inference_mode()
    def act(self, obs: DecisionSnapshot):
        start = monotonic()
        validate(obs)
        d = plan(obs, self.models, self.frozen.head)
        values = None
        if d.budget in ("light", "broad"):
            p = [d.planning.replies[k] for k in REPLIES]
            x = inputs(obs, list(d.planning.backed), p, d.signal.entropy, self.frozen.models)
            values = self.frozen.net(torch.tensor(x, dtype=torch.float32)).tolist()
        result = replace(correct(d, VALUE, values), method=NEW)
        if result.chosen_action not in {a.id for a in obs.legal_actions}:
            raise ValueError("Illegal 8E choice")
        if d.planning.nodes > 15 or monotonic()-start >= 2:
            raise TimeoutError("8E search budget")
        return result


@contextmanager
def registered(checkpoint, expected, training, enabled):
    """Extend only the isolated sequential process. Replay reloads the checked artifact."""
    with original():
        if not enabled:
            yield
            return
        names, extended, replay = runner.NEURAL_NAMES, runner.EXTENDED, competitive.EXTENDED
        factory, build = competitive.Agent, competitive.load_models

        def loader(requested):
            req = tuple(requested)
            if NEW not in req:
                return build(req)
            if len(req)!=2 or req[0]!=NEW or req[1] not in FOES:
                raise ValueError("Invalid endgame pairing")
            bundle, meta = build((BASE,req[1]))
            correction = load(checkpoint, expected, training)["capacity"]
            meta["search"].update(method=NEW, endgame=expected)
            return (bundle, correction), meta

        try:
            runner.NEURAL_NAMES = names+(NEW,)
            runner.EXTENDED, competitive.EXTENDED = extended+(NEW,), replay+(NEW,)
            competitive.load_models = loader
            competitive.Agent = lambda name,m: Endgame(*m) if name == NEW else factory(name,m)
            yield
        finally:
            runner.NEURAL_NAMES, runner.EXTENDED, competitive.EXTENDED = names, extended, replay
            competitive.Agent, competitive.load_models = factory, build


def schedule(enabled):
    base = runner.RunConfig(**read(ROOT/"configs/competitive.json"))
    if (base.format, base.battles, base.concurrency, base.port, base.showdown, base.timeout,
            base.run_timeout, base.turn_cap, base.schedule_offset) != (
            "gen1ou", 24, 1, 8000, ".local/pokemon-showdown", 60, 600, 300, 0):
        raise ValueError("Changed limits")
    arms = (BASE, NEW) if enabled else (BASE,)
    paths = (tuple(packs()["dev2"]), teams()["transfer"])
    for j, foe in enumerate(FOES):
        for i, pack in enumerate(PACKS):
            for arm in arms[::(-1)**(i+j)]:
                cfg = replace(base, teams=paths[i], agent_a=arm, agent_b=foe, seed=8500)
                cfg.validate()
                yield f"{pack}-{foe}-{arm}", pack, cfg
