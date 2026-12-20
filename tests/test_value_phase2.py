from dataclasses import asdict, replace
import json

import pytest
import numpy as np

pytest.importorskip("torch")
from battlemind.adapter import snapshot_request
from battlemind.schema import PublicEvent
from battlemind.value_phase2 import FEATURES, GROUPS, features, mask_for, linear, tensors


def test_ablations_and_history(turn_request,tracker):
    obs = snapshot_request(turn_request,1,tracker)[0]
    assert sorted(i for group in GROUPS.values() for i in group) == list(range(len(FEATURES)))
    event = PublicEvent(1,'move','opponent:1',('recover',))
    now = replace(obs,turn=2,public_history=(event,))
    assert features(now)[FEATURES.index('opponent_move')] == .25
    assert features(replace(now,turn=4))[FEATURES.index('opponent_move')] == 0
    mask = mask_for('without_history').numpy()
    assert np.array_equal(features(now)*mask,features(replace(now,public_history=()))*mask)
    assert np.array_equal(features(now),features(replace(now,request_id=4000)))


def test_linear_validation_does_not_fit_scaler():
    def data(x):
        return tensors([('key',s,1,np.full(len(FEATURES),x+i,dtype=np.float32),float(i))
                        for i,s in enumerate('ab')])
    result = linear(data(0),data(20))
    assert result['mean'] == [.5]*len(FEATURES)
    assert max(row['max_gradient'] for row in result['candidates']) < 1e-5


def test_batch_contract(tmp_path,turn_request,tracker):
    pytest.importorskip('fastapi')
    pytest.importorskip('httpx')
    from fastapi.testclient import TestClient
    from battlemind.value_api import create_app
    from battlemind.value_phase2 import SEEDS, VERSION, network, sha256
    obs = asdict(snapshot_request(turn_request,1,tracker)[0])
    net = network()
    state = {k:v.tolist() for k,v in net.state_dict().items()}
    path = tmp_path/'full.json'
    path.write_text(json.dumps(dict(schema=VERSION, features=FEATURES, variant='full',
        models=[dict(seed=s,weights=state) for s in SEEDS])))
    (tmp_path/'freeze.json').write_text(json.dumps({'full.json':sha256(path)}))
    with TestClient(create_app(tmp_path)) as client:
        def post(*items):
            return client.post('/v1/value',json={'snapshots':items})
        assert post().status_code == post(*([obs]*33)).status_code == 422
        assert post(dict(obs,winner='a')).status_code == 422
        assert post(dict(obs,format='gen9ou')).status_code == 422
        assert post(dict(obs,turn='1')).status_code == 422
        assert post(dict(obs,own_team=[dict(obs['own_team'][0],hidden_moves=['secret'])])).status_code == 422
        a,b = post(obs,obs).json()['win_probabilities']
        assert 0<=a==b<=1
        assert client.get('/health').json()['sha256'] == sha256(path)
        assert client.get('/full.json').status_code == 404
    path.write_text('{}')
    with pytest.raises(ValueError,match='hash'):
        create_app(tmp_path)
