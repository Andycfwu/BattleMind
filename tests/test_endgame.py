"""No live collection or historical fitting."""
from dataclasses import replace, FrozenInstanceError
from itertools import product
import json

import numpy as np
import pytest

from diagnostics.endgame_results import advance, average, portable, PACKS, FOES, BASE, NEW


def test_game_weighting_does_not_reward_long_stalls():
    y = np.array([1.,1.,1.,0.])
    p = np.array([.75,.75,.75,.25])
    s = average(dict(game=np.array(["x"]*3+["y"]), score=y, original=p, scalar=p, capacity=p))
    assert s["games"]==2 and s["positions"]==4 and s["score"]==.5
    assert s["original"]["bias"]==0 and s["capacity"]["brier"]==.0625
    assert s["original"]["log_loss"] == pytest.approx(-np.log(.75))
    assert s["capacity"]["bins"][1]["games"]==1
    assert average({"game":np.array([])})["games"]==0


def test_gate_demands_gain_over_scalar_and_base_and_coverage():
    data = dict(original=dict(log_loss=.46,brier=.17),scalar=dict(log_loss=.459),
                capacity=dict(log_loss=.458,brier=.165),games=100)
    assert advance(dict(late=data,all=data))
    for d in (dict(games=99),dict(scalar=dict(log_loss=.457)),
              dict(capacity=dict(log_loss=.458,brier=.18)),dict(capacity=dict(log_loss=.46,brier=.17))):
        assert not advance(dict(late={**data,**d},all=data))


def test_missing_arm_and_unscored_games():
    rows = [dict(arm=a, pack=p,foe=f,i=i,result="draw") for a,p,f,i in product((BASE,NEW),PACKS,FOES,range(24))]
    data = dict(schedule=rows[:192], advanced=False,blocks={})
    assert "battle" not in portable(data)
    with pytest.raises(ValueError):
        portable(dict(data,advanced=True))
    rows[-1]["result"]="truncated"
    out = portable(dict(data,advanced=True,schedule=rows))
    assert out["battle"]["n"]==191 and out["battle"]["interval"]==[0.,0.]
    assert out["battle"]["bounds"][0]<0 and out["battle"]["bounds"][1]>0


def test_position_boundary_and_usable_hp(tracker,turn_request):
    pytest.importorskip("torch")
    from battlemind.adapter import snapshot_request
    from battlemind.planning.models import features
    from diagnostics.endgame_model import design, context, TERMS
    obs,_ = snapshot_request(turn_request,1,tracker)
    def vector(o):
        return design(np.array([features(o)]),np.array([.6]))[0]
    assert np.array_equal(vector(obs),vector(replace(obs,request_id=23)))
    disabled = replace(obs, own_team=(obs.own_team[0],replace(obs.own_team[1],status="frz")))
    d = dict(zip(TERMS, vector(disabled)-vector(obs)))
    assert d["hp"]==0 and d["awake_hp"]==-1 and d["lead"]==0
    assert context(np.array([features(disabled)]))["impaired"][0]
    foe = obs.opponent_revealed[0]
    for f in (replace(foe,hidden_moves=("surf",)),replace(foe,health=replace(foe.health,precision="exact"))):
        with pytest.raises(ValueError):
            vector(replace(obs,opponent_revealed=(f,)))
    with pytest.raises(ValueError):
        vector(replace(obs,opponent_unseen=None))


def test_frozen_json_and_nonfinite_rejection(tmp_path):
    pytest.importorskip("torch")
    from diagnostics.endgame_model import load, header, sha256, Correction, TERMS
    path = tmp_path/"model.json"
    record = dict(**header("inputs"),parameters={"scalar":[0.,0.],"capacity":[0.]*len(TERMS)})
    def restore(obj):
        path.write_text(json.dumps(obj))
        return load(path,sha256(path),"inputs")
    model = restore(record)["capacity"]
    x = np.zeros((1,len(TERMS)))
    x[0,1]=np.log(3)
    assert model.predict(x)[0]==pytest.approx(.75)
    with pytest.raises(FrozenInstanceError):
        model.kind="scalar"
    for change in (dict(version="wrong"),dict(training="bad"),dict(features=[]),
                   dict(parameters={"scalar":[0.,0.],"capacity":[0.]})):
        with pytest.raises(ValueError):
            restore(dict(record,**change))
    with pytest.raises(ValueError):
        load(path,"wrong","inputs")
    for v in (np.nan,np.inf,21.,True):
        with pytest.raises(ValueError):
            Correction("scalar",(0.,v))


def test_fit_respects_score_direction_and_per_game_mass():
    pytest.importorskip("torch")
    from diagnostics.endgame_model import fit, TERMS
    x = np.zeros((4,len(TERMS)))
    x[:,0] = 1
    x[:,1] = [-.2,-.2,.2,.2]
    y = np.array([0.,0.,1.,1.])
    names = np.arange(4)
    m = fit(x,y,names,"scalar")
    assert m.predict(x)[0] < .45 and m.predict(x)[2]>.55
    ix = [0,0,0,1,2,3]
    assert fit(x[ix],y[ix],names[ix],"scalar").beta == pytest.approx(m.beta,abs=1e-6)
    with pytest.raises(ValueError):
        fit(x,np.array([1.,0.,np.nan,.5]),names,"scalar")


