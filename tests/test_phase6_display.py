from hashlib import sha256
import json
from pathlib import Path

import pytest
pytest.importorskip("fastapi")

from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
from battlemind import analysis_room
from battlemind.planning.display import ID, VERSION, index
from battlemind.viewer_records import VERSION as PLAYBACK


def recording():
    frame = dict(turn=1,choice="move:surf",direct="move:surf",budget="direct",gate="singleton",
                 nodes=0,ms=1.,support=None,entropy=None,disagreement=None,blend=None,prior=None,
                 calibrated=None,gru=None,replies={},ranking=[dict(action="move:surf",before=None,
                        score=None,value=None,downside=None)])
    record = dict(schema_version=PLAYBACK,id=ID,title="test",origin="projection",
                  status="completed",outcome="a",detail=None,lines=["|gen|1","|turn|1","|win|Side 1"],
                  explanations=[],provenance={"tag":"test"},limitations=[])
    return dict(version=VERSION,replay=record,frames=[frame])


def test_serve_only_recorded_allowlist(tmp_path,monkeypatch):
    data = recording()
    path = tmp_path/"trace.json"
    path.write_text(json.dumps(data))
    monkeypatch.setattr(analysis_room,"asset_bytes",lambda _: {"/":(b"ok","text/html")})
    origin = "http://127.0.0.1:8766"
    app = analysis_room.create_app(path,None,8766)
    with TestClient(app,base_url=origin) as client:
        assert client.get("/").text=="ok"
        assert client.get("/api/state",headers={"host":"example.com"}).status_code==403
        assert client.get("/api/state").json()["ledger"]["maximum_games"]==0
        assert not client.get("/api/replay/phase6").json()["provenance"]
        for url in ("/api/replay/other","/docs","/assets/source/LICENSE","/predictor.json","/privileged/labels.jsonl"):
            assert client.get(url).status_code==404
        assert client.post("/api/demo",json={}).status_code in (404,405)
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect("ws://127.0.0.1:8766/api/turns",headers={"Origin":"http://bad.test"}):
                pass
        with client.websocket_connect("ws://127.0.0.1:8766/api/turns",headers={"Origin":origin}) as ws:
            ws.send_text("1")
            assert ws.receive_json()==dict(turn=1,frames=data["frames"])
            ws.send_text("2")
            with pytest.raises(WebSocketDisconnect):
                ws.receive_json()
        report = client.get("/api/metrics").json()
        assert report["games_requested"]==report["open_streams"]==0
        assert report["frames"]==1 and report["rejected"]==2


def test_no_live_or_private_frames():
    data = recording()
    data["replay"].update(status="running",outcome=None,lines=["|gen|1"])
    with pytest.raises(ValueError):
        index(data)
    for extra in ({"ms":True},{"action":"private"},{"choice":"move:secret"},{"replies":{"private":1}},
                  {"support":2},{"entropy":float("nan")}):
        data = recording()
        data["frames"][0].update(extra)
        with pytest.raises(ValueError):
            index(data)


def test_published_walkthrough_and_scores_match_the_recording():
    folder = Path(__file__).resolve().parents[1] / "docs/phase6"
    raw = (folder/"spotlight.json").read_bytes()
    assert sha256(raw).hexdigest() == (folder/"spotlight.sha256").read_text().strip()
    assert sha256(raw).hexdigest() == "6de77334cafe77c1b3b843a59e7dccc8bd6c85c29d5a828be8037d60ababc9be"
    data = json.loads(raw)
    by_turn = index(data)
    assert list(by_turn) == list(range(1,33)) and len(data["frames"]) == 37
    assert [r["turn"] for r in data["frames"] if r["direct"]!=r["choice"]] == [1,2,7,13]
    assert [t for t,rs in by_turn.items() if len(rs)==2] == [4,5,12,29,30]
    assert data["replay"]["outcome"] == "b" and data["replay"]["provenance"] == {}
    assert sum(r["nodes"]>0 for r in data["frames"]) == 15
    # Check every visible re-ranking, independently of the model and private simulator records.
    for r in data["frames"]:
        if not r["nodes"]:
            continue
        menu = {a["action"]:a for a in r["ranking"]}
        leader = menu[r["direct"]]
        assert max(menu,key=lambda a:menu[a]["before"]) == r["direct"]
        assert max(menu,key=lambda a:menu[a]["score"]) == r["choice"]
        for candidate in menu.values():
            gain = 0.
            if candidate["value"] is not None:
                risk = (.10+.25*r["entropy"])*candidate["downside"]
                gain = 4*(candidate["value"]-leader["value"]-risk)
            assert candidate["score"] == pytest.approx(candidate["before"]+min(.60,max(-.60,gain)),abs=1e-10)
        p = r["replies"]
        assert p["new-switch"]+p["known-switch"] == pytest.approx(
            r["calibrated"]+r["blend"]*(r["gru"]-r["calibrated"]),abs=1e-6)
    t, = by_turn[7]
    assert (t["choice"],t["direct"],t["nodes"]) == ("move:psychic","move:sleeppowder",12)
    assert round(100*t["replies"]["setup"],2) == 2.06
    lines = data["replay"]["lines"]
    assert "|Agility|" in lines[lines.index("|turn|7")+1]
    assert by_turn[5][0]["choice"] == "move:rockslide"
    assert all("|Rock Slide|" not in line for line in lines[lines.index("|turn|5"):lines.index("|turn|6")])
