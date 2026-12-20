"""Phase 6 has a public, weight-free scoreboard and a stricter local trace audit."""
from collections import Counter
from copy import deepcopy
from hashlib import sha256
from io import StringIO
import json
import xml.etree.ElementTree as ET

import numpy as np
import pytest

from diagnostics.phase6_chart import chart
from diagnostics.phase6_results import ADAPT,MIX,PLAN,ROOT,TREE,decode,export,forecast_report,report


def test_published_panel_and_forecast_intervals_without_game_artifacts():
    folder = ROOT/"docs/phase6"
    blocks = (folder/"blocks.csv").read_bytes()
    assert sha256(blocks).hexdigest()=="96142bc63a722111e25968cfee2e1ab103d597b217da3042411c60539c35f719"
    groups = decode(StringIO(blocks.decode("ascii")))
    assert (len(groups["development"]),len(groups["final"]))==(288,3456)
    scores = report(groups)
    active = scores["final"][ADAPT]
    assert (active["wins"],active["losses"],active["draws"],active["caps"])==(323,243,9,1)
    primary = scores["differences"][scores["primary"]]["overall"]
    assert primary["delta"]==pytest.approx(.014313682033096922)
    assert primary["interval_95"]==pytest.approx([-.032524379432624116,.0612271148989899])
    assert not primary["positive_gate"]
    quality = json.loads((folder/"quality.json").read_bytes())["reply"]["reserved"]
    raw = (folder/"forecasts.csv").read_bytes()
    assert sha256(raw).hexdigest()=="467d04e8745acc1210d89ae2c4ee000cdcc6116b37891cd1b663465b4c10c6f6"
    forecasts = forecast_report(StringIO(raw.decode("ascii")),groups["final"])
    assert (forecasts["blocks"],forecasts["games"],forecasts["rows"],forecasts["switches"])==(432,1728,45834,1398)
    loss = forecasts["differences"]["adaptive-original"]["log_loss"]
    assert loss["estimate"]==pytest.approx(-.14243594344091415)
    assert loss["interval_95"]==pytest.approx([-.15018623922841826,-.1342536669240961])
    assert forecasts["differences"]["adaptive-frequency"]["switch_brier"]["estimate"]>0
    assert forecasts["rows"]==quality["rows"] and forecasts["games"]==quality["games"]
    for key,item in forecasts["models"].items():
        for measure,value in item.items():
            assert value == pytest.approx(quality["models"][key][measure],abs=1e-11)
    for key,differences in forecasts["differences"].items():
        for metric,pair in differences.items():
            original = quality["differences"][key][metric]
            assert pair["estimate"] == pytest.approx(original["estimate"],abs=1e-11)
            assert pair["interval_95"] == pytest.approx(original["interval_95"],abs=1e-11)
    graphic = chart(scores,forecasts)
    assert ET.fromstring(graphic).tag.endswith("svg")
    assert graphic.encode("utf8")==(folder/"comparisons.svg").read_bytes()


def test_published_measurements_reconcile_across_both_sides():
    folder = ROOT/"docs/phase6"
    engineering = (folder/"engineering.json").read_bytes()
    quality = (folder/"quality.json").read_bytes()
    assert sha256(engineering).hexdigest()=="c81574888e924dfbf79759ab76d97a68644164bdee8d8fd58914180479f6a885"
    assert sha256(quality).hexdigest()=="fdcabd49e6010c66a098ddb2c0683e94f393e357671019289691335cb8d4c2d9"
    costs,records = json.loads(engineering),json.loads(quality)
    counts = costs["coverage"]["final"]["counts"]
    assert counts["verified"]+counts["unknown_labels"]==sum(records["counts"].values())==281926
    assert counts["neural"]==sum(m["decisions"] for m in costs["agents"].values())==140798
    assert counts["neural"]+counts["references"]==counts["decisions"]
    assert counts["invalid"]==0
    for key,group in records["search"].items():
        trace = costs["agents"][key]["search"]
        assert trace["counts"]["searched"]==group["requests"]==sum(trace["budgets"].values())
        assert sum(trace["gates"].values())+group["requests"]==trace["counts"]["decisions"]
        assert trace["counts"]["changes"]==sum(trace["changes"].values())
        assert group["max_abs_error"]<1e-5
    assert all("first_change" not in m.get("search",{}) for m in costs["agents"].values())
    assert (costs["agents"][ADAPT]["policy_ms"]["p95"]<20<
            costs["agents"][ADAPT]["search"]["ms"]["searched"][1])


def fixture():
    # Deliberately artificial outcomes. Only used to test schedule and exclusion arithmetic.
    return {phase:[dict(agent=a,opponent=b,pack=p,cycle=c,match=i,
        result="truncated" if i==0 and a==ADAPT else "clause_mismatch" if i==1 and a==ADAPT
               else "a" if a==ADAPT else "draw")
        for a in spec["agents"] for b in spec["opponents"] for p in spec["packs"]
        for c in range(spec["cycles"]) for i in range(24)]
        for phase,spec in PLAN["phases"].items() if spec["games"]}


