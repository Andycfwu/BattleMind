"""Phase 8C. Two new deterministic local rivals and a crossed roster schedule."""
from contextlib import contextmanager
from dataclasses import replace

from battlemind import competitive, runner
from battlemind.environment import ROOT
from battlemind.heuristic import attack_score, hp_fraction
from battlemind.planning import panel
from battlemind.planning.models import validate
from battlemind.schema import DecisionSnapshot
from battlemind.tactics import candidates, revealed_threat
from .live_search import LiveSearch, Bundle, VALUE, TRAINING, WEIGHTS, HEAD, PRIOR, OUT, q, load_head
from .phase6_collect import packs
from .phase7_budget import read

ARMS = ("neural-tactical", VALUE)
PACKS = ("dev1", "transfer")
FOES = ("tempo", "pivot", "finisher", "relay")


class Rival:
    """Finisher commits to damage. Relay rotates out of revealed threats."""
    def __init__(self, name):
        if name not in FOES[2:]:
            raise ValueError("Unknown rival")
        self.name = name
        self.version = name+"-1"

    def choose(self, obs: DecisionSnapshot):
        validate(obs)
        if not obs.legal_actions:
            raise ValueError("Empty request")
        if len(obs.legal_actions) == 1:
            return obs.legal_actions[0].id
        user, = (p for p in obs.own_team if p.active)
        foe = next((p for p in obs.opponent_revealed if p.active and p.health.current), None)
        reserve = {p.slot: p for p in obs.own_team}
        recent = any(e.kind == "switch" and e.actor and e.actor.startswith("own:")
                     and e.turn > 0 and obs.turn-e.turn <= 2 for e in obs.public_history)
        relay = self.name == "relay"
        disabled = user.status in ("slp", "frz")
        options = {x.action: x for x in candidates(obs)}
        danger = (revealed_threat(foe, user)[0] or 0.) if foe else 0.

        def score(a):
            if a.kind == "switch":
                member = reserve[a.team_slot]
                risk = (revealed_threat(foe, member)[0] or 0.) if foe else 0.
                pressure = max((attack_score(m, member, foe) for m in member.moves), default=0.)
                value = pressure/500 + .5*(hp_fraction(member) or 0.) - risk
                if member.status in ("slp", "frz"):
                    value -= 2
                if obs.request_kind == "forced_switch" or disabled:
                    return 3+value
                if relay and not recent and danger-risk >= .20:
                    return 1.1+value
                return -10.
            if a.kind == "engine":
                return -2.
            tactic = options.get(a.id)
            if not tactic:
                return attack_score(a.move_id, user, foe)/500
            if tactic.damage:
                d = tactic.damage
                cost = (hp_fraction(user) or 0.) if a.move_id in ("explosion", "selfdestruct") else 0.
                return min(1., d.expected_hp) + 1.5*(d.ko_low or 0.) - cost
            if relay and tactic.effect in ("sleep", "paralyze", "recover", "setup"):
                return .8*tactic.utility
            return -.1

        return max(obs.legal_actions, key=score).id


@contextmanager
def registered():
    """Install only the new names in the dedicated sequential worker."""
    names, extended, old = runner.NEURAL_NAMES, runner.EXTENDED, runner.RESERVED
    factory, load, rival, replay = competitive.Agent, competitive.load_models, panel.Rival, competitive.EXTENDED
    if VALUE in names or set(old).intersection(FOES[2:]):
        raise RuntimeError("Nested transfer registration")

    def build(requested):
        requested = tuple(requested)
        if VALUE not in requested:
            return load(requested)
        if len(requested) != 2 or requested[0] != VALUE or requested[1] not in FOES:
            raise ValueError("Unexpected pairing")
        models, metadata = load(["plan-adaptive"])
        head = load_head(OUT/"learn", HEAD)["public"]
        net = q.load(PRIOR/"q.json", WEIGHTS, TRAINING)
        metadata["search"] = dict(method=VALUE, version=1, switch=HEAD, updates=False, weights=WEIGHTS)
        return Bundle(models, head, net), metadata

    try:
        runner.NEURAL_NAMES = names + (VALUE,)
        runner.EXTENDED, competitive.EXTENDED = extended + (VALUE,), replay + (VALUE,)
        runner.RESERVED = old + FOES[2:]
        panel.Rival = lambda name: Rival(name) if name in FOES[2:] else rival(name)
        competitive.load_models = build
        competitive.Agent = lambda name, m: LiveSearch(name, m) if name == VALUE else factory(name, m)
        yield
    finally:
        runner.NEURAL_NAMES, runner.EXTENDED, runner.RESERVED = names, extended, old
        competitive.Agent, competitive.load_models, panel.Rival, competitive.EXTENDED = factory, load, rival, replay


def teams():
    return dict(dev1=tuple(packs()["dev1"]),
                transfer=tuple(f"diagnostics/transfer_teams/roster-{i}.txt" for i in range(1, 5)))


def schedule():
    base = runner.RunConfig(**read(ROOT/"configs/competitive.json"))
    if (base.format, base.battles, base.concurrency, base.port, base.showdown, base.timeout,
            base.run_timeout, base.turn_cap, base.schedule_offset) != (
            "gen1ou", 24, 1, 8000, ".local/pokemon-showdown", 60, 600, 300, 0):
        raise ValueError("Changed local limits")
    for j, foe in enumerate(FOES):
        for i, (pack, paths) in enumerate(teams().items()):
            for arm in ARMS[::(-1)**(i+j)]:
                cfg = replace(base, teams=paths, agent_a=arm, agent_b=foe, seed=8300)
                cfg.validate()
                yield f"{pack}-{foe}-{arm}", pack, foe, cfg
