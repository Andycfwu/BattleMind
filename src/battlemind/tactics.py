"""One-action Gen 1 estimates. Public uncertainty is separate from utility weights."""
from dataclasses import dataclass

from poke_env.data import GenData

from .damage import Damage, HEAL, TRAP, estimate, profile, stats
from .heuristic import hp_fraction, recovery_failure
from .schema import DecisionSnapshot, PokemonView

VERSION = "gen1-neutral-tactics-1"
DISABLED = {"slp","frz"}


@dataclass(frozen=True, slots=True)
class Tactic:
    action: str
    effect: str
    damage: Damage | None
    order: str
    incoming: float | None
    incoming_ko: float | None
    healing: float | None
    reliability: float
    utility: float


def volatile(obs: DecisionSnapshot, actor: str) -> set[str]:
    """Only retained public effect messages. Switches reset these local volatiles."""
    effects = set()
    for e in obs.public_history:
        if e.actor != actor:
            continue
        if e.kind in ("switch","drag"):
            effects.clear()
        if e.kind in ("-start","-end") and e.values:
            key = e.values[0].removeprefix("move")
            (effects.add if e.kind == "-start" else effects.discard)(key)
    return effects


def order(user: PokemonView, foe: PokemonView) -> str:
    """Same priority under a shared spread assumption. Paralysis/stages complicate order."""
    if any(p.status == "par" or dict(p.boosts).get("spe") or not stats(p.species)
           for p in (user,foe)):
        return "unknown"
    diff = stats(user.species)["spe"]-stats(foe.species)["spe"]
    return "faster_if_neutral" if diff > 0 else "slower_if_neutral" if diff < 0 else "tie_if_neutral"


def revealed_threat(source: PokemonView, recipient: PokemonView) -> tuple[float | None,float | None]:
    """Worst expected fraction and worst KO chance over known attacks, not the next action."""
    hits = [d for mid in source.moves
            if (d := estimate(source.species,recipient.species,mid,recipient.health)) is not None]
    if not hits:
        return None, None
    return min(1., max(d.expected_hp for d in hits)), max(
        (d.ko_high for d in hits if d.ko_high is not None), default=None)


def recovery(mid: str, user: PokemonView) -> float | None:
    if mid not in HEAL or user.health.precision != "exact" or not user.health.maximum:
        return None
    hp = user.health
    if recovery_failure(user):
        return 0.
    amount = hp.maximum if mid == "rest" else hp.maximum//2
    return min(amount, hp.maximum-hp.current)/hp.maximum


def _move(obs, action, user, foe, speed, danger, effects, confidence):
    mid = action.move_id
    hp, target = hp_fraction(user), hp_fraction(foe)
    incoming, ko_risk = danger
    recovery_hp = recovery(mid,user)
    d = estimate(user.species,foe.species,mid,foe.health)
    data = GenData.from_gen(1).moves.get(mid, {})
    paralysis = 193/256 if user.status == "par" else 1.
    if d:
        # Reward actual useful HP and a finish, not excess damage into a nearly fainted target.
        ko = d.ko_low or 0.
        effective = min(d.expected_hp, target if target is not None else 1.)
        if mid in TRAP:
            confidence *= .6  # first hit only, no prediction of lock length
        if "substitute" in effects:
            ko = 0.
        score = 1.35*effective + 1.05*ko
        if d.maximum == 0:
            score = -.75
        if mid == "hyperbeam":
            score -= .36*(d.hit-ko)
        if mid in {"selfdestruct","explosion"}:
            score -= .5+.65*(hp if hp is not None else .5)
            if sum(p.health.current > 0 for p in obs.own_team) == 1:
                score -= .8
        if mid == "doubleedge":
            score -= .2*effective
        if mid == "megadrain" and hp is not None:
            score += .25*min(1.-hp,effective)
        effect = "attack" if d.maximum else "zero_damage"
        score *= confidence
    elif recovery_hp is not None:
        score = 1.65*recovery_hp if recovery_hp else -.75
        if mid == "rest" and recovery_hp:
            score -= .45
        effect = "recover" if recovery_hp else "heal_fails_at_request"
    elif data.get("status") in {"slp","par"}:
        asleep = any(p.status == "slp" for p in obs.opponent_revealed)
        sleep = data["status"] == "slp"
        p = profile(user.species,foe.species,mid)
        if foe.status != "healthy" or (sleep and asleep) or not p or p.accuracy_n is None:
            effect, score = "status_blocked_or_uncertain", -.6
        else:
            effect = "sleep" if sleep else "paralyze"
            score = (1.32 if sleep else .53)*p.accuracy_n/256
            if target is not None:
                score *= min(1.,target/.5)
    elif mid in {"swordsdance","agility","amnesia","reflect","substitute"}:
        stage = {"swordsdance":"atk","agility":"spe","amnesia":"spa"}.get(mid)
        used = dict(user.boosts).get(stage,0) >= 2 if stage else mid in volatile(obs,f"own:{user.slot}")
        effect, score = "setup", -.3 if used else .4*(hp or 0.)
    else:
        effect, score = "unsupported", 0.
    if speed == "slower_if_neutral" and ko_risk is not None and score > 0:
        score *= 1-.5*ko_risk
    return Tactic(action.id,effect,d,speed,incoming,ko_risk,recovery_hp,confidence,
                  score*paralysis if score > 0 else score)


