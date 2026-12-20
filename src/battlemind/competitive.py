"""Frozen Phase 3D agents. Only immutable observations cross the decision boundary."""
from dataclasses import asdict, dataclass
import json
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
import torch

from .action_features import encode_menu
from .action_policy import Encoder, distribution, restore
from .environment import ROOT, sha256
from .event_net import Batch, EventNet, Vocabulary, priors
from .event_pilot import CONTROL
from .event_scale import DATA, active, rerank
from .schema import DecisionSnapshot, snapshot_from_dict
from .adapter import resolve_action
from .planning import SEARCH
from .planning.panel import EXTENDED

if TYPE_CHECKING:
    from .move_belief import Table
    from .projection import Guidance
    from .planning.models import Forecasts
    from .planning.sequence import Replies

EVENT_HASH = "0da7b60eccaffc32b5d81d2b827efe9c008ecaa92566147dd72a258cfbce1432"
NAMES = ("neural-3b", "neural-count", "neural-history")
GUIDED = ("neural-tactical","neural-value","neural-frequency","neural-belief")


def checked(path, digest):
    if sha256(path) != digest:
        raise ValueError(f"Artifact hash mismatch: {path.name}")
    return json.loads(path.read_bytes())


def event_net(record, source):
    if (record["version"] != "public-event-2" or record["history"] is not True
            or record["source"] != source or record["data"] != DATA):
        raise ValueError("Incompatible public-event model")
    ids, tokens = record["species"], record["events"]
    for table in (ids, tokens):
        if sorted(table.values()) != list(range(1,len(table)+1)):
            raise ValueError("Invalid vocabulary")
    net = EventNet(torch.ones(len(ids)+1,len(tokens)+1), True)
    weights = {k:torch.tensor(v) for k,v in record["weights"].items()}
    if any(v.dtype != torch.float32 or not v.isfinite().all() for v in weights.values()):
        raise ValueError("Invalid event parameters")
    net.load_state_dict(weights, strict=True)
    return net.eval().requires_grad_(False)


@dataclass(frozen=True)
class Models:
    encoder: Encoder
    actors: tuple
    ids: dict
    events: dict
    history: tuple
    counts: torch.Tensor | None
    guidance: "Guidance | None" = None
    beliefs: "Table | None" = None
    forecasts: "Forecasts | None" = None
    responses: "Replies | None" = None


def load_models(names):
    torch.set_num_threads(1)
    root = ROOT/"runs/action-phase3b-1"
    meta = checked(root/"hashes.json", CONTROL)
    for key,h in meta["source"].items():
        if sha256(ROOT/key.replace(chr(92), "/")) != h:
            raise ValueError(f"Changed 3B source: {key}")
    actors, history = [], []
    for seed in (42,43,44):
        file = f"full-{seed}.json"
        vocab, net = restore(root/file, meta["artifacts"][file])
        actors.append(net)
    ids, events, counts = {}, {}, None
    provenance = {"actor_manifest": CONTROL, "torch": str(torch.__version__), "threads": 1,
                  "updates": False, "tie": "first legal maximum"}
    if set(names).intersection(NAMES[1:]):
        root = ROOT/"runs/action-phase3c2-1"
        hashes = checked(root/"hashes.json", EVENT_HASH)
        source = sha256(Path(__file__).with_name("event_net.py"))
        if any(sha256(Path(__file__).with_name(k)) != h for k,h in hashes.items() if k.endswith(".py")):
            raise ValueError("Changed event source")
        provenance.update(event_manifest=EVENT_HASH, weight=.25, floor=.0001)
        for seed in (42,43,44):
            file = f"history-{seed}.json"
            d = checked(root/file, hashes[file])
            if ids and (ids != d["species"] or events != d["events"]):
                raise ValueError("Event vocabulary mismatch")
            ids, events = d["species"], d["events"]
            history.append(event_net(d, source))
        if "neural-count" in names:
            # Only aggregate counts are passed to the agent. No training rows or metadata.
            path = ROOT/"datasets/events-3c2-1/events.jsonl"
            if sha256(path) != DATA:
                raise ValueError("Unexpected event data")
            with path.open("rb") as handle:
                games = [rows for _,part,rows in map(json.loads,handle) if part=="fit"]
            words = Vocabulary(games)
            if words.events != events or words.ids != ids:
                raise ValueError("Count vocabulary mismatch")
            counts = priors(Batch(games, words), words)[1]
            provenance.update(count_source=DATA, pseudo_count=20)
    planning = bool(set(names).intersection(SEARCH + EXTENDED))
    if planning or set(names).intersection(GUIDED):
        from .tactics import VERSION
        provenance.update(tactics=VERSION, neutral_level=100, interpretation="legal preference weights")
    guidance = None
    if set(names).intersection(GUIDED[1:]):
        from .projection import PREDICTOR_SHA256, VALUE_SHA256, VERSION, load
        guidance = load()
        provenance.update(projection=VERSION, value_sha256=VALUE_SHA256,
                          switch_predictor_sha256=PREDICTOR_SHA256)
    beliefs = None
    if planning or set(names).intersection(GUIDED[2:]):
        from .move_belief import CATALOG, FIT, VERSION, load
        beliefs = load()
        provenance.update(belief=VERSION, fit_sha256=FIT, support_sha256=CATALOG)
    forecasts = None
    if planning:
        from .planning.search import load as load_planner
        forecasts, provenance["planning"] = load_planner()
    responses = None
    if set(names).intersection(EXTENDED):
        from .planning.adaptive import load as load_corrections
        responses, provenance["response_correction"] = load_corrections()
    return Models(Encoder(vocab),tuple(actors),ids,events,tuple(history),counts,guidance,beliefs,
                  forecasts,responses), provenance