def test_matched_scoreboard_caps_and_invalid_blocks(tmp_path):
    groups = fixture()
    file = tmp_path/"blocks.csv"
    export(groups,file)
    with pytest.raises(FileExistsError):
        export(groups,file)
    raw = file.read_text()
    plan = deepcopy(PLAN)
    plan["bootstrap"]["draws"] = 100
    stats = report(decode(StringIO(raw)),plan)
    active = stats["final"][ADAPT]
    assert active["score"]==1 and active["caps"]==active["quarantined"]==24
    assert active["wins"]==active["scored"]==528 and active["losses"]==active["draws"]==0
    assert stats["primary"]==ADAPT+" minus "+TREE
    primary = stats["differences"][stats["primary"]]["overall"]
    assert primary["delta"]==.5 and primary["matched_blocks"]==144
    assert primary["missing_bounds"]==pytest.approx([.5-2/24,.5])
    assert not primary["positive_gate"]
    lines = raw.splitlines()
    assert len(lines)==937
    for bad in (lines[:-1],lines+[lines[-1]],lines[:-1]+[lines[1]],lines[:-1]+[lines[-1][:-1]+"X"]):
        with pytest.raises(ValueError):
            decode(StringIO("\n".join(bad)))


def test_calibration_and_game_weighted_proper_scores():
    pytest.importorskip("torch")
    pytest.importorskip("orjson")
    from diagnostics.phase6_quality import evaluate,bins,grouped_delta,root_error

    # Two observations in the first game. The second game has equal weight to both combined.
    keys = [("x:0","a"),("x:0","a"),("x:4","a")]
    w = np.array([.25,.25,.5])
    true = np.array([0,0,3])
    p = np.eye(8)[[0,0,0]]
    result = evaluate(keys,true,{"p":p})
    model = result["models"]["p"]
    assert model["brier"]==1 and model["top1"]==.5
    # The inherited binary scorer clips inputs to [1e-7, 1 - 1e-7] for both scores.
    assert model["switch_brier"]==pytest.approx(((1-1e-7)**2+1e-14)/2,abs=1e-14)
    assert model["log_loss"]==pytest.approx(-np.log(1e-7)/2)
    reliability = bins(np.array([0.,.1,1.]),true==0,w)
    assert [r["bin"] for r in reliability["bins"]]==[0,1,9]
    assert reliability["ece"]==pytest.approx(.975)
    samples = grouped_delta(keys,w,np.array([1.,-1.,.5]))
    assert samples["blocks"]==2 and samples["estimate"]==.25
    assert samples["interval_95"]==[0.,.5]
    assert root_error(p,p)==0
    for wrong in [p[:-1],p+.0001,p*np.nan]:
        with pytest.raises(ValueError):
            root_error(p,wrong)
    for y in [np.array([-1,0,3]),np.array([0,8,3])]:
        with pytest.raises(ValueError):
            evaluate(keys,y,{"p":p})


def test_no_model_or_identifier_required_to_recover_forecast_comparison(tmp_path):
    pytest.importorskip("torch")
    pytest.importorskip("orjson")
    from diagnostics.phase6_quality import evaluate,verify_export
    games = [dict(key=f"private:{i}",match=i,cycle=0,agent=ADAPT,opponent="pressure",
                  pack="reserve1",result="truncated" if i==1 else "a") for i in range(12)]
    keys = [(f"private:{i}","a") for i in (0,0,0,4,6,7)]
    y = np.array([0,0,0,2,2,3])
    pred = {k:np.full((6,8),.125) for k in MIX}
    pred["adaptive"] = np.eye(8)[[0,0,0,2,4,3]]
    file = tmp_path/"public.csv"
    observed = evaluate(keys,y,pred,details=True,release=(file,games))
    assert observed["models"]["adaptive"]["brier"]==.5
    raw = file.read_text()
    assert "private" not in raw
    result = forecast_report(StringIO(raw),games)
    assert (result["blocks"],result["rows"],result["games"],result["switches"])==(2,6,4,3)
    assert result["models"]["adaptive"]["brier"]==.5
    assert result["differences"]["adaptive-original"]["brier"]["estimate"]==-.375
    assert observed["switch_prevalence"]==.25
    with pytest.raises(FileExistsError):
        evaluate(keys,y,pred,details=True,release=(file,games))
    for text in (raw+raw.splitlines(True)[-1],raw.replace("pressure","other"),
                 raw.replace(",1,3,3,",",4,3,3,"),raw.replace("0.5625","nan")):
        assert text!=raw
        with pytest.raises(ValueError):
            forecast_report(StringIO(text),games)
    observed["models"]["adaptive"]["brier"] = .6
    with pytest.raises(ValueError):
        verify_export(file,games,observed)


