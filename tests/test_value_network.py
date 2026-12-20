from dataclasses import replace
import json
import numpy as np
import pytest
from battlemind.adapter import snapshot_request
from battlemind.value_data import encode, weights, NAMES


def test_visible_only(turn_request, tracker):
    obs = snapshot_request(turn_request, 1, tracker)[0]
    original = encode(obs)
    assert len(original) == len(NAMES)
    assert np.array_equal(original, encode(replace(obs, request_id=555)))
    with pytest.raises(ValueError):
        encode({'observation': obs, 'winner': 'a'})
    foe = obs.opponent_revealed[0]
    changed = replace(foe, health=replace(foe.health, maximum=None))
    assert encode(replace(obs, opponent_revealed=(changed,)))[NAMES.index('foe_active_hp_missing')] == 1
    assert np.array_equal(original, encode(obs))


def test_balance():
    records = [('long','a')]*5 + [('long','b'), ('short','a'), ('short','b')]
    w = weights(records)
    assert np.allclose([w[:5].sum(), *w[5:]], .25)
    with pytest.raises(ValueError):
        weights(records[:-1])


def test_reload_and_nonfinite_rejection(tmp_path, turn_request, tracker):
    pytest.importorskip('torch')
    from battlemind.value_network import VERSION, model, restore, predict
    path = tmp_path/'model.json'
    net = model('neural')
    data = dict(schema=VERSION, kind='neural', features=NAMES,
                weights={k: v.tolist() for k,v in net.state_dict().items()})
    path.write_text(json.dumps(data))
    obs = snapshot_request(turn_request, 1, tracker)[0]
    assert predict(net, obs) == predict(restore(path), obs)
    data['weights']['0.bias'][0] = float('nan')
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        restore(path)


def test_grouped_scores():
    pytest.importorskip('torch')
    from battlemind.value_network import evaluate
    r = [('long','a',1,None,1)]*10 + [('long','b',2,None,0),
        ('short','a',1,None,0), ('short','b',1,None,1)]
    result = evaluate(r, dict(linear=np.full(13,.5), neural=np.array([.9]*10+[.1,.5,.5])))
    assert result['neural']['metrics']['overall']['brier'] == pytest.approx(.13)
    assert result['neural_minus_linear_brier']['interval95'] == pytest.approx([-.24,0])
