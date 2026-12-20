"""Offline Phase 4C aggregates from the retained 3C.2 Metamon slice.

Each occurrence is one active species on one side of one game. Only distinct
corroborated public move events count. Non-use, early KOs and missing/terminal
events censor these sets. They do not establish the complete equipped moveset.
The optional check partition is solely for measuring this proxy after fitting.

Local noncommercial derivative of jakegrigsby/metamon-parsed-replays
(CC BY-NC 4.0). Keep both outputs private. No downloads or live clients.
"""
import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass, field
import hashlib
from importlib.metadata import version
import os
from pathlib import Path
import time

import orjson
from poke_env.data import GenData, to_id_str

from battlemind import event_archive as archive, public_events as public
from battlemind.environment import ROOT, sha256

VERSION = "public-move-sets-1"
PREFIX = ROOT / ".local/gen1ou-v6-192m.part"
PILOT = ROOT / "runs/action-phase3c-1/report.json"
DATASET = ROOT / "datasets/events-3c2-1"
GAMES = {"fit": 5973, "validation": 701, "check": 1086}
COPY = {"metronome", "mimic", "mirrormove", "transform"}
UNSUPPORTED = COPY | {"nomove", "struggle", "fight", "recharge", "dig", "fly",
                      "guillotine", "horndrill", "fissure", "doubleteam", "minimize"}


def check_time() -> None:
    deadline = os.environ.get("BM_COMPARE_DEADLINE")
    if deadline and time.monotonic() >= float(deadline):
        raise TimeoutError("Public move extraction deadline")


def catalogs() -> tuple[set[str], set[str]]:
    """Check generation and standard OU exclusions, not joint learnset legality."""
    if version("poke-env") != "0.16.1":
        raise ValueError("Unexpected poke-env version")
    dex = GenData.from_gen(1)
    species = {s for s, p in dex.pokedex.items() if 1 <= (p.get("num") or 0) <= 149
               and not p.get("forme") and s == to_id_str(p.get("name", ""))}  # Mewtwo and Mew are Uber.
    moves = {m for m, data in dex.moves.items() if 1 <= (data.get("num") or 0) <= 164}
    return species, moves - UNSUPPORTED


@dataclass
class Population:
    species: set[str]
    moves: set[str]
    sets: dict[str, Counter] = field(default_factory=lambda: defaultdict(Counter))
    counts: Counter = field(default_factory=Counter)
    excluded: Counter = field(default_factory=Counter)
    sizes: Counter = field(default_factory=Counter)
    events: Counter = field(default_factory=Counter)

    def add(self, pair: tuple, counts: Counter, copies: tuple[bool, bool]) -> None:
        self.events.update(counts)
        self.counts["games"] += 1
        before = self.counts["admitted"]
        for seq, copy_seen in zip(pair, copies, strict=True):
            # Species Clause gives identity within a side. Never merge two
            # opposing Tauros or pool the same player's encounters across games.
            by_actor = defaultdict(set)
            for context, token in seq:
                seen = by_actor[context.actor]
                if token and token.startswith("move:"):
                    seen.add(token[5:])
            for actor, seen in by_actor.items():
                self.counts["actor_records"] += 1
                # paired() drops unsupported tokens without indicating which
                # side. Exclude BOTH views of such games, including engine moves.
                # A copied slot can produce an otherwise plausible later token.
                if counts["unsupported"]:
                    self.excluded["unsupported_event_in_game"] += 1
                elif copy_seen or "ditto" in by_actor:
                    self.excluded["copy_or_transform_in_view"] += 1
                elif len(by_actor) > 6:
                    self.excluded["too_many_species_in_view"] += 1
                elif actor not in self.species:
                    self.excluded["unknown_species"] += 1
                elif not seen:
                    self.excluded["no_corroborated_move"] += 1
                elif len(seen) > 4:
                    self.excluded["too_many_moves"] += 1
                elif seen - self.moves or seen & UNSUPPORTED:
                    self.excluded["unsupported_move"] += 1
                else:
                    self.sets[actor][tuple(sorted(seen))] += 1
                    self.counts["admitted"] += 1
                    self.sizes[str(len(seen))] += 1
        self.counts["games_with_sets"] += int(before < self.counts["admitted"])

    def report(self, partition: str, source: dict) -> dict:
        if partition not in {"fit", "check"} or not self.counts["admitted"]:
            raise ValueError("Invalid or empty public move partition")
        if self.counts["admitted"] + self.excluded.total() != self.counts["actor_records"]:
            raise ValueError("Actor counts do not reconcile")
        coverage = dict(self.counts, species=len(self.sets), sets_by_size=dict(self.sizes),
                        excluded=dict(self.excluded), public_event_counts=dict(self.events))
        return dict(version=VERSION, partition=partition, source=source, coverage=coverage,
                    sets={s: [[list(ms), n] for ms, n in sorted(table.items())]
                          for s, table in sorted(self.sets.items())})