def trace():
    # Two candidates, two sampled worlds. The alternative is worth .05 more
    # on average, but has a downside of .10 relative to the direct choice.
    a,b = "move:surf","move:blizzard"
    scores = {a:.5,b:.1}
    base = {a:.6,b:.4}
    reply = dict.fromkeys(("known-switch","new-switch","attack","trade","heal","status","setup","other"),0.)
    reply.update(attack=.9,**{"new-switch":.1})
    plan = dict(tactical=a,gate=None,first={a:.5,b:.55},backed={a:.5,b:.55},visits={a:2,b:2},
                nodes=4,expansion=[],sampled={"attack":2},replies=reply,terminals=0,replacements=0)
    signal = dict(original_switch=.2,calibrated_switch=.1,gru_switch=.2,entropy=.4,
                  blend=0.,support=0,disagreement=0.)
    updated = {a:.5,b:.1+4*((.55-.5)-(.10+.25*.4)*.1)}
    d = dict(route=ADAPT,base=base,probabilities=base,scores=updated,tactical_scores=scores,
             planning=plan,budget="light",chosen_action=a,downside={a:0,b:.1},signal=signal,unpenalized=a)
    return dict(observation=dict(legal_actions=[dict(id=a),dict(id=b)],turn=2),command="/choose move 1",
                legal_mapping={a:"/choose move 1",b:"/choose move 2"},chosen_action=a,
                player="a",policy_ns=5000000,policy_evaluation=d)


def test_review_detects_changed_budget_backup_and_ranking():
    pytest.importorskip("torch")
    pytest.importorskip("orjson")
    from diagnostics.phase6_review import check_extended
    row = trace()
    original = deepcopy(row)
    check_extended(row)
    assert row==original
    for name,val in (("unpenalized","move:blizzard"),("budget","deep"),("scores",{}),
                     ("downside",{"move:surf":0,"move:blizzard":.25})):
        row = trace()
        row["policy_evaluation"][name] = val
        with pytest.raises(ValueError):
            check_extended(row)
    for name,val in (("backed",{"move:surf":.5,"move:blizzard":.7}),
                     ("visits",{"move:surf":3,"move:blizzard":1}),("nodes",5)):
        row = trace()
        row["policy_evaluation"]["planning"][name] = val
        with pytest.raises(ValueError):
            check_extended(row)


def test_report_release_requirements():
    pytest.importorskip("torch")
    pytest.importorskip("orjson")
    from diagnostics.phase6_report import gates
    stats = {"differences":{ADAPT+" minus "+name:{"overall":{
        "positive_gate":True,"estimate_at_least_five_points":True}} for name in ("neural-tactical",TREE)}}
    metrics = {"agents":{ADAPT:{"policy_ms":{"p95":19.9}}}}
    checks = {"counts":Counter()}
    assert gates(stats,metrics,checks)["promote"]
    checks["counts"]["invalid"] = 1
    assert not gates(stats,metrics,checks)["promote"]
    checks["counts"].clear()
    stats["differences"][ADAPT+" minus "+TREE]["overall"]["positive_gate"] = False
    assert not gates(stats,metrics,checks)["promote"]
    metrics["agents"][ADAPT]["policy_ms"]["p95"] = 20
    assert not gates(stats,metrics,checks)["conditions"]["latency"]


def test_reconcile_rejects_missing_decisions_and_search_labels():
    pytest.importorskip("torch")
    pytest.importorskip("orjson")
    from diagnostics.phase6_report import reconcile_counts

    evidence = dict(counts=dict(decisions=6,scored=1),
                    search={ADAPT:dict(counts={"searched":3})})
    observations = dict(counts={"paired":2,"forced_or_missing_active":1,
                               "excluded_terminal":2,"unverified_or_unpaired":1},
                        value={"games":1,"rows":3},reply={"both":{"rows":2}},
                        search={ADAPT:dict(requests=3,coverage={"paired":2,"excluded_terminal":1},
                                          all={"rows":2})})
    reconcile_counts(evidence,observations)
    for container,key in [
        (observations["value"],"rows"),(observations["reply"]["both"],"rows"),
        (observations["counts"],"excluded_terminal"),
        (observations["search"][ADAPT]["coverage"],"excluded_terminal"),
        (observations["search"][ADAPT]["all"],"rows"),
        (observations["search"][ADAPT],"requests"),
    ]:
        container[key] -= 1
        with pytest.raises(ValueError):
            reconcile_counts(evidence,observations)
        container[key] += 1


def test_no_support_and_nonfinite_reliability():
    pytest.importorskip("torch")
    pytest.importorskip("orjson")
    from diagnostics.phase6_quality import bins,grouped_delta
    keys = [("a:0","a"),("a:1","b")]
    w = np.array([.5,.5])
    forecasts = np.array([0.,1.])
    assert bins(forecasts,forecasts,w)["ece"] == 0.
    for bad in (np.array([0.,np.nan]),np.array([0.,np.inf]),np.array([.1,1.1])):
        with pytest.raises(ValueError):
            bins(bad,forecasts,w)
        with pytest.raises(ValueError):
            bins(forecasts,bad,w)
    for bad in (np.zeros(2),np.array([0.,1.]),np.array([.4,.4])):
        with pytest.raises(ValueError):
            grouped_delta(keys,bad,forecasts)
    with pytest.raises(ValueError):
        grouped_delta(keys,w,forecasts,draws=0)
    # The two games are in one block, so no draw can split the pair.
    assert grouped_delta(keys,w,forecasts)["interval_95"] == [.5,.5]
