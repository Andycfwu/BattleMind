"""Two reserved Gen 1 reference strategies. Neither calls a previous scoring policy."""
from poke_env.data import GenData

from ..heuristic import effectiveness, hp_fraction, nominal_accuracy, species_types
from ..schema import DecisionSnapshot
from . import REFERENCES


def pressure(mon, mid, foe):
    """Nominal, accuracy-weighted power. No opponent set lookup."""
    m = GenData.from_gen(1).moves.get(mid)
    if not m or not m["basePower"] or not foe:
        return 0.
    if mid in ("nightshade", "seismictoss"):
        return 88.
    mul = effectiveness(m["type"], species_types(foe.species))
    power = m["basePower"] * (m["multihit"] if type(m.get("multihit")) is int else 1)
    return power * nominal_accuracy(m) * mul * (1.5 if m["type"] in species_types(mon.species) else 1)


class Reference:
    """Tempo pushes status and trades. Pivot preserves a threatened active and heals."""
    def __init__(self, name):
        if name not in REFERENCES:
            raise ValueError("Unknown reference")
        self.pivot = name == "pivot"
        self.version = name + "-1"

    def choose(self, obs: DecisionSnapshot) -> str:
        if not isinstance(obs, DecisionSnapshot) or obs.format != "gen1ou":
            raise TypeError("Expected frozen observer")
        user, = (p for p in obs.own_team if p.active)
        foe = next((p for p in obs.opponent_revealed if p.active and p.health.current), None)
        forced = obs.request_kind == "forced_switch"
        recent = any(e.kind == "switch" and (e.actor or "").startswith("own:")
                     and 0 < e.turn and e.turn >= obs.turn - 2 for e in obs.public_history)
        asleep = any(p.status == "slp" for p in obs.opponent_revealed)
        hp = hp_fraction(user) or 0.
        target = hp_fraction(foe) if foe else None
        disabled = user.status in ("slp", "frz")

        def risk(mon):
            return max((pressure(foe, m, mon) for m in foe.moves), default=0.) if foe else 0.

        def score(action):
            if action.kind == "switch":
                reserve, = (p for p in obs.own_team if p.slot == action.team_slot)
                best = max((pressure(reserve, m, foe) for m in reserve.moves), default=0.)
                quality = .45*min(best, 250) + 90*(hp_fraction(reserve) or 0.)
                if reserve.status in ("frz", "slp"):
                    quality -= 280
                if self.pivot:
                    quality -= .45*risk(reserve)
                if forced or disabled:
                    return quality
                if not self.pivot or recent or risk(user) < 145 or risk(reserve) >= .65*risk(user):
                    return -500.
                return quality + .66*risk(user)
            if action.kind == "engine":
                return -40. if disabled else 10.
            mid = action.move_id
            m = GenData.from_gen(1).moves[mid]
            if mid in {"softboiled","recover","rest"}:
                return 245. if self.pivot and hp < (.32 if mid == "rest" else .51) else -10.
            if foe and foe.status == "healthy" and (target or 0.) > .35:
                if m.get("status") == "slp" and not asleep:
                    return 210. if self.pivot else 320.
                if m.get("status") == "par" and not (
                        mid == "thunderwave" and "Ground" in species_types(foe.species)):
                    return 130. if self.pivot else 178.
            value = pressure(user, mid, foe)
            if mid in ("selfdestruct","explosion") and hp > (.2 if self.pivot else .42):
                value *= .23
            if mid == "hyperbeam" and (target or 1.) > .38:
                value *= .52
            return value if m["basePower"] else -5.

        return max(obs.legal_actions, key=score).id