def test_eligibility_switch_damage_and_guard(tracker,turn_request,monkeypatch):
    pytest.importorskip("torch")
    pytest.importorskip("orjson")
    from battlemind.adapter import snapshot_request
    from diagnostics.endgame_data import switching
    from diagnostics import endgame_budget as job
    obs,_ = snapshot_request(turn_request,1,tracker)
    m = obs.own_team[1]
    after = replace(obs,turn=2,own_team=(obs.own_team[0],replace(m,health=replace(m.health,current=200))))
    lab = dict(commit_status="verified",intended_kind="voluntary_switch",execution=dict(status="switch_observed"))
    assert switching(obs,"switch:2",lab,after)==("switch",None,pytest.approx(153/353))
    assert switching(obs,"switch:2",dict(lab,commit_status="unknown"),after)==("uncertain",None,None)
    assert switching(obs,"switch:2",lab,None)[2] is None
    monkeypatch.setattr(job,"monotonic",lambda:100)
    job.guard(191,192,176,75)
    for count,slots,end in ((192,192,176),(1,192,175),(384,384,176),(0,193,176)):
        with pytest.raises(RuntimeError):
            job.guard(count,slots,end,75)


def test_schedule_registry_restoration():
    pytest.importorskip("torch")
    pytest.importorskip("orjson")
    from battlemind import competitive, runner
    from diagnostics.endgame_policy import registered, schedule
    before = runner.NEURAL_NAMES,competitive.EXTENDED,competitive.load_models,competitive.Agent
    for flag in (False,True):
        with registered(None,None,None,flag):
            slots = list(schedule(flag))
            assert len(slots)==8*(1+flag)
            assert {r[2].agent_a for r in slots}==({BASE,NEW} if flag else {BASE})
            assert all(c.port==8000 and c.seed==8500 and c.concurrency==1 for _,_,c in slots)
        assert before==(runner.NEURAL_NAMES,competitive.EXTENDED,competitive.load_models,competitive.Agent)


def test_whole_pack_holdout_and_leakage_guard(monkeypatch):
    pytest.importorskip("torch")
    pytest.importorskip("orjson")
    from diagnostics.endgame_data import Batch

    packs = np.repeat(["dev1","dev2","dev3","transfer"],4)
    ids = np.repeat(np.arange(8),2)
    values = np.column_stack((ids,packs))
    data = Batch(ids,packs,None,ids,None,None,None,None,None,None,values)
    folds = []

    def checked_fit(self, mask):
        assert not set(packs[mask]) & set(packs[~mask])
        folds.append(set(ids[mask]))

        class Model:
            def predict(self,x):
                assert not set(x[:,0].astype(int)) & folds[-1]
                return np.full(len(x),.65)

        return {"capacity":Model(), "scalar":Model()}

    monkeypatch.setattr(Batch,"fit",checked_fit)
    pred, split = data.crossfit()
    assert len(folds)==4 and all(np.all(x==.65) for x in pred.values())
    assert all(f==dict(fit_games=6,test_games=2,repeated=0) for f in split.values())
    ids[0]=ids[4]
    with pytest.raises(ValueError,match="Overlapping"):
        data.crossfit()


def test_leaf_only_correction_preserves_original_and_terminal_values():
    torch = pytest.importorskip("torch")
    pytest.importorskip("orjson")
    from diagnostics.endgame_model import TERMS, Correction, Leaves, INDEX
    from battlemind.planning.search import evaluate
    class Original:
        def predict(self, x):
            return np.full(len(x),.5)

    x = torch.zeros((2,len(INDEX)))
    for k in ("own_alive","foe_alive"):
        x[:,INDEX[k]] = 1.
    x[1,INDEX["own_frozen"]] = 1/6
    beta = tuple(-1. if t=="frozen" else 0. for t in TERMS)
    base = Original()
    corrected = Leaves(base, Correction("capacity",beta))
    assert np.all(base.predict(x)==.5) and corrected.predict(x)[0]==.5
    assert corrected.predict(x)[1] == pytest.approx(1/(1+np.e))
    assert np.array_equal(corrected.predict(x),corrected.predict(x))
    terminal = [dict(score=v) for v in (1.,.5,0.)]
    assert evaluate(None,terminal,None) == ({},[1.,.5,0.])


def test_interval_pairs_whole_schedule_and_zero_support():
    from diagnostics.endgame_results import interval, resample
    cells = np.ones((2,6,2))
    cells[:,:,0] = .05
    w = resample()
    assert w.shape==(10000,2,6) and (w.sum(axis=2)==6).all()
    assert interval(cells,w)["interval"]==pytest.approx([.05,.05])
    cells[0,3,:]=0
    assert interval(cells,w)["interval"] is None
