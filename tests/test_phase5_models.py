import copy
from dataclasses import FrozenInstanceError, asdict, replace

import pytest

torch = pytest.importorskip("torch")
pytest.importorskip("orjson")
import numpy as np
from battlemind.adapter import snapshot_request
from battlemind.planning.models import FEATURES, REPLIES, build, features, restore, schema
from diagnostics.phase5_data import split, target, tensor, weights
from diagnostics.phase5_scores import proper, summarize


def test_decision_boundary_ignores_routing_and_rejects_private_features(tracker,turn_request):
    obs,_ = snapshot_request(turn_request,1,tracker)
    vector = features(obs)
    assert len(vector) == len(FEATURES)
    assert features(replace(obs, request_id=1900)) == vector
    with pytest.raises(FrozenInstanceError):
        obs.turn = 5
    with pytest.raises(TypeError):
        features(asdict(obs))
    for p in [replace(obs.opponent_revealed[0],hidden_moves=("surf",)),
              replace(obs.opponent_revealed[0],moves_complete=True)]:
        with pytest.raises(ValueError,match="opponent"):
            features(replace(obs,opponent_revealed=(p,)))
    with pytest.raises(ValueError,match="Future"):
        features(replace(obs,turn=-1))


def test_labels_require_both_verified_inputs_and_reciprocal_adjacency(tracker,turn_request):
    obs,_ = snapshot_request(turn_request,1,tracker)
    def label(a,b,i):
        return dict(commit_status="verified",match_status="completed",engine_input_index=i,match=0,
            turn=1,decision_id=a,snapshot_sha256=a,player=a,observer_snapshot_sha256=b,
            observer_decision_id=b,committed_engine_choice="move surf",intended_kind="move_choice",
            genuine_switch_move_choice=True)
    left,right = label("a","b",3),label("b","a",4)
    row = dict(decision_id="b",snapshot_sha256="b",chosen_action="move:surf")
    assert target(left,right,row,obs) == (REPLIES.index("attack"),"paired")
    for altered in [dict(right,engine_input_index=6),dict(right,observer_snapshot_sha256="other"),
                    dict(right,turn=2),dict(right,committed_engine_choice="move blizzard")]:
        with pytest.raises(ValueError):
            target(left,altered,row,obs)
    for altered in [dict(right,commit_status="unknown"),dict(right,genuine_switch_move_choice=False),None]:
        assert target(left,altered,row,obs)[0] is None
    switched = dict(right,intended_kind="voluntary_switch",committed_engine_choice="switch 3")
    d = dict(row,chosen_action="switch:4",command="/choose switch 3|6")
    before = features(obs)
    for species, outcome in [("starmie",0),("tauros",1)]:
        d["observation"] = {"own_team":[dict(species=species,slot=4)]}
        assert target(left,switched,d,obs) == (outcome,"paired")
        assert before == features(obs)


def test_group_split_weights_and_known_loss():
    assert len({split("run:"+str(i)) for i in range(4)}) == 1
    keys = [("r:0","a"),("r:0","b"),("r:0","a"),("r:4","b")]
    assert np.allclose(weights(keys), [.125,.25,.125,.5])
    rows = [(k,s,[0.]*len(FEATURES),0.) for k,s in keys]
    batch = tensor(rows,False)
    stats = summarize(batch,dict(value=np.array([.25]*4),other=np.array([.5]*4)),"value")
    assert stats["blocks"]==2
    assert stats["models"]["value"]["log_loss"] == pytest.approx(-np.log(.75))
    assert stats["models"]["other"]["value_minus_this_brier"]["delta"] == pytest.approx(-.1875)
    with pytest.raises(ValueError):
        proper(np.array([np.nan]),np.array([1]))


def test_strict_legal_model_roundtrip():
    name = "reply"
    model = build(name)
    record = dict(schema=schema(),seeds=[51,52,53],temperature=1.,kind=name,
                  weights=[{k:v.tolist() for k,v in model.state_dict().items()}]*3)
    loaded = restore(record,name)
    x = torch.zeros(7,len(FEATURES))
    assert np.allclose(loaded.predict(x), model(x).detach().softmax(1).numpy())
    assert all(not p.requires_grad for m in loaded.models for p in m.parameters())
    for bad in [False,float("inf"),float("nan")]:
        altered = copy.deepcopy(record)
        altered["weights"][0]["0.weight"][0][0] = bad
        with pytest.raises(ValueError,match="parameter"):
            restore(altered,name)
    for field,value in [("schema",{}),("temperature",True),("kind","value"),("seeds",[55])]:
        with pytest.raises(ValueError):
            restore({**record,field:value},name)
