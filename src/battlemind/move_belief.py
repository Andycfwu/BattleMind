"""Frozen posterior over a uniformly selected still-hidden opposing move slot.

Only the aggregate fit partition and public single-move legality support are used.
A legal move need not be equipped, and possession is not a probability of use.
"""
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
import json
import math
from types import MappingProxyType
from typing import Mapping

from .action_features import category
from .damage import ATTACKS, estimate
from .environment import ROOT, sha256
from .schema import DecisionSnapshot
from .tactics import Tactic

HOME = ROOT/"runs/competitive-3e-4c-1"
FIT = "06927aee455836920e2b41528da47baa6becc714bc34f0fdb3d63fb47d1ffdd8"
CATALOG = "1e160523578f15d13168a63a3652fc57ef4c2ea2cbe43078a4a98ce56b0f2949"
VERSION = "public-slot-posterior-1"
UNKNOWN = "?"
EXCLUDED = frozenset({"transform","metronome","mimic","mirrormove"})
WAITS = frozenset({"fight","struggle","recharge"})


@dataclass(frozen=True, eq=False, slots=True)
class Table:
    support: Mapping[str,tuple[str,...]]
    sets: Mapping[str,tuple[tuple[frozenset[str],int],...]]
    global_counts: Mapping[str,int]
    dropped: int


@dataclass(frozen=True, slots=True)
class Posterior:
    probabilities: Mapping[str,float]
    support: int
    fallback: str | None


@dataclass(frozen=True, slots=True)
class Risk:
    mode: str
    species: str
    revealed: int
    support: int
    fallback: str | None
    unknown_mass: float
    damage_mass: float
    top_moves: dict[str,float]
    adjustment: dict[str,float]


def prepare(data: dict, catalog: dict) -> Table:
    if (data["version"] != "public-move-sets-1" or data["partition"] != "fit"
            or catalog["version"] != "gen1ou-single-move-support-1"):
        raise ValueError("Wrong belief schema or partition")
    support = {}
    for species, moves in catalog["moves"].items():
        if (not moves or sorted(set(moves)) != moves or UNKNOWN in moves
                or (EXCLUDED | WAITS).intersection(moves)):
            raise ValueError("Invalid public support")
        support[species] = tuple(moves)
    sets, total, dropped = {}, Counter(), 0
    for species, rows in data["sets"].items():
        local = []
        for moves, count in rows:
            if (type(count) is not int or count < 1 or not 1 <= len(moves) <= 4
                    or moves != sorted(set(moves))):
                raise ValueError("Invalid move-set record")
            if not set(moves).issubset(support.get(species,())):
                dropped += count
                continue
            local.append((frozenset(moves),count))
            for mid in moves:
                total[mid] += count
        sets[species] = tuple(local)
    if not total:
        raise ValueError("Empty belief table")
    return Table(MappingProxyType(support),MappingProxyType(sets),MappingProxyType(dict(total)),dropped)


def load() -> Table:
    fit = HOME/"moves-fit.json"
    catalog = HOME/"move-support.json"
    if sha256(fit) != FIT or sha256(catalog) != CATALOG:
        raise ValueError("Frozen belief data mismatch")
    return prepare(json.loads(fit.read_bytes()),json.loads(catalog.read_bytes()))


def _normalize(counts: dict[str,float]) -> dict[str,float]:
    total = sum(counts.values())
    if not math.isfinite(total) or total <= 0:
        raise ValueError("Invalid probability normalizer")
    return {k:v/total for k,v in counts.items()}


def _cap(p: dict[str,float], remaining: int) -> Mapping[str,float]:
    """Each named move can occupy at most one slot. Unknown aggregates many names."""
    rest = {k:v*.99 for k,v in p.items()}
    rest[UNKNOWN] = .01
    result = {}
    while rest:
        leftover = 1.-sum(result.values())
        weights = {k:v*leftover for k,v in _normalize(rest).items()}
        hits = [m for m,q in weights.items() if m != UNKNOWN and q > 1/remaining]
        if not hits:
            result.update(weights)
            break
        for mid in hits:
            result[mid] = 1/remaining
            del rest[mid]
    if (not math.isclose(sum(result.values()),1.) or
            any(not math.isfinite(x) or x < 0 for x in result.values())):
        raise ValueError("Malformed posterior")
    return MappingProxyType(result)


