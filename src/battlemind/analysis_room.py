"""Local, recorded-only search inspection. No launch, write, model or upload endpoints."""
import argparse
import asyncio
import mimetypes

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse,Response
import uvicorn

from .acceptance import strict_json
from .demo_bundle import check_assets
from .environment import ROOT,sha256
from .planning.display import ID,index


def asset_bytes(assets):
    pin = check_assets(assets)
    files = {"/assets/"+k:assets/k for k in pin["files"] if not k.startswith(("licenses/","source/"))}
    viewer = ROOT/"src/battlemind/viewer"
    files.update({"/"+name:viewer/name for name in ("app.css","app.js","boot.js","analysis.js")})
    files["/"] = viewer/"index.html"
    return {url:(p.read_bytes(),mimetypes.guess_type(p.name)[0] or "application/octet-stream")
            for url,p in files.items()}


def create_app(record,assets,port):
    if not 1024<=port<=65535 or port==8000:
        raise ValueError("Separate unprivileged local port required")
    if record.stat().st_size>2_000_000:
        raise ValueError("Recording too large")
    data = strict_json(record.read_text("utf8"))
    frames = index(data)
    replay = data["replay"]
    proof = sha256(record)
    host = f"127.0.0.1:{port}"
    # Pin the exact served bytes once. Never join an HTTP path to a filesystem path.
    content = asset_bytes(assets)
    app = FastAPI(docs_url=None,redoc_url=None,openapi_url=None)
    counters = dict(open_streams=0,connections=0,frames=0,rejected=0)
    timeline = [dict(turn=t,changed=any(d["direct"]!=d["choice"] for d in entries),
                     nodes=sum(d["nodes"] for d in entries)) for t,entries in frames.items()]
    state = dict(replays=[{k:replay[k] for k in ("id","title","status","origin")}],
                 analysis=dict(timeline=timeline,sha256=proof),policies=[],token=None,
                 ledger=dict(requested=0,maximum_games=0,run_seconds=0,maximum_run_seconds=0,state="read-only"))

    @app.middleware("http")
    async def local(request: Request,call_next):
        if request.headers.get("host")!=host:
            return Response(status_code=403)
        response = await call_next(request)
        response.headers.update({"Cache-Control":"no-store","X-Content-Type-Options":"nosniff",
            "Content-Security-Policy":"default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            f"img-src 'self' data:; connect-src 'self' ws://{host}; frame-ancestors 'none'; base-uri 'none'; "
            "form-action 'none'; media-src 'none'"})
        return response

    @app.get("/api/state")
    async def status():
        return state

    @app.get("/api/replay/"+ID)
    async def playback():
        return {**replay,"provenance":{}}

    @app.get("/api/metrics")
    async def metrics():
        return dict(**counters,turns=len(frames),decisions=len(data["frames"]),games_requested=0)

    @app.websocket("/api/turns")
    async def stream(ws: WebSocket):
        if (ws.headers.get("host")!=host or ws.headers.get("origin")!="http://"+host
                or counters["open_streams"]>=4):
            counters["rejected"] += 1
            await ws.close(code=1008)
            return
        await ws.accept()
        counters["connections"] += 1
        counters["open_streams"] += 1
        try:
            while True:
                packet = await ws.receive()
                if packet["type"]=="websocket.disconnect":
                    break
                text = packet.get("text","")
                if not text.isascii() or not text.isdecimal() or len(text)>3 or int(text) not in frames:
                    counters["rejected"] += 1
                    await ws.close(code=1008)
                    return
                turn = int(text)
                await asyncio.wait_for(ws.send_json(dict(turn=turn,frames=frames[turn])),2)
                counters["frames"] += 1
        except (WebSocketDisconnect,TimeoutError):
            pass
        finally:
            counters["open_streams"] -= 1

    @app.get("/{path:path}")
    async def static(path: str):
        found = content.get("/"+path)
        return Response(found[0],media_type=found[1]) if found else JSONResponse({},status_code=404)

    return app


async def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--port",type=int,default=8766)
    p.add_argument("--seconds",type=int,default=900)
    args = p.parse_args()
    if not 1<=args.seconds<=3600:
        raise ValueError("Choose 1..3600 seconds")
    root = ROOT/"docs/phase6"
    record = root/"spotlight.json"
    if sha256(record)!=(root/"spotlight.sha256").read_text().strip():
        raise ValueError("Changed public recording")
    app = create_app(record,ROOT/".local/viewer-assets",args.port)
    config = uvicorn.Config(app,host="127.0.0.1",port=args.port,ws_max_size=128,ws_max_queue=4,
                            timeout_graceful_shutdown=3,access_log=False,proxy_headers=False)
    server = uvicorn.Server(config)
    task = asyncio.create_task(server.serve())
    try:
        await asyncio.wait([task],timeout=args.seconds)
    finally:
        server.should_exit = True
        await task


if __name__=="__main__":
    asyncio.run(main())
