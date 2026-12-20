"""Local-only frozen position inference. No live battle or training routes."""
import argparse
import json
from pathlib import Path

import numpy as np
import torch
import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .environment import sha256
from .schema import DecisionSnapshot
from .value_phase2 import VERSION, features, probabilities, restore


class Batch(BaseModel):
    model_config = ConfigDict(extra='forbid')
    snapshots: list[DecisionSnapshot] = Field(min_length=1, max_length=32)


def decode(raw):
    # Validate in JSON mode so frozen tuples accept JSON arrays.
    batch = Batch.model_validate_json(raw, strict=True, extra='forbid')
    for obs in batch.snapshots:
        if not 1 <= len(obs.own_team) <= 6 or len(obs.opponent_revealed)>6 or obs.turn < 0:
            raise ValueError('Invalid team or turn')
        if not obs.legal_actions or any(e.turn>obs.turn or e.turn<0 for e in obs.public_history):
            raise ValueError('Invalid request')
        for m in (*obs.own_team,*obs.opponent_revealed):
            hp = m.health
            if m.hidden_moves is not None and m.hidden_moves or hp.current<0 or (
                hp.maximum is not None and (hp.maximum<=0 or hp.current>hp.maximum)):
                raise ValueError('Invalid Pokémon view')
    return batch.snapshots


def create_app(directory: Path):
    torch.set_num_threads(1)
    path = directory/'full.json'
    digest = sha256(path)
    if digest != json.loads((directory/'freeze.json').read_text())['full.json']:
        raise ValueError('Checkpoint hash mismatch')
    nets = restore(path)
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    identity = dict(version=VERSION, sha256=digest)

    @app.get('/health')
    async def health():
        return identity

    @app.post('/v1/value')
    async def value(request: Request):
        if request.headers.get('content-type','').split(';')[0] != 'application/json':
            raise HTTPException(415)
        body = bytearray()
        async for chunk in request.stream():
            if len(body)+len(chunk)>2_097_152:
                raise HTTPException(413)
            body.extend(chunk)
        try:
            snapshots = decode(body)
            x = np.stack([features(obs) for obs in snapshots])
            if not np.isfinite(x).all():
                raise ValueError('Invalid input')
        except (ValidationError, ValueError, KeyError, OverflowError):
            return JSONResponse({'detail':'Invalid observer snapshot batch'},status_code=422)
        result = probabilities(nets,torch.from_numpy(x)).mean(axis=0)
        return dict(**identity, win_probabilities=result.tolist())

    return app


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--model-dir',type=Path,required=True)
    parser.add_argument('--port',type=int,default=8766)
    args = parser.parse_args()
    uvicorn.run(create_app(args.model_dir),host='127.0.0.1',port=args.port,
                access_log=False,proxy_headers=False,ws='none')
