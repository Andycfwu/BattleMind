"""Post-fit descriptive check of contextual support behind vocabulary coverage."""
from collections import Counter
import json

from battlemind.environment import ROOT, sha256
from battlemind.event_scale import DATA


def support():
    data = ROOT/"datasets/events-3c2-1/events.jsonl"
    reference = ROOT/"runs/action-phase3a-1"
    manifest = json.loads((reference/"hashes.json").read_bytes())
    if sha256(data) != DATA or any(sha256(reference/p) != manifest["artifacts"][p]
                                    for p in ("menus.jsonl","targets.jsonl")):
        raise ValueError("Changed inputs")
    actor, pair, counts = Counter(), Counter(), Counter()
    with data.open("rb") as events:
        for line in events:
            _, part, rows = json.loads(line)
            if part == "fit":
                for a,b,_,_,_,t in rows:
                    actor[a,t] += 1
                    pair[a,b,t] += 1
    with (reference/"menus.jsonl").open("rb") as menus, (reference/"targets.jsonl").open("rb") as targets:
        for m,t in zip(menus,targets,strict=True):
            menu, meta = json.loads(m), json.loads(t)
            if any(menu[k]!=meta[k] for k in ("battle","decision")):
                raise ValueError("Misaligned menus")
            if meta["partition"] != "development_check" or meta["group"] != "ordinary":
                continue
            opts = menu["candidates"]
            fields = dict(k.split("|")[1].split("=") for k,_ in opts[0]["values"]
                          if "|using=" in k or "|against=" in k)
            a,b = fields["using"], fields["against"]
            counts["menus"] += 1
            for cutoff in (1,10):
                counts[f"actor_{cutoff}"] += int(all(actor[a,c["token"]] >= cutoff for c in opts))
                counts[f"pair_{cutoff}"] += int(all(pair[a,b,c["token"]] >= cutoff for c in opts))
    return counts


if __name__ == "__main__":
    print(json.dumps(support()))
