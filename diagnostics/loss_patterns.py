"""Retrospective Phase 8D counts. Labels and outcomes never enter the scorer."""
from collections import Counter
from hashlib import sha256

from battlemind.heuristic import species_types
from battlemind.planning.models import response
from battlemind.tactics import candidates
from .qvalue_probe import rerank
from .weighted_probe import utility

TW = "move:thunderwave"


def evidence(label, history, start, stop):
    if label["commit_status"] != "verified":
        return "unknown"
    event = label["execution"]
    if event["status"] != "move_announced":
        return event["status"]
    if len(event["events"]) != 1:
        return "unknown"
    e, = event["events"]
    i = e["index"]
    if (not start <= i < stop <= len(history) or e["values"] != ["thunderwave"]
            or e["kind"] != "move" or not (e["actor"] or "").startswith("own:")
            or any(e[k] != v for k, v in history[i].items())):
        return "unknown"
    if i+1 < stop:
        after = history[i+1]
        if (after["turn"] == e["turn"] and after["kind"] == "-status"
                and after["values"] == ["par"] and (after["actor"] or "").startswith("opponent:")):
            return "announced_par"
    return "announced_no_confirmation"


def rival(row, label, observer):
    if (label["commit_status"] != "verified" or label["genuine_switch_move_choice"] is not True
            or observer is None or observer["snapshot_sha256"] != label["observer_snapshot_sha256"]):
        return Counter(skipped=1)
    a = row["chosen_action"]
    switch = int(a.startswith("switch:"))
    if label["voluntary_switch_target"] != switch:
        raise ValueError("Mismatch in rival label")
    status = a.startswith("move:") and response(a[5:]) == "status"
    return Counter(paired=1, switches=switch, status=int(status))


def mechanism(d):
    """Isolate learned correction from sample scaling on the same root."""
    p, values = d["planning"], d["action_values"]
    anchor = p["tactical"]
    if list(p["backed"]) != list(values) or next(iter(values)) != anchor:
        raise ValueError("Unexpected action order")
    u = utility(p["backed"], d["downside"], .1+.25*d["signal"]["entropy"])
    half = rerank(d["tactical_scores"], {k: v/2 for k, v in u.items()})
    learned = rerank(d["tactical_scores"], {k: (v+(values[k]-values[anchor]))/2 for k, v in u.items()})
    if (half["choice"] != d["half_choice"] or learned["choice"] != d["chosen_action"]
            or learned["scores"] != d["scores"]):
        raise ValueError("Correction not reproduced")
    return half["scores"], {anchor: 0., **u}


def describe(obs, d, late, announcement):
    a, b, p = d["chosen_action"], d["half_choice"], d["planning"]
    flags = Counter(decisions=1)
    flags["gate_"+(p["gate"] or d["budget"])] += 1
    finish = {x.action for x in candidates(obs) if x.damage and x.reliability == 1.
              and x.damage.ko_low is not None and x.damage.ko_low >= .85
              and x.action not in ("move:selfdestruct", "move:explosion")}
    if finish:
        flags["finish"] += 1
        flags["passed_finish"] += int(a not in finish)
        flags["passed_finish_wave"] += int(a == TW and a not in finish)
        flags["lost_finish_vs_half"] += int(a not in finish and b in finish)
        flags["gained_finish_vs_half"] += int(a in finish and b not in finish)
    if TW in {x.id for x in obs.legal_actions}:
        flags.update(wave_legal=1, wave_half=int(b == TW), wave_chosen=int(a == TW),
                     wave_tactical=int(p["tactical"] == TW), wave_removed=int(b == TW and a != TW))
    if a == TW:
        flags["all_"+announcement] += 1
    if a != b:
        flags.update(changed=1, late=int(late))
        flags["changed_to_"+a] += 1
    q = d["action_values"]
    if not q:
        if a != b:
            raise ValueError("Change outside one-turn search")
        return flags, None
    h, u = mechanism(d)
    flags["one_turn"] += 1
    if TW in q:
        flags["wave_listed"] += 1
        other = [k for k in q if k != TW]
        flags["wave_best_q"] += int(all(q[TW] > q[k] for k in other))
        flags["wave_best_sample"] += int(all(u[TW] > u[k] for k in other))
        flags["wave_top_half"] += int(b == TW)
        flags["wave_top_final"] += int(a == TW)
    foe = next(x for x in obs.opponent_revealed if x.active)
    added = a == TW and b != TW
    if added:
        flags.update(wave_added=1, wave_late=int(late), healthy=int(foe.status == "healthy"),
                     ground=int("Ground" in species_types(foe.species)), sample_tied=int(u[a] == u[b]),
                     sample_favors_wave=int(u[a] > u[b]), learned_favors_wave=int(q[a] > q[b]))
        flags["over_"+b] += 1
        flags["added_"+announcement] += 1
    detail = dict(turn=obs.turn, before=b, after=a, tactical=p["tactical"], wave_added=added,
                  user=next(x.species for x in obs.own_team if x.active), opponent=foe.species,
                  sampled_margin=u[a]-u[b], learned_margin=q[a]-q[b], half_gap=h[b]-h[a],
                  announcement=announcement, gate=d["budget"])
    return flags, detail


def sample(pool):
    """At most 400 interventions plus one eligible unchanged root per losing game."""
    changed, losses = [], {}
    for entry in sorted(pool, key=lambda x: sha256(x["id"].encode()).digest()):
        if entry["before"] != entry["after"]:
            changed.append(entry)
        elif entry["result"] == "b":
            losses.setdefault(entry["game"], entry)
    return changed[:400]+list(losses.values())