def copy_risk(observer: dict) -> bool:
    # The opposing view may show a copy even if no transition was decoded.
    # Use this only to veto the whole acting view, never to populate its sets.
    for state in observer["states"]:
        foe = state.get(public.FOE) or {}
        if (foe.get("name") == "ditto" or (state.get("opponent_prev_move") or {}).get("name") in COPY
                or any(m["name"] in COPY for m in (foe.get("moves") or []))):
            return True
    return False


def extract(include_check: bool) -> dict[str, dict]:
    check_time()
    import lz4.frame
    from battlemind.event_scale import DATA

    manifest = orjson.loads((DATASET / "manifest.json").read_bytes())
    path = DATASET / "events.jsonl"
    if (manifest["games"] != GAMES or manifest["data"] != DATA or sha256(path) != DATA
            or manifest["pilot"] != archive.PILOT or sha256(PILOT) != archive.PILOT
            or manifest["prefix"] != archive.HASH):
        raise ValueError("Changed 3C.2 inputs or split")
    seen = set(orjson.loads(PILOT.read_bytes())["partitions"])
    vocab = catalogs()
    populations = {part: Population(*vocab) for part in (("fit", "check") if include_check else ("fit",))}
    source = dict(prefix=archive.HASH, pilot=archive.PILOT, data=DATA,
                  manifest=sha256(DATASET / "manifest.json"), extractor=sha256(Path(__file__)),
                  archive_parser=sha256(Path(archive.__file__)), public_parser=sha256(Path(public.__file__)),
                  species=hashlib.sha256(orjson.dumps(sorted(vocab[0]))).hexdigest(),
                  moves=hashlib.sha256(orjson.dumps(sorted(vocab[1]))).hexdigest())
    check_time()
    groups = archive.archive_groups(PREFIX, Counter())  # verifies pinned bytes before decoding
    totals = Counter()
    with path.open("rb") as retained:
        for key in sorted(groups):
            check_time()
            views = groups.pop(key)
            if len(views) != 2 or views[0][0] != views[1][0]:
                continue
            part = archive.partition(views[0][0])
            if not part:
                continue
            records = [orjson.loads(lz4.frame.decompress(blob)) for _, blob in views]
            local = Counter()
            pair = public.paired(records, local)
            if pair is None or not (rows := list(archive.examples(pair))):
                continue
            digest = public.fingerprint(pair)
            if digest in seen:
                continue
            seen.add(digest)
            # Rebuild the exact original stream in the same traversal order.
            # This binds each per-view pair to its game and partition without
            # guessing the POV boundary in the flattened 3C.2 file.
            if retained.readline() != orjson.dumps([digest, part, rows]) + b"\n":
                raise ValueError("3C.2 event or partition mismatch")
            totals[part] += 1
            if part in populations:
                copies = copy_risk(records[1]), copy_risk(records[0])
                populations[part].add(pair, local, copies)
        if retained.read(1) or totals != GAMES:
            raise ValueError("Incomplete 3C.2 reconstruction")
    return {part: data.report(part, source) for part, data in populations.items()}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path, help="Fresh fit JSON")
    parser.add_argument("--check-output", type=Path, help="Separate evaluation-only JSON")
    args = parser.parse_args()
    paths = {"fit": args.output}
    if args.check_output:
        paths["check"] = args.check_output
    if len({p.resolve() for p in paths.values()}) != len(paths) or any(p.exists() for p in paths.values()):
        raise FileExistsError("Expected distinct fresh files")
    reports = extract("check" in paths)
    for part, path in paths.items():
        check_time()
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as stream:
            stream.write(orjson.dumps(reports[part], option=orjson.OPT_SORT_KEYS) + b"\n")
        print(part, sha256(path), reports[part]["coverage"], flush=True)


if __name__ == "__main__":
    main()
