from copy import deepcopy
from dataclasses import replace
from math import nan

import pytest

torch = pytest.importorskip("torch")
pytest.importorskip("orjson")

from battlemind.adapter import snapshot_request
from battlemind.planning.adaptive import INVENTORY
from battlemind.planning.models import FEATURES,REPLIES
from battlemind.planning.sequence import (Correction,FOLDER,TOKENS,WIDTH,adjust,load,restore,
                                          schema,tokens)
from battlemind.schema import PublicEvent
from diagnostics.phase6_budget import read
from diagnostics.phase6_data import partition
from diagnostics.phase6_fit import calibrate


def test_group_assignment():
    for phase in ("development","anchors","selection"):
        slots = [partition(phase,"abc:"+str(i)) for i in range(24)]
        assert slots.count("validation")==slots.count("calibration")==4
        assert slots.count("fit")==16
        assert all(len(set(slots[i:i+4]))==1 for i in range(0,24,4))
    assert {partition("fit","abc:"+str(i)) for i in range(24)}=={"fit"}
    assert partition("final","abc:7")=="final"
    with pytest.raises(ValueError):
        partition("transfer","abc:7")


def test_public_cutoff_unknowns_replacement_and_lock(tracker,turn_request):
    obs,_ = snapshot_request(turn_request,1,tracker)
    def e(t,k,s,*v):
        return PublicEvent(t,k,"opponent:"+str(s),v)
    history = (e(0,"switch",1,"starmie","100/100"),e(1,"switch",2,"tauros","100/100"),
               e(2,"switch",1,"starmie","100/100"),e(3,"move",1,"recover"),
               e(4,"faint",1),e(4,"switch",2,"tauros","100/100"),e(5,"cant",2,"slp"),
               e(7,"move",2,"wrap"),e(8,"move",2,"bodyslam"),e(10,"move",2,"surf"))
    obs = replace(obs,turn=10,public_history=history)
    events = [TOKENS[i] for i in tokens(obs)]
    assert events==["pad"]*3+["new-switch","known-switch","heal","replacement","cannot-act",
                               "unannounced","ambiguous","ambiguous","ambiguous"]
    assert tokens(obs)==tokens(replace(obs,request_id=500,public_history=history[:-1]))
    assert tokens(replace(obs,turn=62))==(TOKENS.index("unannounced"),)*WIDTH
    with pytest.raises(ValueError,match="Reversed"):
        tokens(replace(obs,public_history=history[::-1]))
    with pytest.raises(ValueError,match="Future"):
        tokens(replace(obs,turn=9))
    hidden = replace(obs.opponent_revealed[0],hidden_moves=("surf",))
    with pytest.raises(ValueError,match="opponent"):
        tokens(replace(obs,opponent_revealed=(hidden,)))


def test_calibration_is_bounded_and_uses_both_switch_logits():
    z = torch.tensor([[1.,2.,3.,4.,5.,6.,7.,8.]])
    before = z.clone()
    assert adjust(z,[2.,-.5]).tolist()==[[0.,.5,1.5,2.,2.5,3.,3.5,4.]]
    assert torch.equal(z,before)
    assert calibrate(torch.zeros((8,8)),torch.arange(8),torch.full((8,),.125,dtype=torch.float64))[0]==[1.,0.]
    with pytest.raises(ValueError,match="Nonfinite"):
        calibrate(z*nan,torch.tensor([2]),torch.ones(1,dtype=torch.float64))


def synthetic():
    return dict(schema=schema(),freeze="test",seeds=[61,62,63],
        scales={k:[1.,0.] for k in ("base","state","gru")},frequency=[.125]*8,
        weights={k:[{p:v.tolist() for p,v in Correction(k=="gru").state_dict().items()} for _ in range(3)]
                 for k in ("state","gru")})


def test_strict_checkpoint_and_cold_start():
    d = synthetic()
    # Force a distinct but valid recurrent response even when the context is empty.
    for m in d["weights"]["gru"]:
        m["head.2.bias"][2] = 1.
    net = restore(d,"test")
    x = torch.zeros((2,len(FEATURES)))
    h = torch.zeros((2,WIDTH),dtype=torch.long)
    h[1,-2:] = 3
    z = torch.zeros((2,len(REPLIES)))
    p,t = net.predict(z,x,h,diagnostics=True)
    assert t["support"].tolist()==[0,2] and t["blend"].tolist()==pytest.approx([0.,.4])
    assert torch.equal(p["adaptive"][0],p["calibrated"][0])
    assert p["calibrated"][1,2]<p["adaptive"][1,2]<p["gru"][1,2]
    assert all(not w.requires_grad for model in net.gru for w in model.parameters())
    with pytest.raises(ValueError):
        net.predict(z*nan,x,h)
    with pytest.raises(ValueError):
        restore(d,"wrong")
    for bad in (True,nan,float("inf")):
        broken = deepcopy(d)
        broken["weights"]["gru"][0]["head.2.bias"][0] = bad
        with pytest.raises(ValueError):
            restore(broken,"test")
    d["scales"]["base"] = [0.,0.]
    with pytest.raises(ValueError):
        restore(d,"test")


def test_real_checkpoint_and_state_control():
    if not (FOLDER/"hashes.json").exists():
        pytest.skip("Retained response models required")
    model = load(INVENTORY)
    trained = read(FOLDER/"training.json")
    assert all(1<=t["selected"]<=12 and t["history"][-1]["peak_gradient"]>0
               for t in trained["gru"]["history"])
    assert sum(p.numel() for net in model.gru for p in net.parameters())==12744
    h = torch.tensor([[1]*12,[3]*12])
    p,_ = model.predict(torch.zeros(2,8),torch.zeros(2,61),h,diagnostics=True)
    assert torch.allclose(*p["state"]) and not torch.allclose(*p["gru"])
    with pytest.raises(ValueError):
        load("wrong")


def test_disagreement_can_remove_even_a_full_window_of_public_evidence():
    # Each member favors a different class. Leave state, calibration, and history fixed.
    d = synthetic()
    for i,state in enumerate(d["weights"]["gru"]):
        state["head.2.bias"] = [-8.]*8
        state["head.2.bias"][i] = 8.
    model = restore(d,"test")
    z = torch.zeros((1,len(REPLIES)))
    x = torch.zeros((1,len(FEATURES)))
    history = torch.full((1,WIDTH),TOKENS.index("attack"),dtype=torch.long)
    pred,signal = model.predict(z,x,history)
    assert signal["support"].item()==12 and signal["disagreement"].item()>.25
    assert signal["blend"].item()==0.
    assert not torch.equal(pred["calibrated"],pred["gru"])
    assert torch.equal(pred["adaptive"],pred["calibrated"])
    for state in d["weights"]["gru"]:
        state["head.2.bias"] = d["weights"]["gru"][0]["head.2.bias"].copy()
    aligned = restore(d,"test")
    pred,signal = aligned.predict(z,x,history)
    assert signal["blend"].item()==pytest.approx(.8)
    assert torch.allclose(pred["adaptive"],.8*pred["gru"]+.2*pred["calibrated"])
