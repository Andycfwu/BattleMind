"""Phase 5 inference and auditing, no servers or weights required for the scoreboard."""
from copy import deepcopy
import csv
from hashlib import sha256
from io import StringIO
import json
import xml.etree.ElementTree as ET

import pytest

from diagnostics.phase5_report import (FIELDS, PANEL, ROOT, blocks, chart, check_schedule, decode, export_chart,
                                       pair_clusters, rating, record, results, score_gap)


def scenario():
    plan = json.loads((ROOT/"configs/phase5.json").read_bytes())
    plan["bootstrap"]["draws"] = 100
    groups = {}
    for k,spec in plan["phases"].items():
        if not spec["games"]:
            continue
        groups[k] = [dict(agent=agent.replace("selected","plan-tree"),pack=pack,opponent=opp,
            cycle=cycle,match=i,result="a" if agent in ("selected","plan-tree") else "draw")
            for agent in spec["agents"] for pack in spec["packs"] for opp in spec["opponents"]
            for cycle in range(spec["cycles"]) for i in range(24)]
    return groups,plan


def packed(games):
    s = StringIO()
    writer = csv.writer(s)
    writer.writerow(FIELDS)
    writer.writerows(blocks(games))
    s.seek(0)
    return s


def test_published_blocks_reproduce_held_out_comparison_and_chart():
    """Reproduce the reported result on a source-only checkout, without private runs."""
    folder = ROOT / "docs/phase5"
    raw = (folder / "blocks.csv").read_bytes().replace(b"\r\n", b"\n")
    assert sha256(raw).hexdigest() == "8ad1e003d625e2bd772ba879c09c3a9b80740ced37cd30e0b3b2701a31c3d371"
    plan = json.loads((ROOT / "configs/phase5.json").read_bytes())
    games = decode(StringIO(raw.decode("ascii")), plan)
    assert sum(map(len, games.values())) == 3600
    assert sum(r["result"] == "truncated" for r in games["final"]) == 2
    assert sum(r["result"] == "clause_mismatch" for r in games["fit"]) == 1
    data = results(games, plan)
    gap = data["final"]["plan-tree minus neural-tactical"]["overall"]
    assert gap["matched_blocks"] == 144
    assert gap["delta"] == pytest.approx(.033152334515366436)
    assert gap["interval_95"] == pytest.approx([-.013439764492753631, .0814085144927536])
    assert gap["positive_gate"] is False
    svg = (folder / "scores.svg").read_text(encoding="utf8")
    assert sha256(svg.encode()).hexdigest() == "ac81d4db685698e4cd80c5b6456c63013b69da6b6f72392d7a79b46dc37c4181"
    assert chart(data) == svg


def test_score_from_four_game_blocks():
    groups,plan = scenario()
    decoded = decode(packed(groups),plan)
    info = results(decoded,plan)
    data = info["final"]["plan-tree minus neural-tactical"]
    assert data["overall"]["matched_blocks"]==144
    assert data["overall"]["delta"]==.5 and data["overall"]["interval_95"]==[.5,.5]
    assert data["clustered_pairs_95"]==[.5,.5]
    assert len(data["leave_pair_out"])==18 and len(data["leave_pack_out"])==3
    assert data["reserved_opponents"]["matched_blocks"]==72
    assert rating(decoded["anchors"])==0
    assert score_gap(decoded["final"],"neural-3b","plan-tree")==-.5
    assert info["phases"]["final"]["plan-tree"]["wins"]==576


def test_score_plot_uses_results_and_never_overwrites(tmp_path):
    groups,plan = scenario()
    path = tmp_path/"scores.svg"
    report = results(groups,plan)
    export_chart(report,path)
    svg = ET.parse(path).getroot()
    text = " ".join(svg.itertext())
    assert "2,304" in text and "+50.00" in text and "Tree" in text
    assert len(svg.findall(".//{*}circle"))==6
    assert not svg.findall(".//{*}script")
    with pytest.raises(FileExistsError):
        export_chart(report,path)


