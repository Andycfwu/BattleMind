"""Synthetic offline examples only. No retained replays or model training."""
from collections import Counter
from copy import deepcopy
import sys

import pytest

orjson = pytest.importorskip("orjson")

from battlemind.public_events import Context, OWN, FOE, paired, fingerprint
from diagnostics import prepare_move_beliefs as prep


def population():
    return prep.Population({"tauros", "starmie", "chansey"},
                           {"icebeam", "blizzard", "surf", "thunderbolt", "recover"})


def test_view_local_distinct_sets_and_censoring():
    a = Context("starmie", "starmie")
    b = Context("chansey", "starmie")
    pair = (((a, "move:surf"), (a, "move:surf"), (a, "move:blizzard"),
             (b, "switch:starmie"), (a, None)), ((a, "move:thunderbolt"),))
    data = population()
    data.add(pair, Counter(), (False, False))
    report = data.report("fit", {})
    assert report["sets"] == {"starmie": [[["blizzard", "surf"], 1], [["thunderbolt"], 1]]}
    assert report["coverage"]["excluded"] == {"no_corroborated_move": 1}
    assert report["coverage"]["actor_records"] == 3
    assert report["coverage"]["sets_by_size"] == {"1": 1, "2": 1}
    assert fingerprint(pair) == fingerprint(pair[::-1])


def test_copy_risk_is_only_a_veto():
    state = {OWN: {"moves": [{"name": "mimic"}]}, FOE: {"moves": [{"name": "secret"}]},
             "opponent_prev_move": {"name": "surf"}}
    assert not prep.copy_risk({"states": [state]})
    state[FOE]["moves"].append({"name": "mimic"})
    assert prep.copy_risk({"states": [state]})
    ctx = Context("starmie", "starmie")
    data = population()
    pair = (((ctx, "move:surf"),), ((ctx, "move:recover"),))
    data.add(pair, Counter(), (True, False))
    data.add(pair, Counter(unsupported=1), (False, False))
    assert data.report("fit", {})["sets"] == {"starmie": [[["recover"], 1]]}
    assert data.excluded == {"unsupported_event_in_game": 2, "copy_or_transform_in_view": 1}


def test_actor_guards_and_unknowns():
    data = population()
    ctx = Context("starmie", "tauros")
    seq = [(ctx, "move:" + m) for m in data.moves]
    seq += [(Context("unknown", "tauros"), "move:surf"), (Context("tauros", "tauros"), "move:mimic")]
    data.add((seq, ()), Counter(), (False, False))
    assert data.excluded == {"unknown_species": 1, "too_many_moves": 1, "unsupported_move": 1}
    with pytest.raises(ValueError, match="empty"):
        data.report("fit", {})
    species, moves = prep.catalogs()
    assert {"starmie", "tauros", "chansey"} <= species
    assert {"mew", "mewtwo", "taurospaldeacombat"}.isdisjoint(species)
    assert prep.UNSUPPORTED.isdisjoint(moves) and {"sing", "recover", "psychic"} <= moves


def records(move):
    # "secret" is present in a reconstructed menu but never corroborated.
    def state():
        return {OWN: {"name": "starmie", "moves": [{"name": move}, {"name": "secret"}]},
                FOE: {"name": "starmie", "moves": []}, "format": "gen1ou", "forced_switch": False,
                "opponent_prev_move": {"name": "nomove"}}

    left, right = state(), state()
    after = deepcopy(right)
    after[FOE]["moves"] = [{"name": move, "current_pp": 14}]
    after["opponent_prev_move"]["name"] = move
    return [dict(states=[left, left], actions=[int(move > "secret"), -1], player="private-account"),
            dict(states=[right, after], actions=[-1, -1], winner="private-account")]


def test_exact_replay_split_with_pilot_and_mirrored_duplicates(tmp_path, monkeypatch):
    pytest.importorskip("torch")
    lz4 = pytest.importorskip("lz4.frame")
    from battlemind import event_scale

    train, validate, check, pilot = map(records, ("surf", "recover", "blizzard", "icebeam"))
    cases = [(train, "2023-07-01"), (train[::-1], "2023-07-02"), (pilot, "2023-07-03"),
             (validate, "2023-09-01"), (check, "2023-12-02")]
    groups = {i: [(day, lz4.compress(orjson.dumps(r))) for r in game]
              for i, (game, day) in enumerate(cases)}
    monkeypatch.setattr(prep.archive, "archive_groups", lambda *_: groups.copy())
    monkeypatch.setattr(prep, "DATASET", tmp_path)
    monkeypatch.setattr(prep, "GAMES", dict(fit=1, check=1, validation=1))
    monkeypatch.setattr(prep, "PILOT", tmp_path/"pilot.json")
    prep.PILOT.write_bytes(orjson.dumps({"partitions": [fingerprint(paired(pilot, Counter()))]}))
    monkeypatch.setattr(prep.archive, "PILOT", prep.sha256(prep.PILOT))
    lines = []
    for game, part in ((train, "fit"), (validate, "validation"), (check, "check")):
        pair = paired(game, Counter())
        lines.append(orjson.dumps([fingerprint(pair), part, list(prep.archive.examples(pair))]) + b"\n")

    def freeze(data):
        file = tmp_path/"events.jsonl"
        file.write_bytes(data)
        monkeypatch.setattr(event_scale, "DATA", prep.sha256(file))
        manifest = dict(games=prep.GAMES, prefix=prep.archive.HASH, pilot=prep.archive.PILOT, data=event_scale.DATA)
        (tmp_path/"manifest.json").write_bytes(orjson.dumps(manifest))

    freeze(b"".join(lines))
    both = prep.extract(True)
    assert prep.extract(False) == {"fit": both["fit"]}
    assert both["fit"]["sets"] == {"starmie": [[["surf"], 1]]}
    assert both["check"]["sets"] == {"starmie": [[["blizzard"], 1]]}
    assert both["check"]["partition"] == "check"
    assert all(s not in orjson.dumps(both) for s in (b"secret", b"private-account", b"2023-07-01"))
    freeze(b"".join(lines).replace(b'"fit"', b'"check"'))
    with pytest.raises(ValueError, match="partition mismatch"):
        prep.extract(True)


def test_fresh_files_and_deadline(tmp_path, monkeypatch):
    output = str(tmp_path/"same.json")
    monkeypatch.setattr(sys, "argv", ["prep", "--output", output, "--check-output", output])
    monkeypatch.setattr(prep, "extract", lambda *_: pytest.fail("Must stop before extraction"))
    with pytest.raises(FileExistsError):
        prep.main()
    monkeypatch.setenv("BM_COMPARE_DEADLINE", "0")
    with pytest.raises(TimeoutError):
        prep.check_time()
