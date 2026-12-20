"""Pinned Metamon slice. Keep external metadata and label decoding offline."""
from collections import Counter, defaultdict
from datetime import datetime
import hashlib
from pathlib import Path
import re
import tarfile
from urllib.request import Request, urlopen

import orjson

from .environment import ROOT, sha256
from .public_events import URL, fingerprint, paired

SIZE = 192 * 1024**2
HASH = "4530081f69e15e1dc5dc7b5b4d705307638b03899106b4824ecebe9cdd940e4b"
PILOT = "a20b11d5b82583187f09af73552a6d3074df18c6978a850fa94f102abe74f34c"
NAME = re.compile(r"gen1ou/\d{4}/\d{2}/((?:smogtours-)?gen1ou-\d+)_.*_(\d\d-\d\d-\d{4})_.*\.json\.lz4")


def fetch(path):
    with urlopen(Request(URL, headers={"Range": f"bytes=0-{SIZE-1}"}), timeout=60) as stream:
        if stream.status != 206 or stream.headers["Content-Range"] != f"bytes 0-{SIZE-1}/1259848040":
            raise ValueError("Expected bounded archive response")
        with path.open("xb") as out:
            while out.tell() < SIZE:
                block = stream.read(min(1024**2, SIZE-out.tell()))
                if not block:
                    raise ValueError("Incomplete range")
                out.write(block)
    if sha256(path) != HASH:
        raise ValueError("Changed range")


def partition(day):
    if day < "2023-08-01":
        return "fit"
    if day < "2023-10-01":
        return "validation"
    if day.startswith("2023-12-"):
        return "check"
    return None


def archive_groups(path, counts):
    groups = defaultdict(list)
    with path.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != HASH:
            raise ValueError("Archive prefix mismatch")
        f.seek(0)
        with tarfile.open(fileobj=f, mode="r|gz") as tar:
            try:
                for item in tar:
                    if not item.isfile():
                        continue
                    m = NAME.fullmatch(item.name)
                    if not m:
                        counts["unsupported_filename_views"] += 1
                        continue
                    if item.size > 1_000_000:
                        raise ValueError("Unexpected member size")
                    blob = tar.extractfile(item).read()
                    day = datetime.strptime(m[2], "%m-%d-%Y").date().isoformat()
                    groups[m[1]].append((day, blob))
            except tarfile.ReadError as exc:
                # Pinned partial tar ends inside a member.
                if "unexpected end" not in str(exc) or sum(map(len, groups.values())) != 17520:
                    raise
    return groups


def examples(pair):
    # Advance context even on missing labels. No previous target is an input.
    for seq in pair:
        previous = ("start", "start")
        for i, (ctx, token) in enumerate(seq):
            if token:
                yield (ctx.actor, ctx.defender, *previous, min(i, 60), token)
            previous = ctx.actor, ctx.defender


def extract(path, output):
    import lz4.frame

    pilot = ROOT/"runs/action-phase3c-1/report.json"
    if sha256(pilot) != PILOT:
        raise ValueError("Changed pilot partition manifest")
    seen = set(orjson.loads(pilot.read_bytes())["partitions"])
    counts, games = Counter(), Counter()
    groups = archive_groups(path, counts)
    with output.open("xb") as out:
        for key in sorted(groups):
            views = groups.pop(key)
            if len(views) != 2 or views[0][0] != views[1][0]:
                counts["unpaired_or_conflicting"] += 1
                continue
            part = partition(views[0][0])
            if not part:
                counts["quarantine"] += 1
                continue
            local = Counter()
            pair = paired([orjson.loads(lz4.frame.decompress(v)) for _, v in views], local)
            if pair is None or not (rows := list(examples(pair))):
                counts["unusable"] += 1
                continue
            digest = fingerprint(pair)
            if digest in seen:
                counts["duplicate_or_pilot"] += 1
                continue
            seen.add(digest)
            games[part] += 1
            counts.update(local)
            out.write(orjson.dumps([digest, part, rows]) + b"\n")
    if not 5000 <= sum(games.values()) <= 10000 or min(games[p] for p in ("fit","validation","check")) < 300:
        raise ValueError(f"Insufficient distinct games {games}")
    return dict(games=games, counts=counts, prefix=HASH, pilot=PILOT, data=sha256(output))


if __name__ == "__main__":
    import argparse
    import time

    parser = argparse.ArgumentParser()
    parser.add_argument("--prefix", type=Path, required=True)
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    start = time.monotonic()
    if args.fetch:
        fetch(args.prefix)
    report = extract(args.prefix, args.output/"events.jsonl")
    report.update(seconds=time.monotonic()-start, source=sha256(Path(__file__)),
                  parser=sha256(Path(__file__).with_name("public_events.py")),
                  plan=sha256(ROOT/"docs/HUMAN-SCALE-PLAN.md"))
    (args.output/"manifest.json").write_bytes(orjson.dumps(report, option=orjson.OPT_INDENT_2))
    print(report)
