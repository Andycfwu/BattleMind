"""Sample hypotheses from public evidence. No file, player, game or request identity."""
from functools import lru_cache
import hashlib
import math
import random

from ..action_features import category
from ..damage import ATTACKS, HEAL, TRAP, assumed_hp, estimate, hp_bounds
from ..move_belief import infer
from ..schema import DecisionSnapshot
from ..tactics import volatile
from .models import REPLIES, active_pair, response, validate

POSSIBLE = frozenset(ATTACKS | HEAL | set(
    "thunderwave lovelykiss sleeppowder sing hypnosis stunspore reflect swordsdance agility substitute amnesia".split()))
STATUSES = {"healthy","slp","frz","brn","par","psn"}


def gate(obs: DecisionSnapshot, table, scores):
    validate(obs)
    if category(obs) != "ordinary":
        return category(obs)
    if not active_pair(obs) or not scores or obs.opponent_unseen is None or not obs.opponent_team_size:
        return "missing-state"
    own, foe = active_pair(obs)
    if obs.trapped or any(e.kind == "move" and e.turn >= obs.turn-1 and e.values and
                          e.values[0] in TRAP | {"hyperbeam"} for e in obs.public_history):
        return "possible-lock"
    if foe.status in ("slp","frz"):
        return "disabled-response"
    if any(p.boosts or volatile(obs,f"{side}:{p.slot}") for p,side in
            ((own,"own"),(foe,"opponent"))):
        return "stages-or-volatile"
    if any(p.status not in STATUSES or not p.health.maximum
           or not hp_bounds(p.health,assumed_hp(p.species))
           for p in (*obs.own_team,*obs.opponent_revealed) if p.health.current):
        return "unsupported-condition"
    if (obs.opponent_team_size > 6 or obs.opponent_unseen < 0
            or len(obs.opponent_revealed)+obs.opponent_unseen != obs.opponent_team_size
            or len(obs.own_team) > 6):
        raise ValueError("Invalid team size")
    for p in (*obs.own_team,*obs.opponent_revealed):
        if not p.health.current:
            continue
        if (not set(p.moves) <= POSSIBLE or len(set(p.moves)) != len(p.moves)
                or len(p.moves) > 4 or not set(p.moves) <= set(table.support.get(p.species,()))
                or len(set(table.support.get(p.species,())) & POSSIBLE) < 4):
            return "unsupported-moves"
    if (any(a.move_id not in own.moves for a in obs.legal_actions if a.kind == "move")
            or not any(a.kind == "move" for a in obs.legal_actions)):
        return "unsupported-own-menu"
    ranked = sorted(scores.values(), reverse=True)
    if ranked[0]-ranked[1] > .60:
        return "clear-tactical-margin"
    return None


def seed(obs):
    # Stable game facts only. Synthetic randomness never comes from the server.
    message = repr((obs.turn,obs.own_team,obs.opponent_revealed,obs.opponent_unseen,
                    obs.legal_actions,obs.public_history[-12:])).encode()
    return int.from_bytes(hashlib.sha256(b"search-5-v1"+message).digest()[:8],"big")


@lru_cache(maxsize=4)
def population(table):
    return tuple(sorted((sum(n for _,n in rows),s) for s,rows in table.sets.items()
                        if len(POSSIBLE.intersection(table.support.get(s,())))>=4 and
                        sum(n for _,n in rows)>=100))


@lru_cache(maxsize=4096)
def pool(table, species, revealed):
    post = infer(table,species,revealed,"conditional")
    if post is None:
        return ()
    return tuple((m,q) for m,q in sorted(post.probabilities.items()) if m in POSSIBLE and q>0)


def moves(table, species, known, rng):
    result = list(known)
    if len(result) < 4:
        candidates = pool(table,species,tuple(sorted(known)))
        # Exponential races give a weighted sample without replacement.
        choices = sorted((-math.log1p(-rng.random())/q,m) for m,q in candidates)
        result.extend(m for _,m in choices[:4-len(result)])
    if len(set(result)) != 4 or len(result) != 4:
        raise ValueError("Insufficient joint proposal support")
    return result