def infer(table: Table, species: str, revealed: tuple[str,...], mode: str) -> Posterior | None:
    return _infer(table,species,tuple(sorted(set(revealed)-WAITS)),mode)


@lru_cache(maxsize=4096)
def _infer(table: Table, species: str, revealed: tuple[str,...], mode: str) -> Posterior | None:
    if mode not in {"global","frequency","conditional"}:
        raise ValueError("Invalid posterior mode")
    known = frozenset(revealed)
    legal = table.support.get(species)
    if not legal or len(known) >= 4 or not known.issubset(legal):
        return None
    pool = [m for m in legal if m not in known]
    if not pool:
        return None
    p = _normalize({m:table.global_counts.get(m,0)+1 for m in pool})
    support, fallback = sum(table.global_counts.values()), None
    # Every distinct observed move counts once per actor. Filter co-occurrences
    # only after the species prior is built. Empty subsets back off exactly.
    if mode != "global":
        subsets = [frozenset()]
        if mode == "conditional" and known:
            subsets.append(known)
        for subset in subsets:
            counts = Counter()
            for moves,n in table.sets.get(species,()):
                if subset <= moves:
                    for m in moves-known:
                        counts[m] += n
            support = counts.total()
            if not support:
                fallback = fallback or ("frequency" if subset else "global")
                break
            p = _normalize({m:counts[m]+20.*p[m] for m in pool})
    return Posterior(_cap(p,4-len(known)),support,fallback)


def risk(obs: DecisionSnapshot, options: tuple[Tactic,...], table: Table, mode: str,
         switch_probability: float) -> Risk | None:
    if not isinstance(obs,DecisionSnapshot) or (obs.format,obs.schema_version) != ("gen1ou","1.1"):
        raise TypeError("Frozen Gen 1 observation required")
    if not math.isfinite(switch_probability) or not 0. <= switch_probability <= 1.:
        raise ValueError("Invalid switch probability")
    if category(obs) != "ordinary" or not options:
        return None
    if [a.action for a in options] != [a.id for a in obs.legal_actions]:
        raise ValueError("Changed threat menu")
    foe = next((p for p in obs.opponent_revealed if p.active),None)
    if foe and (foe.moves_complete or foe.hidden_moves is not None):
        raise ValueError("Unsupported private move data")
    if not foe or not foe.health.current or foe.status in {"slp","frz"}:
        return None
    posterior = infer(table,foe.species,foe.moves,mode)
    if posterior is None:
        return None
    p = posterior.probabilities
    revealed = len(set(foe.moves)-WAITS)
    moves = [(m,q) for m,q in p.items() if m in ATTACKS]
    action_table = {a.id:a for a in obs.legal_actions}
    active, = (p for p in obs.own_team if p.active)
    threats, costs = {}, {}
    for t in options:
        a = action_table[t.action]
        recipient = active
        if a.kind == "switch":
            recipient, = (m for m in obs.own_team if m.slot == a.team_slot and not m.active)
        if recipient.slot not in threats:
            value = 0.
            for mid,probability in moves:
                d = estimate(foe.species,recipient.species,mid,recipient.health)
                if d is not None:
                    value += probability*(.65*min(1.,d.expected_hp)+.35*(d.ko_high or 0.))
            threats[recipient.slot] = value
        fraction = (4-revealed)/4
        exposure = 1.
        if t.damage and t.order == "faster_if_neutral" and t.reliability == 1.:
            exposure -= t.damage.ko_low or 0.
        costs[a.id] = -min(.45,.9*fraction*(1.-switch_probability)*exposure*threats[recipient.slot])
    named = sorted((k for k in p if k != UNKNOWN),key=lambda k:(-p[k],k))
    if any(not math.isfinite(c) or not -.45 <= c <= 0. for c in costs.values()):
        raise ValueError("Invalid threat cost")
    return Risk(mode,foe.species,revealed,posterior.support,posterior.fallback,
                p[UNKNOWN],sum(q for _,q in moves),{k:p[k] for k in named[:5]},costs)
