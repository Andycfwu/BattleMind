"""Conditional Gen 1 damage profiles, never reconstructed hidden battle stats.

Mechanical reference: smogon/pokemon-showdown 2f5b273, data/mods/gen1/scripts.ts.
See docs/COMPETITIVE-4A-PLAN.md for the neutral-spread assumption and validation.
"""
from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache

from poke_env.data import GenData

from .heuristic import effectiveness, species_types
from .schema import Health

SPECIAL = frozenset("Fire Water Grass Ice Electric Psychic Dragon".split())
# Explicit subset. Counter, Psywave, Bide, etc. depend on information we don't have.
ATTACKS = frozenset("""
blizzard bodyslam clamp doublekick doubleedge drillpeck earthquake explosion fireblast
hyperbeam icebeam megadrain nightshade pinmissile psychic razorleaf rockslide seismictoss
selfdestruct surf thunderbolt wrap
""".split())
FIXED = {"nightshade", "seismictoss"}
HEAL = {"recover", "softboiled", "rest"}
TRAP = {"clamp", "wrap"}


@dataclass(frozen=True, slots=True)
class Profile:
    normal: tuple[int, ...]
    critical: tuple[int, ...]
    source_hp: int
    target_hp: int
    crit_n: int
    accuracy_n: int | None
    stab: bool
    effectiveness: float


@dataclass(frozen=True, slots=True)
class Damage:
    # Conditional on a neutral first attack, target staying and neither being interrupted.
    minimum: int
    maximum: int
    hit: float
    critical: float
    stab: bool
    effectiveness: float
    expected_hp: float
    ko_low: float | None
    ko_high: float | None


def stats(species: str) -> dict | None:
    info = GenData.from_gen(1).pokedex.get(species)
    return info["baseStats"] if info and 1 <= info["num"] <= 151 else None


def assumed_hp(species: str) -> int:
    return 2*stats(species)["hp"] + 203


def hp_bounds(health: Health, maximum: int) -> tuple[int, int] | None:
    """Invert Showdown's public display under one *assumed* max HP, without mutating it."""
    n, d = health.current, health.maximum
    if n <= 0 or not d or n > d:
        return None
    if health.precision == "exact":
        return (n,n) if maximum == d else None
    if health.precision != "public_scale":
        return None
    if d == 100:
        if n == 100:
            return maximum, maximum
        lo = (n-1)*maximum//100 + 1
        hi = maximum-1 if n == 99 else n*maximum//100
    elif d == 48:
        lo = 1 if n == 1 else (n*maximum + 47)//48
        hi = min(maximum, ((n+1)*maximum - 1)//48)
    else:
        return None
    return (lo,hi) if lo <= hi else None


@lru_cache(maxsize=8192)
def profile(source: str, target: str, move: str) -> Profile | None:
    """First-hit rolls, conditional on level 100, max EV/DV spread, neutral stats."""
    x, y = stats(source), stats(target)
    m = GenData.from_gen(1).moves.get(move)
    if not x or not y or not m or (m["basePower"] and move not in ATTACKS):
        return None
    t = m["type"]
    active = move in ATTACKS
    fixed = move in FIXED
    stab = active and not fixed and t in species_types(source)
    factors = tuple(effectiveness(t,(kind,)) for kind in species_types(target)) if (
        (active and not fixed) or move == "thunderwave") else (1.,)
    multiplier = 1.
    for factor in factors:
        multiplier *= factor
    accuracy = m["accuracy"]
    hit = 256 if accuracy is True else int(accuracy)*255//100
    if not multiplier and not m.get("ignoreImmunity"):
        hit = None
    crit = min(255, (x["spe"]//2)*(8 if m.get("critRatio",1) == 2 else 1))
    if fixed or not active or not multiplier:
        crit = 0
    # Use the Gen 1 type split, not the modern category in the static move file.
    special = t in SPECIAL
    attack = 2*x["spa" if special else "atk"]+98
    defense = 2*y["spd" if special else "def"]+98
    if max(attack,defense) >= 256:
        attack, defense = max(1,attack//4), max(1,defense//4)
    if m.get("selfdestruct"):
        defense = max(1,defense//2)

    def rolls(level_factor):
        if fixed:
            return (100,)*39
        if not active or not multiplier:
            return (0,)*39
        raw = min(997, level_factor*m["basePower"]*attack//defense//50)+2
        if stab:
            raw += raw//2
        for factor in factors:
            raw = int(raw*factor)
        return tuple(raw*r//255 if raw > 1 else raw for r in range(217,256))

    return Profile(rolls(42), rolls(82), assumed_hp(source), assumed_hp(target),
                   crit,hit,stab,multiplier)


@lru_cache(maxsize=8192)
def distribution(source: str, target: str, move: str) -> tuple[tuple[int,float], ...]:
    """Conditional on hitting. All Gen 1 hits of one multihit move share a roll."""
    p = profile(source,target,move)
    if not p or move not in ATTACKS:
        return ()
    multiplicities = {"pinmissile": ((2,3/8),(3,3/8),(4,1/8),(5,1/8)),
                      "doublekick": ((2,1.),)}.get(move, ((1,1.),))
    mass = defaultdict(int)
    for rolls, weight in ((p.normal,256-p.crit_n),(p.critical,p.crit_n)):
        if weight:
            for hits, q in multiplicities:
                for roll in rolls:
                    mass[roll*hits] += q*weight
    return tuple((k,v/(39*256)) for k,v in sorted(mass.items()))


@lru_cache(maxsize=32768)
def estimate(source: str, target: str, move: str, health: Health) -> Damage | None:
    """Expected raw HP loss as fraction of assumed maximum, before overkill clipping."""
    outcomes = distribution(source,target,move)
    if not outcomes:
        return None
    p = profile(source,target,move)
    bounds = hp_bounds(health,p.target_hp)
    hit = (p.accuracy_n or 0)/256
    expected = sum(d*q for d,q in outcomes)*hit/p.target_hp

    def ko(hp):
        return min(1., hit*sum(q for d,q in outcomes if d >= hp))

    return Damage(outcomes[0][0], outcomes[-1][0], hit, p.crit_n/256, p.stab, p.effectiveness,
                  expected, ko(bounds[1]) if bounds else None, ko(bounds[0]) if bounds else None)
