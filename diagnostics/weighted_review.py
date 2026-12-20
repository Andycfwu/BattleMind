"""Read-only reproduction and post-hoc sensitivity to repeated observer snapshots."""
from collections import Counter
from hashlib import sha256
import json

from .phase7_budget import OUT, ROOT, read
from .weighted_results import RELEASE, blocks, report

RUN = ROOT / "runs/weighted-7c-1"


def unique(rows, old):
    seen = set(old)
    for row in rows:
        digest = row["snapshot_sha256"]
        if digest not in seen:
            yield row
        seen.add(digest)


def review():
    for base, files in ((RUN, read(RUN/"complete.json")["hashes"]),
                        (ROOT, read(RUN/"freeze.json")["hashes"])):
        if any(sha256((base/name).read_bytes()).hexdigest() != h for name, h in files.items()):
            raise ValueError("Probe source or output changed")
    earlier = OUT/"review/actions.jsonl"
    if sha256(earlier.read_bytes()).hexdigest() != read(earlier.with_name("hashes.json"))[earlier.name]:
        raise ValueError("Changed 7B records")
    previous = list(map(json.loads, earlier.read_bytes().splitlines()))
    rows = list(map(json.loads, (RUN/"decisions.jsonl").read_bytes().splitlines()))

    def identities(items):
        return {(r["game"], r["decision_id"]) for r in items}

    if (len(identities(rows)) != len(rows) or identities(rows) & identities(previous)
            or any(r["sampled"]["nodes"] != r["weighted"]["nodes"] for r in rows)
            or read(RUN/"summary.json") != read(RELEASE.with_name("summary.json"))
            or json.loads(json.dumps(blocks(rows))) != read(RELEASE)):
        raise ValueError("Release or identity check failed")
    old = {r["snapshot_sha256"] for r in previous}
    roots = [r for r in rows if "metrics" in r]
    changed = Counter(arm for r in roots if r["changed"]
                      for arm, metrics in r["metrics"].items() if metrics["agreement"])
    return dict(repeated_7b_requests=sum(r["snapshot_sha256"] in old for r in rows),
                repeated_7b_roots=sum(r["snapshot_sha256"] in old for r in roots),
                reference_agreement_on_changes=changed,
                distinct_only=report(blocks(unique(rows, old))),
                without_reused_worlds=report(blocks(
                    r for r in roots if len({d["index"] for d in r["draws"]}) == len(r["draws"]))))


if __name__ == "__main__":
    print(json.dumps(review(), allow_nan=False, indent=2))
