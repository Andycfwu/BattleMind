"""Phase 3A. One independent feature row per request-backed alternative."""
from dataclasses import dataclass
import math

from poke_env.data import GenData

from .heuristic import effectiveness, hp_fraction, nominal_accuracy, species_types
from .schema import DecisionSnapshot

VERSION = "visible-action-1"


@dataclass(frozen=True)
class Candidate:
    id: str
    token: str  # Pool switches to the same species across team and request permutations.
    values: tuple[tuple[str, float], ...]


def category(obs: DecisionSnapshot) -> str:
    if len(obs.legal_actions) == 1:
        return "singleton"
    if obs.request_kind == "forced_switch":
        return "forced"
    if any(a.kind == "engine" for a in obs.legal_actions):
        return "engine"
    if obs.maybe_disabled or obs.maybe_locked:
        return "uncertain"
    return "ordinary"


def _pressure(user, defender):
    """Maximum visible nominal type-adjusted power, not damage."""
    dex = GenData.from_gen(1).moves
    if user is None or defender is None or not species_types(defender.species):
        return None
    powers = []
    for mid in user.moves:
        move = dex.get(mid)
        if move and move.get("basePower"):
            stab = 1.5 if move["type"] in species_types(user.species) else 1.
            powers.append(move["basePower"] * stab *
                          effectiveness(move["type"], species_types(defender.species)))
    return min(max(powers), 300) / 150 if powers else None


def encode_menu(obs: DecisionSnapshot) -> tuple[Candidate, ...]:
    if not isinstance(obs, DecisionSnapshot) or (obs.format, obs.schema_version) != ("gen1ou", "1.1"):
        raise ValueError("Expected frozen Gen 1 v1.1 decision")
    ids = {a.id for a in obs.legal_actions}
    if not ids or len(ids) != len(obs.legal_actions):
        raise ValueError("Empty or duplicate legal menu")
    own, = [p for p in obs.own_team if p.active]
    foe = next((p for p in obs.opponent_revealed if p.active), None)
    if any(p.hidden_moves for p in (*obs.own_team, *obs.opponent_revealed)):
        raise ValueError("Unsupported hidden moves")
    defenders = species_types(foe.species) if foe else ()
    recent = any(e.kind in ("switch", "drag") and (e.actor or "").startswith("own:")
                 and 0 < e.turn <= obs.turn and obs.turn - e.turn <= 2 for e in obs.public_history)
    hp = hp_fraction(own)
    result = []
    for a in obs.legal_actions:
        x = {f"kind={a.kind}": 1}
        if a.kind == "switch":
            target, = [p for p in obs.own_team if p.slot == a.team_slot]
            if (target.active or not target.health.current or a.id != f"switch:{target.slot}"
                    or (obs.trapped and obs.request_kind != "forced_switch")):
                raise ValueError("Illegal switch target")
            token = "switch:" + target.species
            th = hp_fraction(target)
            x.update(switch_recent=recent, switch_hp=th or 0, switch_unknown=th is None,
                     leave_hp=hp or 0, leave_unknown=hp is None)
            x[f"target_status={target.status}"] = 1
            x[f"leave_status={own.status}"] = 1
            for key, user, defender in (("reserve_attack", target, foe), ("reserve_threat", foe, target),
                                        ("active_attack", own, foe), ("active_threat", foe, own)):
                pressure = _pressure(user, defender)
                x[key] = pressure or 0
                x[key + "_unknown"] = pressure is None
        elif a.kind in ("engine", "move"):
            token = f"{a.kind}:{a.move_id}"
            if a.id != token or obs.request_kind != "move":
                raise ValueError("Unexpected move identity")
            if a.kind == "move":
                move = GenData.from_gen(1).moves[a.move_id]
                power = move.get("basePower", 0) / 150
                accuracy = nominal_accuracy(move)
                stab = move["type"] in species_types(own.species)
                eff = effectiveness(move["type"], defenders) if defenders else 0.
                healing = a.move_id in ("recover", "softboiled", "rest")
                x.update(power=power, accuracy=accuracy, stab=stab, matchup_unknown=not defenders,
                         effective_power=power * accuracy * (1.5 if stab else 1) * eff,
                         healing_missing=healing and hp is None,
                         healing_need=(1 - hp) if healing and hp is not None else 0,
                         suicide_hp=hp if move.get("selfdestruct") and hp is not None else 0,
                         target_healthy=bool(move.get("status") and foe and foe.status == "healthy"),
                         status_immune=bool(a.move_id == "thunderwave" and "Ground" in defenders))
        else:
            raise ValueError("Unsupported action kind")
        # Interactions matter. A state-only constant would cancel under softmax.
        x[token] = 1
        x[f"{token}|against={foe.species if foe else '?'}"] = 1
        x[f"{token}|using={own.species}"] = 1
        if not all(math.isfinite(v) for v in x.values()):
            raise ValueError("Nonfinite feature")
        result.append(Candidate(a.id, token, tuple((k, float(v)) for k, v in x.items() if v)))
    return tuple(result)