def test_missing_quarantine_and_caps_never_become_losses():
    rows = [{"result":s} for s in ("draw","a","b","clause_mismatch","truncated")]
    assert record(rows)==dict(wins=1,losses=1,draws=1,score=.5,caps=1,quarantined=1,requested=5,scored=3)
    assert rating(rows)==0
    assert rating(rows[3:]) is None
    groups,plan = scenario()
    changed = [r for r in groups["final"] if r["agent"]=="plan-tree"]
    changed[0]["result"] = "truncated"
    changed[1]["result"] = "clause_mismatch"
    out = results(decode(packed(groups),plan),plan)
    assert out["phases"]["final"]["plan-tree"]["scored"]==574
    gap = out["final"]["plan-tree minus neural-tactical"]["overall"]
    assert gap["delta"]==.5 and gap["missing_bounds"][0]<.5
    groups["transfer"].pop()
    with pytest.raises(ValueError,match="Partial block"):
        packed(groups)


def test_disjoint_and_complete_panel_required():
    groups,plan = scenario()
    clone = deepcopy(groups)
    clone["selection"][0]["opponent"] = PANEL[-1]
    with pytest.raises(ValueError,match="Unbalanced"):
        check_schedule(clone,plan)
    clone = deepcopy(groups)
    clone["transfer"][0] = clone["transfer"][1]
    with pytest.raises(ValueError,match="Duplicate"):
        packed(clone)
    with pytest.raises(ValueError,match="Unbalanced"):
        check_schedule(clone,plan)
    for r in groups["transfer"]:
        if r["agent"]=="plan-tree":
            r["agent"] = "plan-expect"
    with pytest.raises(ValueError,match="Unbalanced"):
        check_schedule(groups,plan)


def test_cluster_interval_groups_shared_cycles():
    groups,plan = scenario()
    rows = groups["final"]
    # Repeated pairs stay together, so a reversed second cycle cancels every first one.
    for g in rows:
        if g["agent"]=="plan-tree":
            g["result"] = "a" if (g["match"]//4<3) == bool(g["cycle"]) else "b"
    assert pair_clusters(rows,"plan-tree","neural-tactical",plan["bootstrap"])==[0.,0.]


def test_observer_reweighting_drops_other_side():
    torch = pytest.importorskip("torch")
    pytest.importorskip("orjson")
    from diagnostics.phase5_quality import observers
    from diagnostics.phase5_data import Batch
    batch = Batch(torch.ones((5,3)),torch.arange(5),torch.zeros(5),
                  [("a","a"),("b","a"),("a","a"),("b","b"),("c","a")])
    sub = observers({"k":batch},{"a","b"})["k"]
    assert sub.y.tolist()==[0,1,2] and sub.w.tolist()==[.25,.5,.25]
    with pytest.raises(ValueError,match="Empty"):
        observers({"k":batch},{"missing"})


def test_reconstruct_tree_change_and_reject_duplicate_branches():
    pytest.importorskip("torch")
    pytest.importorskip("orjson")
    from diagnostics.phase5_verify import check_trace
    from battlemind.planning.models import REPLIES
    ids = ["move:surf","move:blizzard"]
    a,b = ids
    t = dict(gate=None,tactical=a,first={a:.4,b:.4},backed={a:.4,b:.53},
             replies={k:.125 for k in REPLIES},sampled={a:3},
             expansion=[dict(index=1,root=b,wave=0,before=.4,after=1.)],
             visits={a:3,b:4},nodes=7,terminals=1)
    item = dict(legal_mapping={b:"cmd"},chosen_action=b,command="cmd",
        observation={"legal_actions":[{"id":k} for k in ids]},
        policy_evaluation=dict(route="plan-tree",planning=t,base={a:.6,b:.4},probabilities={a:.4,b:.6},
                               chosen_action=b,scores={a:.7,b:1.12}))
    scores,first = check_trace(item,"plan-tree")
    assert first==a and scores==pytest.approx({a:.7,b:.6})
    t["backed"][b] = .5
    with pytest.raises(ValueError,match="backup"):
        check_trace(item,"plan-tree")
    t["nodes"] = 8
    t["expansion"].append(t["expansion"][0])
    with pytest.raises(ValueError,match="expansion"):
        check_trace(item,"plan-tree")
