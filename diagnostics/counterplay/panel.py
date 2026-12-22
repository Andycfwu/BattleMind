"""Frozen local schedule and two reserved, observer-only opponents."""
from dataclasses import dataclass, replace
from itertools import product

from battlemind import runner
from battlemind.environment import ROOT, inspect_server
from battlemind.heuristic import hp_fraction
from battlemind.planning.models import validate
from battlemind.qualify import fingerprints
from battlemind.tactics import candidates
from ..live_search import VALUE
from ..phase6_collect import packs
from ..transfer_panel import FOES, teams
from .budget import LIMITS, read
from .contracts import MAIN, OUTSIDE

PILOT = ("dev2","transfer")
FIT = ("fit1","fit2","fit3","fit4")
FINAL = ("new1","new2","new3","new4")
NOVEL = ("reserve-trader","reserve-preserver")
ARMS = ("one-override",VALUE,"neural-tactical")
TRIAL = {MAIN:"random-disagreement", OUTSIDE:"random-outside"}


class Reserved:
    """Trade while ahead, or prioritize preserving a healthy late-game cleaner."""
    def __init__(self, name):
        if name not in NOVEL:
            raise ValueError("Unknown reference")
        self.trade = name == NOVEL[0]
        self.version = name+"-v1"

    def choose(self, obs):
        validate(obs)
        options = candidates(obs)
        if not options:
            from battlemind.heuristic import Gen1HeuristicAgent
            return Gen1HeuristicAgent().choose(obs)
        team = {p.slot:p for p in obs.own_team if p.health.current}
        lead = len(team) - sum(p.health.current>0 for p in obs.opponent_revealed) - (obs.opponent_unseen or 0)
        active = next(p for p in obs.own_team if p.active)
        hp = hp_fraction(active) or 0.
        recent = any(e.kind=="switch" and e.actor and e.actor.startswith("own:")
                     and 0<e.turn and obs.turn-e.turn<=2 for e in obs.public_history)

        def score(t):
            risk = t.incoming_ko or 0.
            if t.effect in ("switch","replacement"):
                target = team[int(t.action.split(":")[1])]
                if t.effect=="replacement" or active.status in ("slp","frz"):
                    return 3 + t.utility
                if recent or self.trade or target.status in ("slp","frz"):
                    return -5.
                return t.utility + .25*hp - .35*risk
            if t.action in ("move:explosion","move:selfdestruct"):
                return t.utility + (.80 if self.trade and lead>0 else -.4)
            if self.trade:
                return t.utility + .25*bool(t.damage) + .20*bool(t.effect=="sleep")
            return t.utility + .35*bool(t.healing) - .55*risk*hp + .18*bool(t.effect=="paralyze")

        return max(options,key=score).action


def rosters():
    return {**packs(), "transfer":teams()["transfer"],
            **{k:[f"diagnostics/counterplay/reserved/{k}-{i}.txt" for i in range(1,5)] for k in FINAL}}


def qualify():
    paths = [ROOT/p for group in rosters().values() for p in group]
    engine = ROOT/".local/pokemon-showdown"
    env = inspect_server(engine,paths,8000)
    info = fingerprints(paths,engine)["teams"]
    if len(info)!=80 or len({tuple(t["roster"]) for t in info})!=80:
        raise ValueError("Repeated or missing rosters")
    overlap = max(len(set(r["roster"]) & set(q["roster"]))
                  for i,r in enumerate(info[64:],64) for q in info[:i])
    if overlap>4:
        raise ValueError("Final roster near-copy")
    return dict(versions=env["versions"], rosters=len(info), max_overlap=overlap,
                reserved=info[64:], rivals=NOVEL)


@dataclass(frozen=True)
class Cell:
    name: str
    split: str
    pack: str
    cycle: int
    config: runner.RunConfig


def layout(phase):
    if phase=="9a":
        for pack,foe in product(PILOT,FOES):
            yield "pilot",pack,foe,0,TRIAL[MAIN]
    elif phase=="9b":
        for split, group, repeats in (("fit",FIT,8),("select",("dev1",),8),
                                       ("test",("dev2","dev3"),8),("outside",FIT,2)):
            for cycle, pack, foe in product(range(repeats),group,FOES):
                yield split,pack,foe,cycle,TRIAL[OUTSIDE if split=="outside" else MAIN]
    elif phase=="9c":
        for cycle,pack,foe in product(range(3),FINAL,FOES[:2]+NOVEL):
            for j in range(3):
                yield "final",pack,foe,cycle,ARMS[(j+cycle)%3]
    else:
        raise ValueError("Unknown phase")


def schedule(phase):
    base = runner.RunConfig(**read(ROOT/"configs/competitive.json"))
    if (base.format,base.concurrency,base.battles,base.port,base.turn_cap,base.timeout,
            base.run_timeout,base.showdown,base.schedule_offset)!=(
            "gen1ou",1,24,8000,300,60,600,".local/pokemon-showdown",0):
        raise ValueError("Wrong limits")
    table = rosters()
    first = {"9a":910000,"9b":920000,"9c":930000}[phase]
    cells = []
    for i,(split,pack,foe,cycle,agent) in enumerate(layout(phase)):
        cfg = replace(base,teams=tuple(table[pack]),agent_a=agent,agent_b=foe,seed=first+i)
        cells.append(Cell(f"cell{i:03d}",split,pack,cycle,cfg))
    if len(cells)*24!=LIMITS[phase][0]:
        raise ValueError("Unbalanced allocation")
    return cells
