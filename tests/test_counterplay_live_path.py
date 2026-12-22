"""Offline research-driver checks, no network, learning on real data or game collection."""
from dataclasses import asdict
from io import StringIO
import json

import pytest

pytest.importorskip("torch")

from battlemind import competitive,runner
from battlemind.adapter import resolve_action
from battlemind.labels import read_jsonl
from battlemind.planning.bridge import local_worker
from battlemind.schema import snapshot_from_dict
from diagnostics.counterplay import analysis as stats
from diagnostics.counterplay.budget import ROOT, LIMITS
from diagnostics.counterplay.collect import allow, checked_rule, snapshot_model
from diagnostics.counterplay.contracts import NAMES
from diagnostics.counterplay.evidence import check_assignment, eligibility
from diagnostics.counterplay.model import Rule
from diagnostics.counterplay.panel import ARMS, NOVEL, schedule
from diagnostics.counterplay.player import registered


def test_schedule_guards_and_no_contamination():
    config = schedule("9a")[0].config
    stream=StringIO()
    with pytest.raises(TimeoutError):
        allow(config,0,192,0,stream,"c",0,0)(0)
    assert not stream.getvalue()
    send = allow(config,0,192,float("inf"),stream,"c",0,0)
    send(0)
    with pytest.raises(ValueError):
        send(0)
    assert len(stream.getvalue().splitlines())==1
    names = runner.NEURAL_NAMES
    seeds=set()
    for phase in ("9a","9b","9c"):
        cells=schedule(phase)
        assert len(cells)*24==LIMITS[phase][0]
        for cell in cells:
            cfg=cell.config
            assert cfg.seed not in seeds
            seeds.add(cfg.seed)
            with registered(cfg, (None,"testing") if cfg.agent_a==ARMS[0] else None):
                cfg.validate()
            assert runner.NEURAL_NAMES==names
            assert cell.pack.startswith("new")== (phase=="9c")
            if cfg.agent_b in NOVEL:
                assert phase=="9c"
    assert len(seeds)==408


def test_no_credit_for_cleanup_unknowns_or_caps():
    battle=dict(status="completed",winner="a",invalid_actions=0,labels={"unknown_intended_choices":0})
    assert eligibility({"result":"a"},battle)==(1.,None)
    assert eligibility({"result":"truncated"},{"status":"truncated"})==(None,"truncated")
    with pytest.raises(ValueError):
        eligibility({"result":"a"},dict(battle,cleanup_failed=True))
    battle["labels"]["unknown_intended_choices"]=1
    assert eligibility({"result":"a"},battle)==(None,"uncertain_commitment")


def test_zero_impact_no_hit_and_missing_bounds():
    records=[dict(pack="dev",pair=i,trial=None,score=1.) for i in range(6)]
    records += [dict(pack="dev",pair=1,trial={"z":1,"baseline":.5},score=None)]
    d=stats.effect(records,[1]*7,42)
    assert d["estimate"]["delta"]==0
    assert d["bounds"]==[-1/7,1/7]
    d=stats.effect(records,[0]*7,42)
    assert d["bounds"]==[0.,0.]


def test_terminal_result_is_separate_from_learning_support():
    info=stats.results([dict(result="a",score=None),dict(result="b",score=0.),
                        dict(result="truncated",score=None),dict(result="clause_mismatch",score=None)])
    assert (info["requested"],info["completed"],info["usable"])==(4,2,1)
    assert info["outcomes"]["a"]==1 and info["usable_outcomes"]=={"b":1}
    assert info["bounds"]==[0.,.75]