@dataclass(frozen=True)
class Decision:
    chosen_action: str
    route: str
    base: dict[str,float]
    probabilities: dict[str,float]


class Agent:
    def __init__(self, name, models):
        if name not in NAMES + GUIDED + SEARCH + EXTENDED or not isinstance(models, Models):
            raise ValueError("Frozen neural weights required")
        self.name, self.models = name, models
        self.version = name+"-v1"
        self.last = None

    @torch.inference_mode()
    def act(self, obs: DecisionSnapshot):
        menu = encode_menu(obs)
        m = self.models
        route, base = distribution(obs, m.encoder, m.actors)
        p = base
        if obs.request_kind == "move":
            pair = active(obs)
            prior = self.last
            if prior and obs.turn <= prior[0]:
                raise ValueError("Duplicate or out-of-order move request")
            self.last = obs.turn, pair
            if route == "neural" and self.name in NAMES[1:]:
                tokens = [c.token for c in menu]
                if any(s not in m.ids for s in pair) or any(t not in m.events for t in tokens):
                    route = "unsupported-menu"
                elif obs.turn != 1 and (not prior or prior[0] != obs.turn-1):
                    route = "missing-previous"
                else:
                    prev = ("start","start") if obs.turn == 1 else prior[1]
                    x = torch.tensor([[*(m.ids.get(s,0) for s in (*pair,*prev)),min(obs.turn-1,60)]])
                    if self.name == "neural-count":
                        q = m.counts[x[0,0],x[0,1]]
                    else:
                        q = torch.stack([n(x).softmax(1)[0] for n in m.history]).mean(0)
                    p = rerank(base,tokens,q.numpy(),m)
                    route = self.name
        if not np.isfinite(p).all() or np.any(p < 0) or not np.isclose(p.sum(),1):
            raise ValueError("Invalid neural choice probabilities")
        ids = [c.id for c in menu]
        original = Decision(ids[int(p.argmax())],route,dict(zip(ids,map(float,base),strict=True)),
                            dict(zip(ids,map(float,p),strict=True)))
        if self.name in EXTENDED:
            from .guided import decide as tactical
            from .planning.adaptive import decide
            return decide(obs,tactical(obs,original,"neural-tactical",m),self.name,m)
        if self.name in SEARCH:
            from .guided import decide as tactical
            from .planning.search import decide
            return decide(obs,tactical(obs,original,"neural-tactical",m),self.name,m)
        if self.name in GUIDED:
            from .guided import decide
            return decide(obs,original,self.name,m)
        return original


def replay(rows, names, models):
    if set(names.values()).intersection(SEARCH + EXTENDED):
        from .planning.bridge import local_worker
        with local_worker():
            return _replay(rows, names, models)
    return _replay(rows, names, models)


def _replay(rows, names, models):
    agents = {}
    count = 0
    for row in rows:
        side = row["player"]
        if names[side] not in NAMES + GUIDED + SEARCH + EXTENDED:
            continue
        key = row["match"],side
        if key not in agents:
            agents[key] = Agent(names[side],models)
        obs = snapshot_from_dict(row["observation"])
        decision = agents[key].act(obs)
        if (decision.chosen_action != row["chosen_action"] or asdict(decision) != row["policy_evaluation"]
                or resolve_action(decision.chosen_action, obs, row["legal_mapping"]) != row["command"]):
            raise ValueError("Neural replay mismatch")
        count += 1
    return count


