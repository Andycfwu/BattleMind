"""Describe the leverage of the two frozen risk estimates on identical legal menus."""
import argparse
from collections import Counter, defaultdict
from dataclasses import asdict
from pathlib import Path

import orjson

from battlemind.comparison import HOME, write
from battlemind.environment import sha256
from battlemind.move_belief import Table, load, risk
from battlemind.schema import snapshot_from_dict
from battlemind.tactics import candidates

if __package__:
    from diagnostics.value_transfer import phase_records, read
else:
    from value_transfer import phase_records, read


def transition(before: str, after: str) -> str:
    if before == after:
        return "unchanged"
    return before.split(":")[0] + "_to_" + after.split(":")[0]


def measure(row: dict, table: Table) -> tuple[dict,dict] | None:
    info = row["policy_evaluation"]
    if not info.get("projection"):
        return None
    obs = snapshot_from_dict(row["observation"])
    legal = candidates(obs)
    values = {k:v+info["projection"]["adjustment"][k] for k,v in info["tactical_scores"].items()}
    if not legal or list(values) != [a.id for a in obs.legal_actions]:
        raise ValueError("Unsupported menu or changed scores")
    p = info["projection"]["switch_proxy"]
    frequency,conditional = (risk(obs,legal,table,mode,p) for mode in ("frequency","conditional"))
    if (frequency is None) != (conditional is None):
        raise ValueError("Unequal risk coverage")
    if conditional is None:
        if info.get("belief") or row["chosen_action"] != max(values,key=values.get):
            raise ValueError("Abstention changed selection")
        return ({"ordinary":1,"abstained":1},{})
    estimates = [frequency,conditional]
    scores = [{k:v+r.adjustment[k] for k,v in values.items()} for r in estimates]
    base, freq, cond = [max(d,key=d.get) for d in (values,*scores)]
    chosen = {"neural-value":base,"neural-frequency":freq,"neural-belief":cond}[info["route"]]
    if (chosen != row["chosen_action"] or info["route"] != "neural-value" and
            asdict(estimates[int(info["route"]=="neural-belief")]) != info["belief"]):
        raise ValueError("Reported intervention did not reproduce")
    if conditional.revealed == 0 and scores[0] != scores[1]:
        raise ValueError("Cold-start mismatch")
    gaps = [x-y for x,y in zip(scores[0].values(),scores[1].values(),strict=True)]
    counts = dict(ordinary=1, supported=1, with_reveal=int(conditional.revealed>0),
        unequal_scores=int(scores[0]!=scores[1]), unequal_relative_scores=int(max(gaps)-min(gaps)>1e-10),
        frequency_vs_value=int(base!=freq), conditional_vs_value=int(base!=cond), different=int(freq!=cond))
    counts["modes_"+transition(freq,cond)] = 1
    counts["value_conditional_"+transition(base,cond)] = 1
    example = {}
    if freq != cond:
        example = dict(request=row["decision_id"], revealed=conditional.revealed,
            active=conditional.species, value=base, frequency=freq, conditional=cond,
            frequency_scores=scores[0], conditional_scores=scores[1])
    return counts,example


def analyze(phase: str, output: Path) -> None:
    if output.exists() or output.resolve().parent != HOME.resolve():
        raise ValueError("Use a fresh output in the campaign root")
    frozen,games,_ = phase_records(phase)
    table = load()
    totals, examples = defaultdict(Counter), {}
    for cell,cfg in frozen["configs"].items():
        arm = cfg["agent_a"]
        if arm == "neural-3b":
            continue
        counts = Counter()
        local = HOME/phase
        with (local/cell/"decisions.jsonl").open("rb") as stream:
            for row in map(orjson.loads,stream):
                if row["player"] != "a":
                    continue
                record = measure(row,table)
                if record:
                    flags,example = record
                    counts.update(flags)
                    if example and cell not in examples:
                        examples[cell] = example
        checked = read(local/f"{cell}.json")["review"]["counts"]
        if (counts["ordinary"] != checked["value_menus"] or arm != "neural-value" and
                (checked["belief_modes_differ"] != counts["different"]
                 or checked["belief_menus"] != counts["supported"])):
            raise ValueError("Mismatch with cell audit")
        totals[arm].update(counts)
    report = dict(version="same-menu-1",phase=phase,inventory=sha256(HOME/phase/"hashes.json"),
        script=sha256(Path(__file__)), scope="All ordinary projected menus, including incompletes. No reward.",
        requested=len(games), arms=dict(totals), first_per_cell=examples)
    write(output,report)
    print(sha256(output))
    for arm, counts in totals.items():
        print(arm,dict(counts))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phase",required=True,choices=("4c","final"))
    parser.add_argument("--output",required=True,type=Path)
    args = parser.parse_args()
    analyze(args.phase,args.output)
