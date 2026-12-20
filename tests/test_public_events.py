from collections import Counter
from copy import deepcopy

import numpy as np
import pytest

from battlemind.public_events import (OWN, FOE, Context, context, label, paired, fingerprint,
                                      partition, sample)


def state(a="chansey", b="starmie"):
    return {OWN: {"name": a, "moves": [{"name": m} for m in ("softboiled", "icebeam", "sing")]},
            FOE: {"name": b, "moves": []}, "format": "gen1ou", "forced_switch": False,
            "available_switches": [{"name": "zapdos"}, {"name": "alakazam"}],
            "opponent_prev_move": {"name": "nomove"}}


def test_only_active_species_and_no_suffix():
    a, b = state(), state("starmie", "chansey")
    left = dict(states=[a, deepcopy(a)], actions=[2, -1])
    right = dict(states=[b, deepcopy(b)], actions=[-1, -1])
    ctx = paired([left, right], Counter())[0][0][0]
    a.update(battle_won=True, player="account", available_switches=[], reward=5)
    a[OWN].update(moves=[], hp_pct=.12)
    a[FOE]["moves"] = [{"name": "secret"}]
    left["states"][1][OWN]["name"] = right["states"][1][FOE]["name"] = "tauros"
    left["actions"][0] = -1
    assert paired([left, right], Counter())[0][0][0] == ctx == Context("chansey", "starmie")


def test_sorted_indices_and_target_only_evidence():
    a, b = state(), state("starmie", "chansey")
    after = deepcopy(b)
    after["opponent_prev_move"]["name"] = "softboiled"
    after[FOE]["moves"] = [{"name": "softboiled", "current_pp": 15}]
    assert label(a, 2, b, after)[0] == "move:softboiled"
    assert label(a, 2, after, after)[0] is None
    assert label(a, -1, b, after)[0] is None
    assert label(a, 0, b, after)[0] is None
    after[FOE]["name"] = "alakazam"
    assert label(a, 4, b, after)[0] == "switch:alakazam"
    assert label(a, 5, b, after)[0] is None


def test_remove_forced_then_check_mirrors():
    a, b = state(), state("starmie", "chansey")
    left = dict(states=[a, dict(a, forced_switch=True), a], actions=[-1, 4, -1])
    right = dict(states=[b, b], actions=[-1, -1])
    counts = Counter()
    seq = paired([left,right], counts)
    assert counts["replacement"] == 1 and len(seq[0]) == 1
    assert fingerprint(seq) == fingerprint(seq[::-1])
    assert paired([left,left], counts) is None
    assert partition("2023-11-10") != partition("2023-11-11") != partition("2023-11-21")


def test_corrupted_prefix_rejected(tmp_path):
    pytest.importorskip("lz4.frame")
    path = tmp_path/"prefix"
    path.write_bytes(b"broken")
    with pytest.raises(ValueError, match="prefix"):
        sample(path)


def test_train_only_and_all_or_nothing():
    pytest.importorskip("torch")
    from battlemind.event_pilot import Prior
    c = context(state())
    menu = ["move:sing", "switch:zapdos"]
    m = Prior([[(c, menu[0]), (c, menu[0]), (c, menu[1])]])
    before = m.base.clone()
    assert m.batch([[(Context("unseen","other"), "unknown_move")]])[:3].sum() == 0
    assert m.base.equal(before)
    base = np.array([.5, .5])
    assert m.adjust(c, menu, base, True, 0) is base
    assert m.adjust(c, [menu[0], "switch:unknown"], base, True) is base
    assert m.adjust(Context("unknown", c.defender), menu, base, True) is base
    p = m.adjust(c, menu, base, True)
    assert p[0] > p[1] > 0 and p.sum() == pytest.approx(1)
    np.testing.assert_allclose(m.adjust(c, menu[::-1], base, True), p[::-1])