def audit_schedule(run, config, battles, events, rows, *, quarantine_clauses=False):
    """A planned challenger is not evidence of the observed engine side."""
    from collections import Counter
    from .runner import scheduled_match
    from .terminal_evidence import CLAUSE, validate_terminal

    if [b["match"] for b in battles] != list(range(config["battles"])):
        raise ValueError("Missing or repeated schedule slot")
    tags, roles = set(), Counter()
    excluded = []
    for battle in battles:
        i = battle["match"]
        attempts = [r for r in rows if r["match"] == i]
        if len(attempts) != battle.get("decisions", 0):
            raise ValueError("Decision count mismatch")
        if battle["status"] == "not_started":
            continue
        expected = scheduled_match(i+config.get("schedule_offset",0), len(config["teams"]))
        if (battle["team_indices"], battle["challenger"]) != expected:
            raise ValueError("Schedule mismatch")
        if battle["status"] != "completed":
            if battle["winner"] is not None:
                raise ValueError("Incomplete match has a winner")
            continue
        a,b = (battle["player_roles"][side] for side in ("a","b"))
        if {a,b} != {"p1","p2"} or not attempts or tags.intersection(battle["battle_tags"]):
            raise ValueError("Invalid roles, missing decisions or reused battle")
        tags.update(battle["battle_tags"])
        evidence = battle["engine_record"]
        if not evidence:
            raise ValueError("Missing terminal evidence")
        # audit_labels already validated the path, hash and exact label sequence.
        end = json.loads((run/evidence["path"]).read_bytes())
        scoped = [e for e in events if e.get("match") == i]
        try:
            validate_terminal(battle, end, scoped)
        except ValueError as error:
            # Never promote an unsupported terminal to a verified draw. This option
            # is exclusive to new descriptive comparisons, never training or legacy audits.
            if (not quarantine_clauses or str(error) != "terminal_identity_mismatch"
                    or battle["winner"] != "draw" or battle["battle_tags"] != [end["roomid"]]
                    or end["turns"] != battle["turns"] + 1 or end["log"].count(CLAUSE) != 1
                    or end["log"].count("|tie") != 1):
                raise
            # Legacy validation stopped at the turn mismatch. Quarantine only
            # that discrepancy, never a missing/conflicting client or engine
            # result. This original server cannot attest an instrumented build.
            from .acceptance import strict_json
            from .reporting import known_gen1_warning
            terminal = [e for e in scoped if e["kind"] == "terminal"]
            expected = {"a": "draw", "b": "draw"}
            log, inputs = end["log"], end.get("inputLog", [])
            public = [line for line in log if line.startswith("|turn|")]
            notices = [line for line in log if line.startswith(("|message|", "|-message|"))]
            clause = log.index(CLAUSE)
            if (battle.get("terminal_results") != expected or len(terminal) != 2
                    or {e["player"]: e["result"] for e in terminal} != expected
                    or any(e["turn"] != battle["turns"] for e in terminal)
                    or any(e["kind"] not in {"terminal", "submitted"} and not known_gen1_warning(e)
                           for e in scoped)
                    or end.get("winner") != "" or end.get("format") != "gen1ou"
                    or any(line.startswith("|win|") for line in log)
                    or [line for line in notices if "Endless Battle Clause" in line] != [CLAUSE]
                    or any("turn limit" in line.lower() for line in notices)
                    or not public or public != [f"|turn|{n}" for n in range(1, battle["turns"] + 1)]
                    or log.index(public[-1]) >= clause or log[clause+1:clause+3] != ["|", "|tie"]
                    or any(line not in {"", "|"} for line in log[clause+3:])
                    or len(inputs) < 3 or not inputs[0].startswith(">start ")
                    or not inputs[1].startswith(">player p1 ") or not inputs[2].startswith(">player p2 ")
                    or strict_json(inputs[0][7:]).get("formatid") != "gen1ou"
                    or end.get("p1") == end.get("p2")
                    or any(not end.get(side) or strict_json(inputs[j][11:]).get("name") != end[side]
                           for j, side in enumerate(("p1", "p2"), 1))
                    or any(not line.startswith((">p1 move ", ">p2 move ", ">p1 switch ", ">p2 switch "))
                           for line in inputs[3:])):
                raise ValueError("Conflicting clause evidence") from error
            excluded.append(i)
            continue
        if quarantine_clauses and CLAUSE in end["log"]:
            raise ValueError("Unexpected clause without turn discrepancy")
        roles[a] += 1
    return dict(verified_terminals=sum(roles.values()), observed_a_roles=dict(roles),
                **({"excluded_clause_turn_mismatch": excluded} if quarantine_clauses else {}))
