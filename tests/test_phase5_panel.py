from dataclasses import replace
import json

import pytest

pytest.importorskip("torch")
from diagnostics import phase5_budget as budget
from diagnostics.phase5_collect import overlap, packs, read, schedule, team_partition
from battlemind.adapter import snapshot_request
from battlemind.environment import ROOT
from battlemind.planning import REFERENCES
from battlemind.runner import make_policy, scheduled_match


def test_real_schedule_and_reservations(tmp_path, monkeypatch):
    monkeypatch.setattr(budget, "OUT", tmp_path/"new")
    budget.initialize()
    with pytest.raises(FileExistsError):
        budget.initialize()
    ledger = read(budget.OUT/"ledger.json")
    assert ledger["remaining_games"] == 3600
    for name, spec in budget.SPEC["phases"].items():
        if name not in ("fit","anchors"):
            continue
        cells = list(schedule(spec))
        assert 24 * len(cells) == spec["games"]
        assert len({k for k,*_ in cells}) == len(cells)
        for _,pack,_,cfg in cells:
            assert team_partition(pack) == ("fit" if name == "fit" else "dev")
            assert cfg.concurrency == 1 and cfg.seed == spec["seed"]
            assert len({(tuple(t.values()),c) for t,c in (scheduled_match(i,4) for i in range(24))}) == 24
    assert ledger["phases"]["final"]["reserved"] == 2304
    for name in ["selection","transfer","final"]:
        with pytest.raises(ValueError, match="incomplete"):
            budget.command(ledger,name,"collect",500,[])
    with pytest.raises(ValueError, match="reservation"):
        budget.command(ledger,"fit","collect",1201,[])
    assert read(budget.OUT/"ledger.json") == ledger


def test_roster_and_cross_partition_guards():
    files = [ROOT/file for pack in packs().values() for file in pack]
    assert len(set(files)) == 48
    records = []
    for pack, names in packs().items():
        for name in names:
            blocks = (ROOT/name).read_text().strip().split("\n\n")
            assert len(blocks)==6 and all("EVs: 252 HP" in b for b in blocks)
            records.append(dict(partition=team_partition(pack),roster=sorted(b.splitlines()[0] for b in blocks),
                                sets=[b.splitlines()[0]+str(sorted(b.splitlines()[2:])) for b in blocks]))
    assert overlap(records)["fit-test"]["total_slots"] == 72
    records[-1]["sets"] = records[0]["sets"]
    with pytest.raises(ValueError,match="near copy"):
        overlap(records)
    with pytest.raises(ValueError,match="roster"):
        overlap(records[:-1]+[records[0]])


@pytest.mark.parametrize("name", REFERENCES)
def test_heldout_references_are_observer_only_and_legal(name,tracker,turn_request):
    obs,mapping = snapshot_request(turn_request,1,tracker)
    agent = make_policy(name,52)
    assert agent.choose(obs) in mapping
    assert agent.choose(replace(obs, request_kind="forced_switch",
                                legal_actions=(obs.legal_actions[-1],))) == "switch:2"
    with pytest.raises(TypeError):
        agent.choose(turn_request)
