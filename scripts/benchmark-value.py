"""Bounded, closed-loop HTTP benchmark using retained observer-only snapshots."""
import argparse
import asyncio
import json
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import numpy as np
import psutil
import torch

from battlemind.environment import ROOT, sha256
from battlemind.schema import snapshot_from_dict
from battlemind.value_network import save
from battlemind.value_phase2 import features, probabilities, restore


async def measure(client, payloads, concurrency, count):
    semaphore = asyncio.Semaphore(concurrency)

    async def one(i):
        async with semaphore:
            data, expected = payloads[i % len(payloads)]
            start = time.perf_counter()
            try:
                response = await client.post('/v1/value', content=data)
                response.raise_for_status()
                actual = response.json()['win_probabilities']
                elapsed = (time.perf_counter()-start)*1000
                if len(actual)!=len(expected) or not np.allclose(actual,expected,atol=1e-6,rtol=0):
                    return dict(error='prediction mismatch')
                return dict(ms=elapsed)
            except (httpx.HTTPError, ValueError, KeyError) as exc:
                return dict(error=str(exc))

    started = time.perf_counter()
    results = await asyncio.gather(*(one(i) for i in range(count)))
    seconds = time.perf_counter()-started
    return dict(seconds=seconds, results=results)


async def benchmark(directory, out):
    out.mkdir(parents=True,exist_ok=False)
    torch.set_num_threads(1)
    nets = restore(directory/'full.json')
    digest = sha256(directory/'full.json')
    source = ROOT/'runs/v4-development/v2-vs-gen1-heuristic/decisions.jsonl'
    with source.open(encoding='utf8') as stream:
        observations = [json.loads(next(stream))['observation'] for _ in range(64)]
    x = torch.from_numpy(np.stack([features(snapshot_from_dict(o)) for o in observations]))
    direct = probabilities(nets,x).mean(axis=0)
    payloads = {}
    for size in (1,16):
        payloads[size] = [(json.dumps(dict(snapshots=observations[i:i+size])).encode(),
                           direct[i:i+size]) for i in range(0,64,size)]
    host = '127.0.0.1'
    with socket.socket() as s:
        s.bind((host,0))
        port = s.getsockname()[1]
    summary = dict(checkpoint=digest, source_sha256=sha256(source), port=port, conditions=[],
                   benchmark_sha256=sha256(Path(__file__)), api_sha256=sha256(ROOT/'src/battlemind/value_api.py'))
    with (out/'server.log').open('x') as log:
        proc = subprocess.Popen([sys.executable,'-B','-m','battlemind.value_api','--model-dir',
            str(directory),'--port',str(port)],stdout=log,stderr=subprocess.STDOUT)
        try:
            async with asyncio.timeout(120), httpx.AsyncClient(base_url=f'http://{host}:{port}',
                    trust_env=False,timeout=5,headers={'Content-Type':'application/json'}) as client:
                for _ in range(150):
                    if proc.poll() is not None:
                        raise RuntimeError('Server exited')
                    try:
                        health = await client.get('/health')
                        if health.json()['sha256'] != digest:
                            raise RuntimeError('Unexpected model')
                        break
                    except httpx.ConnectError:
                        await asyncio.sleep(.1)
                else:
                    raise TimeoutError('Startup failed')
                owner, = [c.pid for c in psutil.net_connections('tcp')
                          if c.status == psutil.CONN_LISTEN and c.laddr.port == port]
                parent = psutil.Process(proc.pid)
                if owner not in [p.pid for p in [parent,*parent.children(recursive=True)]]:
                    raise RuntimeError('Unexpected listener owner')
                server = psutil.Process(owner)
                summary['server_pid'] = owner
                for size in (1,16):
                    for concurrency in (1,4):
                        warm = await measure(client,payloads[size],concurrency,10)
                        if any('error' in r for r in warm['results']):
                            raise ValueError(warm)
                        rounds = [await measure(client,payloads[size],concurrency,100) for _ in range(3)]
                        save(out/f'b{size}-c{concurrency}.json',rounds)
                        elapsed = sum(r['seconds'] for r in rounds)
                        ms = [v['ms'] for r in rounds for v in r['results'] if 'ms' in v]
                        row = dict(batch=size,concurrency=concurrency,requests=300,failures=300-len(ms),
                            p50_ms=np.percentile(ms,50),p95_ms=np.percentile(ms,95),
                            requests_s=len(ms)/elapsed,positions_s=size*len(ms)/elapsed,
                            rss_bytes=server.memory_info().rss)
                        summary['conditions'].append(row)
                        print(row,flush=True)
        finally:
            if proc.poll() is None:
                parent = psutil.Process(proc.pid)
                children = parent.children(recursive=True)
                for child in reversed(children):
                    try:
                        child.terminate()
                    except psutil.NoSuchProcess:
                        pass
                _, alive = psutil.wait_procs(children, timeout=3)
                summary['remaining_children'] = [p.pid for p in alive]
                if proc.poll() is None:
                    proc.terminate()
            proc.wait(timeout=5)
            summary['remaining_listeners'] = [c.pid for c in psutil.net_connections('tcp')
                if c.status == psutil.CONN_LISTEN and c.laddr.port == port]
            save(out/'report.json',summary)
    if summary.get('remaining_children') or summary['remaining_listeners'] or any(c['failures'] for c in summary['conditions']):
        raise RuntimeError('Benchmark failed')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--model-dir',required=True,type=Path)
    parser.add_argument('--output',required=True,type=Path)
    args = parser.parse_args()
    asyncio.run(benchmark(args.model_dir,args.output))
