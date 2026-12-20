"""Two reserved opponents, authored before the Phase 6 evaluation. Torch-free registry."""
from poke_env.data import GenData

from ..damage import estimate
from ..heuristic import effectiveness, hp_fraction, recovery_failure, species_types
from ..schema import DecisionSnapshot

EXTENDED = ("plan-calibrated","plan-adaptive")
RESERVED = ("pressure","counter")


class Rival:
    """Pressure trades aggressively. Counter manages exposure to revealed attacks."""
    def __init__(self,name):
        if name not in RESERVED:
            raise ValueError("Unexpected panel reference")
        self.name = name
        self.version = name+"-v1"

    def choose(self,obs: DecisionSnapshot):
        if not isinstance(obs,DecisionSnapshot) or obs.format!="gen1ou":
            raise TypeError("Expected a frozen Gen 1 snapshot")
        if not obs.legal_actions:
            raise ValueError("Empty legal menu")
        if len(obs.legal_actions)==1:
            return obs.legal_actions[0].id
        active, = (m for m in obs.own_team if m.active)
        foe = next((m for m in obs.opponent_revealed if m.active and m.health.current),None)
        defending = self.name=="counter"
        asleep = any(p.status=="slp" for p in obs.opponent_revealed)
        recent = any(e.kind=="switch" and (e.actor or "").startswith("own:") and
                     e.turn>0 and obs.turn-e.turn<=2 for e in obs.public_history)
        last = next((e.values[0] for e in reversed(obs.public_history) if foe and e.kind=="move"
                     and e.actor==f"opponent:{foe.slot}" and e.values),None)

        def strength(source,mid,target):
            d = estimate(source.species,target.species,mid,target.health) if source and target else None
            if not d:
                return 0.
            loss = min(d.expected_hp,hp_fraction(target) or 1.)
            return loss+.65*(d.ko_low or 0.)

        def exposure(member):
            if not foe or foe.status in ("frz","slp"):
                return 0.
            best = max((strength(foe,m,member) for m in foe.moves),default=0.)
            return .5*(best+strength(foe,last,member)) if last else best

        def score(a):
            if a.kind=="engine":
                return .15
            if a.kind=="switch":
                member, = (m for m in obs.own_team if m.slot==a.team_slot)
                replies = [strength(member,m,foe) for m in member.moves if m not in ("explosion","selfdestruct")]
                rank = .62*max(replies,default=0.)+.25*(hp_fraction(member) or 0.)-.5*exposure(member)
                if member.status in ("slp","frz"):
                    rank -= 1.4
                if obs.request_kind=="forced_switch":
                    return rank
                if active.status in ("frz","slp"):
                    return rank+1.5
                if not defending or recent or exposure(active)-exposure(member)<.23:
                    return -5.
                return rank + .62*exposure(active)-.15
            mid = a.move_id
            move = GenData.from_gen(1).moves[mid]
            hp = hp_fraction(active) or 0.
            if mid in ("recover","softboiled","rest"):
                if recovery_failure(active) or hp>(.49 if defending else .28):
                    return -.5
                return (.68 if defending else .37)-.22*(mid=="rest")
            if foe and foe.status=="healthy" and (hp_fraction(foe) or 0.)>.26:
                if move.get("status")=="slp" and not asleep:
                    return .78
                if move.get("status")=="par" and (mid!="thunderwave" or
                        effectiveness("Electric",species_types(foe.species))):
                    return .37 if defending else .49
            power = strength(active,mid,foe)
            if mid in ("explosion","selfdestruct"):
                power -= hp*(1.25 if defending else .84)+.1
            if mid=="hyperbeam" and power<.65:
                power *= .55
            if mid in ("amnesia","swordsdance","agility") and not active.boosts and hp>.65:
                return .30
            return power if move["basePower"] else -.2

        return max(obs.legal_actions,key=score).id
