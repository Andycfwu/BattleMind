"""Offline only. Keep reconstructed labels separate from the two public inputs."""
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
import io
import json
import re
import tarfile

REV = "7d82b873647dee35a62e7b63cd253e5d273cbe87"
URL = f"https://huggingface.co/datasets/jakegrigsby/metamon-parsed-replays/resolve/{REV}/gen1ou.tar.gz"
DIGEST = "d4e539e1dfc9d1a2f6130bbee95e2beca0e8b28f729efff6cefceea929be9c2e"
SIZE = 8 * 1024**2
OWN = "player_active_pokemon"
FOE = "opponent_active_pokemon"


@dataclass(frozen=True)
class Context:
    actor: str
    defender: str


def context(state):
    return Context(state[OWN]["name"], state[FOE]["name"])


def label(state, action, before, after):
    """before/after are opposite POV. Post-event evidence is target-only."""
    if not 0 <= action <= 8:
        return None, "missing"
    old, new = before[FOE], after[FOE]
    if action >= 4:
        options = sorted(state["available_switches"], key=lambda p: p["name"])
        if (action-4 < len(options) and old["name"] != new["name"]
                and options[action-4]["name"] == new["name"]):
            return "switch:" + new["name"], "switch"
        return None, "uncertain_switch"
    moves = sorted(state[OWN]["moves"], key=lambda m: m["name"])
    if action >= len(moves) or old["name"] != new["name"]:
        return None, "changed_or_missing"
    move = moves[action]["name"]
    if move in {"nomove", "struggle", "fight", "recharge", "metronome", "mimic", "transform", "mirrormove"}:
        return None, "unsupported"
    prior = {m["name"]: m["current_pp"] for m in old["moves"]}
    revealed = [m for m in new["moves"] if m["name"] == move]
    if (after["opponent_prev_move"]["name"] == move and len(revealed) == 1
            and (move not in prior or prior[move] == revealed[0]["current_pp"] + 1)):
        return "move:" + move, "move"
    return None, "uncorroborated"


def ordinary(record, counts):
    out = []
    for s, a in zip(record["states"], record["actions"], strict=True):
        if s["format"] != "gen1ou" or type(a) is not int or not -1 <= a <= 8:
            raise ValueError("Unexpected format or action")
        if s["forced_switch"]:
            counts["replacement"] += 1
        else:
            out.append((s, a))
    return out


def paired(records, counts):
    a, b = [ordinary(r, counts) for r in records]
    if len(a) != len(b) or any(context(x) != Context(y[FOE]["name"], y[OWN]["name"])
                                 for (x, _), (y, _) in zip(a, b)):
        counts["misaligned_rows"] += len(a) + len(b)
        return None
    sequences = []
    for own, other in ((a,b), (b,a)):
        seq = []
        for i, (s, action) in enumerate(own):
            ctx = context(s)
            if i+1 == len(own):
                counts["terminal"] += 1
                break
            token, reason = label(s, action, other[i][0], other[i+1][0])
            counts[reason] += 1
            seq.append((ctx, token))
        sequences.append(tuple(seq))
    return tuple(sequences)


def fingerprint(pair):
    return sha256(repr(sorted(map(repr, pair))).encode()).hexdigest()


def partition(date):
    return "fit" if date <= "2023-11-10" else "validation" if date <= "2023-11-20" else "check"


def sample(path):
    import lz4.frame

    with path.open("rb") as handle:
        data = handle.read(SIZE + 1)
    if len(data) != SIZE or sha256(data).hexdigest() != DIGEST:
        raise ValueError("Unexpected pinned archive prefix")
    groups = defaultdict(list)
    # Only this exact prefix is supported. Stop at the known partial tar boundary.
    with tarfile.open(fileobj=io.BytesIO(data), mode="r|gz") as archive:
        try:
            for member in archive:
                if not member.isfile():
                    continue
                match = re.fullmatch(r"gen1ou/\d{4}/\d{2}/((?:smogtours-)?gen1ou-\d+)_.*_(\d\d-\d\d-\d{4})_.*\.json\.lz4", member.name)
                if not match or member.size > 1_000_000:
                    raise ValueError("Unexpected member")
                blob = archive.extractfile(member).read()
                day = datetime.strptime(match[2], "%m-%d-%Y").date().isoformat()
                groups[match[1]].append((day, blob))
        except tarfile.ReadError:
            if sum(map(len, groups.values())) != 906:
                raise
    counts, seen, games = Counter(), set(), {}
    for key, views in sorted(groups.items()):
        if len(views) != 2 or views[0][0] != views[1][0]:
            counts["unpaired_games"] += 1
            continue
        local = Counter()
        pair = paired([json.loads(lz4.frame.decompress(b)) for _, b in views], local)
        if pair is None or not any(t for seq in pair for _, t in seq):
            counts["unusable_games"] += 1
            counts.update(local)
            continue
        digest = fingerprint(pair)
        if digest in seen:
            counts["duplicate_games"] += 1
            continue
        seen.add(digest)
        counts.update(local)
        examples = [(ctx, t) for seq in pair for ctx, t in seq if t]
        games[digest] = (partition(views[0][0]), examples)
    if len(games) > 500:
        raise ValueError("Pilot cap exceeded")
    return games, counts
