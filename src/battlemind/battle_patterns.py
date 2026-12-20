"""Offline Phase 3E replay diagnostics. These flags are review cues, not causal errors.

Run after the journal, label and policy replay audits. Only player a's next
snapshot can extend its public history here. Last requests have no such window.
"""
from collections import Counter

from .action_features import category
from .heuristic import Gen1HeuristicAgent, attack_score, hp_fraction, recovery_failure
from .schema import snapshot_from_dict

HEAL = {"recover", "softboiled", "rest"}
DISABLED = {"frz", "slp"}


def _interval(row, following):
    """Public events for this decision's turn up to the next same-side request."""
    if following is None:
        return None
    obs, nxt = row["observation"], following["observation"]
    history = obs["public_history"]
    if (nxt["request_id"] <= obs["request_id"] or nxt["turn"] < obs["turn"]
            or nxt["public_history"][:len(history)] != history):
        raise ValueError("Out-of-order requests or inconsistent public histories")
    return [e for e in nxt["public_history"][len(history):] if e["turn"] == obs["turn"]]


def analyze_match(rows: list[dict], labels: list[dict], vocabulary: set[str]) -> dict:
    """Return additive counts and the first example per flag for one audited game.

    Choice counts include local intentions. Execution flags require verified
    commitments. Stages follow Phase 2. Endgame overlaps stages by design.
    """
    counts, examples = Counter(), {}
    by_id = {label["decision_id"]: label for label in labels}
    if (len(rows) != len(labels) or len(by_id) != len(labels)
            or set(by_id) != {r["decision_id"] for r in rows}):
        raise ValueError("Expected one label per unique decision")

    previous_switch = previous_miss = None
    heuristic = Gen1HeuristicAgent()
    for i, row in enumerate(rows):
        obs = snapshot_from_dict(row["observation"])
        label = by_id[row["decision_id"]]
        if (label["player"] != "a" or row["player"] != "a"
                or label["match"] != rows[0]["match"] or row["match"] != label["match"]
                or label["snapshot_sha256"] != row["snapshot_sha256"]
                or label["request_id"] != obs.request_id or label["turn"] != obs.turn):
            raise ValueError("Mismatched decision and label")
        events = _interval(row, rows[i+1] if i+1 < len(rows) else None)
        own, = (p for p in obs.own_team if p.active)
        foe = next((p for p in obs.opponent_revealed if p.active), None)
        menu = {a.id: a for a in obs.legal_actions}
        action = menu[row["chosen_action"]]
        info = row["policy_evaluation"]
        if (info["chosen_action"] != action.id or menu.keys() != info["base"].keys()
                or menu.keys() != info["probabilities"].keys()):
            raise ValueError("Inconsistent policy record")
        base = max(menu, key=info["base"].get)  # ties follow request order
        top = max(info["probabilities"].values())
        multi = len(menu) > 1
        ordinary = category(obs) == "ordinary"
        verified = label["commit_status"] == "verified"
        execution = label["execution"]
        evidence = execution["status"] if verified else "unknown"
        stages = ["early" if obs.turn <= 10 else "middle" if obs.turn <= 25 else "late"]
        if sum(p.health.current > 0 for p in obs.own_team) <= 2:
            stages.append("endgame")

        def count(name):
            counts[name] += 1
            for stage in stages:
                counts[f"{stage}_{name}"] += 1

        def flag(name, interpretation, **facts):
            count(name)
            if name not in examples:
                examples[name] = dict(decision_id=row["decision_id"], turn=obs.turn,
                    active=own.species, foe=foe.species if foe else None,
                    chosen_action=action.id, verified=verified, execution=evidence,
                    interpretation=interpretation, **facts)

        count("decisions")
        counts["route_" + info["route"]] += 1
        counts["execution_" + evidence] += 1
        counts["request_" + category(obs)] += 1
        count("verified" if verified else "unknown_commitment")
        for stage in stages:
            counts[stage + "_games"] = 1
        if multi:
            count("multi_choice")
            v2 = heuristic.choose(obs)
            if action.id != v2:
                flag("v2_disagreement", "The V2 heuristic preferred a different legal action.", v2=v2)
        if action.id != base:
            flag("changed_vs_base", "Reranking changed the original neural choice.", base=base)
        if action.kind == "switch":
            count("forced_replacements" if obs.request_kind == "forced_switch" else "switch_choices")
        elif action.kind == "engine":
            count("engine_choices")
        else:
            count("move_choices")
            counts["move_" + action.move_id] += 1
        if ordinary:
            count("ordinary")
            count("ordinary_switches" if action.kind == "switch" else "ordinary_moves")
            if top < .5:
                flag("low_confidence", "No legal action received half the policy mass. This is not win probability.",
                     maximum_probability=top)
            if action.id != v2:
                counts["ordinary_v2_disagreement"] += 1

        # Focus on active species and request-backed moves. Unknown means absent
        # in the actor's entity vocabulary, not unseen in the human prior.
        if any(p and "species:" + p.species not in vocabulary for p in (own, foe)):
            flag("unfamiliar_species", "An active species lacked an actor identity feature.")
        if any(a.kind == "move" and "move:" + a.move_id not in vocabulary for a in menu.values()):
            flag("unfamiliar_move", "The menu offered a move outside the actor identity vocabulary.")
            if action.kind == "move" and "move:" + action.move_id not in vocabulary:
                count("chose_unfamiliar_move")

        switched = (ordinary and action.kind == "switch" and evidence == "switch_observed"
                    and label["genuine_switch_move_choice"] is True)
        if switched and previous_switch == obs.turn - 1:
            flag("repeated_switches", "Consecutive voluntary switches were observed. Momentum cost is uncertain.")
        previous_switch = obs.turn if switched else None
        switch_slots = {a.team_slot for a in menu.values() if a.kind == "switch"}
        alternative = any(p.slot in switch_slots and p.status not in DISABLED
                          and p.status is not None and p.health.current > 0 for p in obs.own_team)
        if obs.request_kind == "move" and alternative and own.status in DISABLED:
            count("disabled_with_switch")
            if action.kind != "switch":
                flag("stayed_disabled", "A sleeping or frozen active stayed in despite an awake, unfrozen option.",
                     status=own.status)
        if evidence == "prevented_or_engine_wait":
            for e in execution["events"]:
                if e["kind"] == "cant" and e["values"] and e["values"][0] in {"slp", "frz", "par"}:
                    flag("status_prevented", "A public status event prevented action.", status=e["values"][0])
                    break

        hp = hp_fraction(own)
        if ordinary and hp is not None and any(a.move_id in HEAL for a in menu.values()):
            if action.move_id in HEAL and (hp == 1 or recovery_failure(own)):
                flag("heal_at_full" if hp == 1 else "heal_recovery_bug",
                     "Healing would fail at request HP. Preceding damage could change that.")
            if 0 < hp <= .35 and not recovery_failure(own):
                count("healing_available_low_hp")
                if action.move_id not in HEAL:
                    flag("healing_passed_low_hp", "Passed a legal heal at low HP. Survival was not guaranteed.")
        foe_hp = hp_fraction(foe) if foe else None
        if ordinary and foe_hp is not None and 0 < foe_hp <= .2:
            attacks = {a.id for a in menu.values() if a.kind == "move" and a.base_power
                       and attack_score(a.move_id, own, foe) > 0}
            if attacks:
                count("low_foe_hp_attack_available")
                if action.id not in attacks:
                    flag("low_foe_hp_passed_attack", "Passed a nominal attack on a low displayed HP target. "
                         "A knockout is a hypothesis only.", displayed_hp=[foe.health.current, foe.health.maximum])

        # Negative evidence requires the next observer snapshot. Never infer
        # anything from a missing terminal window, unknown label or a silent send.
        miss = None
        if verified and events is not None and obs.request_kind == "move":
            count("verified_windows")
            actor = f"own:{own.slot}"
            if alternative and action.kind != "switch" and action.move_id not in {"explosion", "selfdestruct"}:
                count("stayed_with_switch_windows")
                if any(e["kind"] == "faint" and e["actor"] == actor for e in events):
                    flag("faint_with_switch", "The active fainted after staying. A legal switch existed, "
                         "but its safety is unknown.")
            if (ordinary and action.kind == "move" and action.base_power and foe
                    and evidence == "move_announced" and obs.turn < rows[i+1]["observation"]["turn"]):
                target = f"opponent:{foe.slot}"
                changes = [e for e in events if (e["actor"] or "").startswith("opponent:")]
                if not any(e["kind"] in {"switch", "drag"} for e in changes):
                    count("announced_attack_windows")
                    if not any(e["kind"] == "-damage" and e["actor"] == target for e in changes):
                        count("attack_no_damage")
                        miss = (obs.turn, actor, target, action.id)
                        if previous_miss == (obs.turn - 1, actor, target, action.id):
                            flag("repeated_no_damage", "Same attack announced twice without visible target "
                                 "damage. Misses, substitute and other effects are unresolved.")
        previous_miss = miss
    return {"counts": dict(counts), "examples": examples}