def party(obs, table, rng, own):
    team = obs.own_team if own else obs.opponent_revealed
    alive = sorted((p for p in team if p.health.current),key=lambda p:(not p.active,p.slot))
    result = []
    for p in alive:
        maximum = assumed_hp(p.species)
        lo,hi = hp_bounds(p.health,maximum)
        actor = ("own:" if own else "opponent:")+str(p.slot)
        rest = p.status == "slp" and next((e.values[0] for e in reversed(obs.public_history)
                                        if e.actor == actor and e.kind == "move"),None) == "rest"
        empty = []
        if own and p.active:
            empty = [mid for mid in p.moves if not any(a.move_id == mid for a in obs.legal_actions)]
        result.append(dict(slot=p.slot,species=p.species,hp=rng.randint(lo,hi),max=maximum,
                           moves=list(p.moves) if own else moves(table,p.species,p.moves,rng),
                           status=p.status,rest=rest,sleep=rng.randint(1,2 if rest else 7),empty=empty))
    if not own and obs.opponent_unseen:
        seen = {p.species for p in team}
        pool = sorted((-math.log1p(-rng.random())/n,s) for n,s in population(table) if s not in seen)
        for j,(_,species) in enumerate(pool[:obs.opponent_unseen],len(team)+1):
            result.append(dict(slot=j,species=species,hp=assumed_hp(species),max=assumed_hp(species),
                               moves=moves(table,species,(),rng),status="healthy",rest=False,sleep=0,empty=[]))
    return result


def pressure(mid, attacker, target):
    d = estimate(attacker.species,target.species,mid,target.health)
    if not d:
        return 1.
    weight = min(1.,d.expected_hp)+.6*(d.ko_low or 0.)
    if mid == "hyperbeam" and (d.ko_low or 0.) < .5:
        weight *= .65
    return math.exp(4*weight)


def reply_options(obs, foe, probs, flat=False):
    """Reply distribution on a hypothesized menu, independent of our candidate."""
    target, source = active_pair(obs)
    classes = {}
    for mid in foe[0]["moves"]:
        classes.setdefault(response(mid),[]).append(("move:"+mid,pressure(mid,source,target)))
    for member in foe[1:]:
        key = "new-switch" if member["slot"] > len(obs.opponent_revealed) else "known-switch"
        classes.setdefault(key,[]).append(("switch:"+str(member["slot"]),1.))
    scores = {}
    for name in REPLIES:
        if name not in classes:
            continue
        total = sum(v for _,v in classes[name])
        mass = 1. if flat else max(.0001,float(probs[REPLIES.index(name)]))
        scores.update({k:mass*v/total for k,v in classes[name]})
    normalizer = sum(scores.values())
    if not math.isfinite(normalizer) or normalizer <= 0:
        raise ValueError("Invalid response normalizer")
    return {k:v/normalizer for k,v in scores.items()}


def sample(obs, table, probs, n, flat=False):
    """Stratified uniforms across worlds, with one common response per candidate row."""
    if (len(probs) != len(REPLIES) or any(not 0 <= x <= 1 for x in probs)
            or not math.isclose(sum(map(float,probs)),1.,abs_tol=1e-6) or not 1 <= n <= 5):
        raise ValueError("Malformed reply sample")
    rng = random.Random(seed(obs))
    offset = rng.random()
    strata = list(range(n))
    rng.shuffle(strata)
    worlds = []
    for i in strata:
        own, foe = (party(obs,table,rng,side) for side in (True,False))
        q = reply_options(obs,foe,probs,flat)
        u = (i+offset)/n
        cumulative = 0.
        for action,p in q.items():
            cumulative += p
            if u < cumulative:
                break
        worlds.append(dict(own=own,foe=foe,reply=action,turn=obs.turn,
                           seed=[rng.randrange(65536) for _ in range(4)]))
    return worlds


def continuation(obs, probs):
    """A public, deterministic preference list. The worker masks to the synthetic menu."""
    own, foe = active_pair(obs)
    def rank(mid):
        return (-float(probs[REPLIES.index(response(mid))]),-pressure(mid,foe,own),mid)
    # Engine-only requests precede other commands. Switch weights use public slots.
    seen = sum(float(probs[i]) for i in (0,1))
    order = ["move:"+mid for mid in sorted(POSSIBLE,key=rank)]
    switches = ["switch:"+str(i) for i in range(1,7)]
    return ["engine:fight","engine:recharge","engine:struggle"] + (
        switches+order if seen > max(probs[2:]) else order+switches)