def candidates(obs: DecisionSnapshot) -> tuple[Tactic,...]:
    if not isinstance(obs, DecisionSnapshot) or obs.format != "gen1ou" or obs.schema_version != "1.1":
        raise ValueError("Expected an immutable Gen 1 snapshot")
    user, = (p for p in obs.own_team if p.active)
    foe = next((p for p in obs.opponent_revealed if p.active and p.health.current),None)
    if (not foe or not stats(foe.species) or not stats(user.species)
            or obs.maybe_locked or obs.maybe_disabled or len(obs.legal_actions) == 1):
        return ()
    forced = obs.request_kind == "forced_switch"
    impaired = user.status in DISABLED
    if any(a.kind=="engine" and (a.move_id != "fight" or not impaired) for a in obs.legal_actions):
        return ()
    danger = revealed_threat(foe,user)
    recent = any(e.kind in ("switch","drag") and (e.actor or "").startswith("own:")
                 and 0 < e.turn and obs.turn-e.turn <= 2 for e in obs.public_history)
    effects = volatile(obs,f"opponent:{foe.slot}")
    confidence = .45 if (user.boosts or foe.boosts or user.status == "brn" or
                         effects & {"substitute","lightscreen","reflect"}) else 1.
    actions = []
    for action in obs.legal_actions:
        if action.kind == "switch":
            reserve, = (p for p in obs.own_team if p.slot == action.team_slot)
            incoming, knockout = revealed_threat(foe,reserve)
            pressure, finish = revealed_threat(reserve,foe)
            speed = order(reserve,foe)
            # Explicit neutral utilities where no attack is revealed. Unknown stays None in logs.
            risk = .3 if incoming is None else incoming
            hp = hp_fraction(reserve)
            value = .6*(pressure or 0.) + .2*(hp or 0.) - .65*risk - .48*(knockout or 0.)
            value += .15*(finish or 0.) + .08*(speed=="faster_if_neutral")
            if reserve.status in DISABLED:
                value -= 1.3
            elif reserve.status != "healthy":
                value -= .1
            if not forced and not impaired:
                value += .33*(danger[1] or 0.) - .26 - .75*recent
            actions.append(Tactic(action.id,"replacement" if forced else "switch",None,
                                  speed,incoming,knockout,None,confidence,value))
        elif action.kind == "engine":
            # A legal switch can still exist on the engine's fight menu.
            value = -1.25 if user.status == "frz" else -.28
            actions.append(Tactic(action.id,"wait",None,"unknown",*danger,None,1.,value))
        else:
            actions.append(_move(obs,action,user,foe,order(user,foe),danger,effects,confidence))
    return tuple(actions)


def rerank(options: tuple[Tactic,...], base: dict[str,float]) -> dict[str,float]:
    """Only ordinary requests have a learned action prior. Bounded to allow decisive overrides."""
    use_prior = all(a.effect not in ("replacement","wait") for a in options)
    return {a.action:a.utility + (.42*base[a.action] if use_prior else 0.) for a in options}
