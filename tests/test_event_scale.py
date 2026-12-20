import numpy as np
import pytest

from battlemind.event_archive import examples, partition, archive_groups
from battlemind.public_events import Context


def test_quarantine_and_windows():
    assert [partition(d) for d in ("2017-01-01","2023-07-31","2023-08-01","2023-09-30",
                                    "2023-10-01","2023-11-30","2023-12-01")] == [
        "fit","fit","validation","validation",None,None,"check"]


def test_bad_range_fails_before_decode(tmp_path):
    path = tmp_path/"bad"
    path.write_bytes(b"bad")
    with pytest.raises(ValueError, match="mismatch"):
        archive_groups(path, {})


def test_prefix_only_missing_actions_and_pov_reset():
    a, b = Context("a","b"), Context("c","d")
    pair = [[(a,None),(b,"move:x"),(a,"move:z")],[(a,"move:y")]]
    rows = list(examples(pair))
    assert rows[0] == ("c","d","a","b",1,"move:x")
    assert rows[-1][2:5] == ("start","start",0)
    pair[0] = [(a,"move:other"),(b,"switch:other"),(b,None)]
    assert list(examples(pair))[1][:-1] == rows[0][:-1]


def test_train_only_vocabulary_fallback_and_equal_game_weights():
    torch = pytest.importorskip("torch")
    from battlemind.event_net import Vocabulary, Batch, priors
    x = ("a","b","start","start",0,"move:x")
    y = ("b","a","a","b",1,"switch:y")
    games = [[x,y],[x]]
    v = Vocabulary(games)
    assert v.covered("a","b",["move:x","switch:y"])
    assert not v.covered("a","b",["move:x","switch:y"],2)
    assert not v.covered("a","new",["move:x"])
    assert not v.covered("a","b",["move:x","move:new"])
    unseen = Batch([[("unknown","b","start","start",0,"move:new")]],v)
    assert unseen.x[0,0] == unseen.y[0] == 0
    assert "move:new" not in v.events
    train = Batch(games,v)
    assert train.weights.tolist() == [.5,.5,1.]
    freq, shrunk = priors(train,v)
    torch.testing.assert_close(freq[v.ids["a"]],shrunk[v.ids["a"],0])


def test_ablation_reloading_and_ranking(tmp_path):
    torch = pytest.importorskip("torch")
    from battlemind.event_net import Vocabulary, Batch, priors, EventNet, metrics
    from battlemind.event_scale import save_reload, rerank
    games = [[("a","b","start","start",0,"move:x"),("a","b","b","a",3,"switch:y")]]
    v = Vocabulary(games)
    data = Batch(games,v)
    freq,_ = priors(data,v)
    net = EventNet(freq,False)
    current = net(data.x)
    torch.testing.assert_close(current[0],current[1])
    restored = save_reload(tmp_path/"net.json",net,v,data)
    assert not any(p.requires_grad for p in restored.parameters())
    with pytest.raises(ValueError):
        metrics(data,torch.full_like(current,float("nan")))
    base = np.array([.45,.55])
    tokens = ["move:x","switch:y"]
    p = rerank(base,tokens,np.array([.1,.89,.01]),v)
    assert p.sum() == pytest.approx(1) and p[0] > p[1] > 0
    np.testing.assert_allclose(rerank(base,tokens,freq[0].numpy(),v),base)