def test_model_selection_and_freeze_before_test(tmp_path):
    source=tmp_path/"panel"
    source.mkdir()
    (source/"freeze.json").write_text("{}")
    (tmp_path/"entry.json").write_text("{}")
    rows=[]
    for i in range(3840):
        x=[1. if i%2 else -1., *[0.]*(len(NAMES)-1)]
        z=(i//2)%2
        fit=i<3072
        rows.append(dict(split="fit" if fit else "select",key=str(i),pack="fit" if fit else "select",
                         trial=dict(x=x,z=z,baseline=.5,alternative="move:a"),score=float(z==i%2),
                         result="a" if z==i%2 else "b",content=str(i)))
    meta=snapshot_model(source,rows)
    frozen=checked_rule(source,meta)
    assert frozen.beta[0]>.8 and frozen.threshold==.08
    with pytest.raises(ValueError):
        stats.train(rows+[dict(split="test")],source/"bad.json",{})
    (source/"development.json").write_text("{}")
    with pytest.raises(ValueError):
        checked_rule(source,meta)


def test_full_final_gate_and_arm_pairing():
    rows=[dict(pack=c.pack,match=i,arm=c.config.agent_a,foe=c.config.agent_b,cycle=c.cycle,
               score=float(c.config.agent_a==ARMS[0]),result="a" if c.config.agent_a==ARMS[0] else "b",
               ns=[10000],trial=None) for c in schedule("9c") for i in range(24)]
    assert stats.final(rows)["passed"]
    with pytest.raises(ValueError):
        stats.final(rows[:-1])
    for r in rows:
        r.update(score=0.,result="b")
    assert not stats.final(rows)["passed"]


def test_gate_rejects_constant_and_underpowered_rules():
    support={k:dict(eligible=True,follow_up=True) for k in ("fit","select","test")}
    good=dict(estimate=dict(interval=[.01,.2],delta=.11),bounds=[.11,.11])
    case=dict(over_keep=good,over_take=good,over_simple=good,support=dict(override=200,keep=500))
    assert all(stats.gate(case,support).values())
    for k in ("over_keep","over_take"):
        assert not stats.gate({**case,k:dict(good,bounds=[-.01,.12])},support)[k]
    assert not stats.gate(dict(case,support=dict(override=0,keep=700)),support)["decisions"]


def test_full_learning_gate_with_synthetic_sign_change_and_separate_outside():
    # Enumeration, not a fit. Two of four menus favour the challenger. Each
    # sign gets both assignments. The simple rule always keeps in this fixture.
    rows=[]
    for cell in schedule("9b"):
        for i in range(24):
            sign=i%2
            outside=cell.split=="outside"
            z=(i//2)%2
            t=dict(z=z,alternative="move:x",baseline=.5,correction=None if outside else .03,
                   x=[] if outside else [2.*sign-1,*[0.]*(len(NAMES)-1)])
            rows.append(dict(split=cell.split,pack=cell.pack,pair=i//4,trial=t,content=f"{cell.pack}-{i}",
                             score=float(z==sign),result="a" if z==sign else "b"))
    rule=Rule((0.,)*len(NAMES),(1.,)*len(NAMES),(1.,*[0.]*(len(NAMES)-1)),0.,0.)
    result=stats.learning(rows,rule)
    assert result["passed"] and result["test"]["support"]==dict(override=768,keep=768,matches=768)
    assert result["position_repeats"]==dict(fit=0,select=0,test=0,outside=768)
    assert result["pooled"]["estimate"]["games"]==5376
    assert result["outside"]["estimate"]["games"]==768
    for k in ("over_keep","over_take","over_simple"):
        assert result["test"][k]["estimate"]["delta"]==.5
    # Outside-stratum rewards cannot affect promotion or the primary estimate.
    for r in rows:
        if r["split"]=="outside":
            r.update(score=float(r["trial"]["z"]),result="a" if r["trial"]["z"] else "b")
    changed=stats.learning(rows,rule)
    assert changed["test"]==result["test"] and changed["pooled"]==result["pooled"]
    assert changed["outside"]["estimate"]["delta"]==1
    for r in rows:
        if r["split"]=="test" and r["trial"]["z"]:
            r.update(score=None,result="truncated",exclusion="truncated")
    held=stats.learning(rows,rule)
    assert not held["passed"] and not held["gates"]["coverage"]
    assert held["support"]["test"]["by_arm"]["take"]["excluded"]=={"truncated":768}


def test_reserved_opponents_use_only_legal_menu_and_reject_hidden_state(turn_request,tracker):
    from dataclasses import replace
    from battlemind.adapter import snapshot_request
    from diagnostics.counterplay.panel import Reserved
    obs,_=snapshot_request(turn_request,1,tracker)
    single=replace(obs,request_kind="forced_switch",legal_actions=(obs.legal_actions[-1],))
    private=replace(obs.opponent_revealed[0],hidden_moves=("surf",))
    assert single.legal_actions[0].kind=="switch"
    for name in NOVEL:
        rival=Reserved(name)
        assert rival.choose(obs) in {a.id for a in obs.legal_actions}
        assert rival.choose(single)==single.legal_actions[0].id
        with pytest.raises(ValueError):
            rival.choose(replace(obs,opponent_revealed=(private,)))


def test_spending_guard_matches_public_threshold_and_does_not_use_pilot_wins():
    # Just below the cost boundary, fail the separate follow-up check on one arm.
    rows=[dict(trial=dict(z=i%2,baseline=.5,alternative="switch:2" if i%4==0 else "move:x"),
               result="b",score=0.,content=str(i)) for i in range(192)]
    limit=(12600-330)/32/1.2
    assert stats.pilot(rows,limit-.01,49)["passed"]
    held=stats.pilot(rows,limit+.01,49)
    assert not held["passed"] and not held["gates"]["time"]
    for r in rows:
        r.update(result="a",score=1.)
    assert held["gates"]==stats.pilot(rows,limit+.01,49)["gates"]
    for i in range(0,12,2):
        rows[i].update(score=None,exclusion="uncertain_commitment")
    assert not stats.pilot(rows,limit-.01,49)["gates"]["follow_up"]


def test_assignment_guard_recomputes_legal_request_and_exact_draw():
    from diagnostics.counterplay.budget import OUT
    from copy import deepcopy
    path=OUT/"9a/panel/cell000/decisions.jsonl"
    if not path.exists():
        pytest.skip("Requires the privately retained pilot")
    original=next(r for r in read_jsonl(path) if r["player"]=="a" and r["policy_evaluation"]["trial"])
    seed=runner.policy_seed(910000,original["match"],"a")
    def verify(row):
        check_assignment(row["policy_evaluation"]["trial"],row,seed,True)
    verify(original)
    for k,v in (("z",1),("coin",.99),("p_alternative",.51),("count",2),("prediction",1.)):
        row=deepcopy(original)
        row["policy_evaluation"]["trial"][k]=v
        with pytest.raises(ValueError):
            verify(row)
    row=deepcopy(original)
    other=row["policy_evaluation"]["trial"]["alternative"]
    row["legal_mapping"][other]="/choose move 2|10000"
    with pytest.raises(ValueError,match="Stale request"):
        verify(row)
    row=deepcopy(original)
    row["policy_evaluation"]["probabilities"][other]=0
    with pytest.raises(ValueError,match="probabilities"):
        verify(row)


@pytest.mark.parametrize("phase,index",[("9a",0),("9b",-1),("9c",0)])
def test_retained_requests_through_registration_replay_and_tamper(phase,index):
    # Detached local simulations from retained observations only. Never starts a server.
    folder=ROOT/"runs/endgame-8e-1/panel/dev2-tempo-search-7d"
    if not folder.exists():
        pytest.skip("Needs retained Phase 8E journals")
    archived=[r for r in read_jsonl(folder/"decisions.jsonl") if r["player"]=="a" and r["match"]<3]
    cfg=schedule(phase)[index].config
    rule=Rule((0.,)*len(NAMES),(1.,)*len(NAMES),(0.,)*len(NAMES),.2,.04)
    frozen=(rule,"synthetic") if phase=="9c" else None
    rows=[]
    with registered(cfg,frozen):
        names=dict(a=cfg.agent_a,b=cfg.agent_b)
        m,meta=competitive.load_models(names.values())
        assert not meta["updates"]
        players={}
        with local_worker():
            for row in archived:
                i=row["match"]
                obs=snapshot_from_dict(row["observation"])
                seed=runner.policy_seed(cfg.seed,i,"a")
                if i not in players:
                    players[i]=runner.make_policy(cfg.agent_a,seed,checkpoint=m)
                d=players[i].act(obs)
                assert d.reference_action==row["chosen_action"]
                cmd=resolve_action(d.chosen_action,obs,row["legal_mapping"])
                x=json.loads(json.dumps(dict(row,chosen_action=d.chosen_action,command=cmd,
                                              policy_evaluation=asdict(d))))
                if d.trial:
                    check_assignment(d.trial,x,seed,phase!="9c")
                rows.append(x)
        triggered=[r for r in rows if r["policy_evaluation"]["trial"]]
        assert triggered and len(triggered)==len({r["match"] for r in triggered})
        reloaded,proof=competitive.load_models(names.values())
        assert meta==proof and competitive.replay(rows,names,reloaded)==len(rows)
        trigger=triggered[0]
        trigger["policy_evaluation"]["trial"]["proposal_draw"]=1.
        with pytest.raises(ValueError,match="replay mismatch"):
            competitive.replay(rows,names,reloaded)
