from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

torch = pytest.importorskip("torch")
from battlemind import action_policy as policy
from battlemind.adapter import snapshot_request
from battlemind.action_features import encode_menu
from battlemind.schema import PublicEvent
from battlemind.environment import sha256
from battlemind.action_baselines import save


@pytest.fixture
def model(turn_request, tracker):
    obs = snapshot_request(turn_request, 1, tracker)[0]
    columns = sorted({k for a in encode_menu(obs) for k,_ in a.values} | {"switch_recent"})
    vocab = policy.vocabulary([obs], columns)
    return obs, vocab, policy.Encoder(vocab), policy.ActionNet(vocab,"full")


def test_order_mask_and_metadata(model):
    obs, _, enc, net = model
    route, p = policy.distribution(obs,enc,[net])
    assert route == "neural" and p.sum() == pytest.approx(1)
    reversed_obs = replace(obs, request_id=555, own_team=obs.own_team[::-1],
                           legal_actions=obs.legal_actions[::-1])
    assert np.allclose(policy.distribution(reversed_obs,enc,[net])[1],p[::-1])
    x = policy.pack([enc(obs)])
    assert net(*x).softmax(1)[0,3:].sum() == 0
    with pytest.raises(ValueError):
        enc(replace(obs,public_history=(PublicEvent(2,"switch","own:2",()),)))
    with pytest.raises(ValueError):
        enc(replace(obs,opponent_revealed=(replace(obs.opponent_revealed[0],hidden_moves=("surf",)),)))


def test_ablations(model):
    obs, vocab, enc, net = model
    later = replace(obs,turn=2)
    history = replace(later,public_history=(*obs.public_history,PublicEvent(1,"switch","own:1",())))
    assert not np.array_equal(enc(later)[4],enc(history)[4])
    ablated = policy.ActionNet(vocab,"no_history")
    assert torch.equal(ablated(*policy.pack([enc(later)])),ablated(*policy.pack([enc(history)])))
    blind = policy.ActionNet(vocab,"no_identity")
    assert not blind.entity_mask[:len(vocab["entity"])].any()
    assert not any(blind.action_mask[i] for i,k in enumerate(vocab["action"])
                   if k.startswith(("switch:","move:")))
    assert net.entity_mask.all()


def test_support_routes(model):
    obs, _, enc, _ = model
    singleton = replace(obs,legal_actions=obs.legal_actions[:1])
    assert policy.distribution(singleton,enc,[])[1].tolist() == [1.]
    mixed = replace(obs,legal_actions=(replace(obs.legal_actions[0],kind="engine",
                    move_id="fight",id="engine:fight"),obs.legal_actions[-1]))
    route, p = policy.distribution(mixed,enc,[])
    assert route == "v2" and p.sum() == 1


def test_checkpoint(model,tmp_path):
    obs, vocab, enc, net = model
    data = dict(version=policy.VERSION,source=sha256(Path(policy.__file__)),vocab=vocab,
                variant="full",weights={k:v.tolist() for k,v in net.named_parameters()})
    path = tmp_path/"model.json"
    save(path,data)
    _, loaded = policy.restore(path,sha256(path))
    assert all(not p.requires_grad for p in loaded.parameters())
    assert np.array_equal(policy.distribution(obs,enc,[loaded])[1],policy.distribution(obs,enc,[net])[1])
    with pytest.raises(ValueError):
        policy.restore(path,"changed")
    data["weights"]["score.4.bias"] = [1e80]
    bad = tmp_path/"bad.json"
    save(bad,data)
    with pytest.raises(ValueError):
        policy.restore(bad,sha256(bad))
