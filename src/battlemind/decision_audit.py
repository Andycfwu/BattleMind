"""Same-menu intervention counts. No opponent labels or results, even offline."""
from collections import Counter
from dataclasses import asdict

from .action_features import category
from .schema import snapshot_from_dict
from .tactics import candidates, rerank


def review(rows: list[dict], beliefs=None) -> dict:
    counts, examples = Counter(), {}
    for row in rows:
        obs = snapshot_from_dict(row["observation"])
        info = row["policy_evaluation"]
        chosen = row["chosen_action"]
        base = max(info["base"],key=info["base"].get)
        options = candidates(obs)
        counts["menus"] += 1
        if not options:
            counts["passthrough_"+category(obs)] += 1
            continue
        counts["supported"] += 1
        features = {a.action:a for a in options}
        scores = rerank(options,info["base"])
        tactical = max(scores,key=scores.get)
        if info.get("route") in ("plan-calibrated","plan-adaptive"):
            # A planner stores its tactical scores and leader, not the guided feature table.
            if ("tactics" in info or info.get("tactical_scores") != scores
                    or info.get("planning",{}).get("tactical") != tactical):
                raise ValueError("Changed planning evidence")
        elif "tactical_scores" in info and (info["tactical_scores"] != scores or
                info.get("tactics") != {k:asdict(v) for k,v in features.items()}):
            raise ValueError("Changed tactical evidence")
        ordinary = category(obs) == "ordinary"
        counts["ordinary_tactical_changes"] += int(ordinary and tactical != base)
        counts["tactical_changes"] += int(tactical != base)
        counts["chosen_vs_tactical"] += int(chosen != tactical)
        counts["chosen_vs_3b"] += int(chosen != base)
        if (plan := info.get("projection")) is not None:
            counts["value_menus"] += 1
            values = {k:v+plan["adjustment"][k] for k,v in scores.items()}
            after = max(values,key=values.get)
            counts["value_changed"] += int(after != tactical)
            counts["value_action_estimates"] += len(values)
            counts["positive_mass"] += sum(p > 0 for p in plan["supported_mass"].values())
            counts["value_bound"] += sum(abs(a) >= .24 for a in plan["adjustment"].values())
            if after != tactical and "value" not in examples:
                examples["value"] = dict(decision=row["decision_id"], tactical=tactical,
                    value=after, chosen=chosen, switch_proxy=plan["switch_proxy"],
                    before=scores, adjustment=plan["adjustment"])
            if beliefs is not None:
                from .move_belief import risk
                # These alternatives are computed after play. Only one branch ran online.
                alternatives = {}
                for mode in ("frequency","conditional"):
                    r = risk(obs,options,beliefs,mode,plan["switch_proxy"])
                    adjusted = {k:v+r.adjustment[k] for k,v in values.items()} if r else values
                    alternatives[mode] = max(adjusted,key=adjusted.get)
                    if info["route"] == ("neural-belief" if mode=="conditional" else "neural-frequency"):
                        if (info["value_scores"] != values or info["scores"] != adjusted or
                                info["belief"] != (asdict(r) if r else None) or chosen != alternatives[mode]):
                            raise ValueError("Changed hidden risk trace")
                counts["belief_comparable"] += int(r is not None)
                counts["belief_modes_differ"] += int(len(set(alternatives.values())) > 1)
                if "belief" in info:
                    counts["belief_menus" if info["belief"] else "belief_abstained"] += 1
                    counts["belief_changed"] += int(chosen != after)
                    if info["belief"]:
                        counts["belief_backoff"] += int(info["belief"]["fallback"] is not None)
                        counts["belief_scores_changed"] += int(info["scores"] != values)
                    if len(set(alternatives.values())) > 1 and "belief" not in examples:
                        examples["belief"] = dict(decision=row["decision_id"], value=after,
                            **alternatives,chosen=chosen,trace=info["belief"])
        for action in options:
            counts["damage_profiles"] += int(action.damage is not None)
            counts["reduced_reliability"] += int(action.reliability < 1)
            counts["unobserved_incoming"] += int(action.incoming is None)
            counts["menu_entries"] += 1
        finishes = {a.action for a in options if a.damage and a.reliability == 1.
                    and a.damage.ko_low is not None and a.damage.ko_low >= .85
                    and a.action not in {"move:explosion","move:selfdestruct"}}
        if finishes:
            counts["finish_available"] += 1
        for kind, selected in (("base",base),("tactical",tactical),("live",chosen)):
            counts[f"{kind}_passed_finish"] += int(bool(finishes) and selected not in finishes)
            counts[f"{kind}_zero_damage"] += int(features[selected].effect == "zero_damage")
            counts[f"{kind}_blocked_status"] += int(features[selected].effect == "status_blocked_or_uncertain")
            counts[f"{kind}_failed_heal"] += int(features[selected].effect == "heal_fails_at_request")
            counts[f"{kind}_disabled_wait"] += int(features[selected].effect == "wait")
        reason = ("finish" if finishes and tactical in finishes and base not in finishes else
                  "disabled" if tactical != base and features[base].effect == "wait" else None)
        if reason and reason not in examples:
            d = features[tactical].damage
            examples[reason] = dict(decision=row["decision_id"], base=base, tactical=tactical,
                chosen=chosen, conditional_ko_low=d.ko_low if d else None,
                action_scores=scores)
    return {"counts":dict(counts), "examples":examples}
