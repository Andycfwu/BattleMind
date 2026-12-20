# Phase 2 — what predicts a win and what inference costs

[Experiment plan](VALUE-PHASE2-PLAN.md) · [Roadmap](ML-SYSTEMS-ROADMAP.md)

## ML results

The retained V4 split provided 72 training games (4,730 positions), 24 validation
games (1,527 positions) and 288 retrospective test games. We excluded all 48
switch-active development games before fitting. The primary test contains 96
switch-active games with 7,652 positions, both perspectives included. The three
test schedules each have 96 games. These were previously analyzed for other
experiments. Switch-moderate is related to switch-active. This tests transfer
to a reserved strategy within a fixed pool, with no claim about novel families,
humans, new teams or stronger play.

The 40 inputs add two potential same-type attack multipliers, an unknown
matchup flag, and each side's move, switch and damage announcement counts
over the preceding two turns. Counts are capped at four. Public announcements
do not establish voluntary intent. The original HP, status and request features
are unchanged. The supervised target is an outright win under the historical
policies, with draws coded as zero. Both sides carry equal weight within games
and every game carries equal weight. Only the frozen snapshot enters inference.

| Model | Switch-active log loss | Switch-moderate | V2 heuristic |
|---|---:|---:|---:|
| Constant | .69295 | .69281 | .69295 |
| Standardized logistic | .45977 | .53964 | .51385 |
| Material only | .45566 | .54462 | .52254 |
| Original features, refitted | .45711 | .53157 | .50809 |
| Full neural ensemble | .46020 | .53247 | .50666 |

All four logistic fits reached maximum absolute objective gradients below
0.000001. Validation selected L2 strength .0001 at the search boundary.
On the primary test the linear minus neural log-loss difference was −.00043
(whole-battle bootstrap 95% interval −.01431 to +.01262). Brier scores were
.14897 linear and .15059 neural. Phase 1's 15.5% gain does not carry over
to this stronger comparison. Training population, features and solver all
changed, so this comparison cannot isolate why. Among the ensemble's 1,677
positions in its highest probability bin, weighted mean prediction was 91.20%
and observed win frequency was 91.12%. See report.json for all calibration
bins, turn bands, individual seed losses and paired differences.

## Which features matter?

We refit each ablation from the same three initializations, zeroing the
specified input columns. Positive differences mean removing that group hurt.
Intervals resample whole games and do not capture uncertainty across training
datasets. Multiple comparisons are exploratory.

| Removed group | Change in primary log loss | Paired descriptive 95% interval |
|---|---:|---:|
| Visible team HP, alive/fainted counts, unseen counts and missingness | +.15077 | +.10455 to +.19731 |
| Active type matchup | +.00568 | +.00091 to +.01016 |
| Turn and legal request context | +.00427 | −.00394 to +.01201 |
| Team sleep/freeze and active status | −.00165 | −.01147 to +.00864 |
| Active HP, presence and displayed boosts | −.00433 | −.01980 to +.01165 |
| Two-turn public history | −.00450 | −.01126 to +.00186 |

Team material was the dominant group in all three schedules. Removing it
raised log loss to .61097, .63246 and .60505 respectively. Status helped more
against the heuristic than against switch-active. Correlated inputs can
substitute for each other. This analysis cannot separate the importance of
HP from fainted counts or rule out richer history representations.

## Local service and benchmark

The API loads three frozen neural models once, verifies the full checkpoint
against its local freeze, validates JSON in strict mode and returns their mean
sigmoid probability in input order. The trusted operator supplies the model
directory. Clients cannot specify model paths. GET /health returns the version
and hash. POST /v1/value takes application/json with a snapshots array of 1–32
Gen 1 v1.1 observer snapshots and a 2 MiB body limit. Send only observation
objects from decisions.jsonl. Invalid batches fail as a unit. No training,
viewer, log-serving or Showdown routes are present.

| Batch | Concurrent requests | p50 ms | p95 ms | Requests/s | Positions/s |
|---:|---:|---:|---:|---:|---:|
| 1 | 1 | 2.31 | 2.93 | 409 | 409 |
| 1 | 4 | 6.06 | 7.98 | 599 | 599 |
| 16 | 1 | 4.83 | 6.37 | 193 | 3,081 |
| 16 | 4 | 12.74 | 22.09 | 279 | 4,460 |

The second benchmark used real loopback HTTP, one Uvicorn worker, one PyTorch
CPU thread, a closed-loop HTTPX client and persistent connections. There were
10 warmups then 3 rounds of 100 timed requests per condition. All 1,200 timed
requests (10,200 positions) matched direct inference within absolute 1e−6.
Latency starts after client concurrency admission, includes HTTP and response
decoding, and excludes payload construction and parity checking. Throughput
includes client parity checks. The same first 64 retained development positions
were rotated. Server RSS sampled after conditions was about 260–262 MiB.
No external traffic, load balancer or production capacity claim. Batching at
concurrency four delivered 7.44× the position throughput with higher tail
latency. Prefer single-position calls for interactive inference.

The first run passed prediction parity but failed its immediate cleanup check.
Windows used a launcher and a separate server process. The listener was gone
on recheck. Its RSS sample measured the launcher. The second run tracked the
actual listener owner and waited for child termination. No children or listeners
remained. Both reports are retained separately.

## Reproduce locally in PowerShell

Requires the base environment, retained V4 directories and optional value
dependencies from [Phase 1](VALUE-NETWORK.md). Install the additional locked
packages once in a fresh local target. Existing output names are single-use.

```powershell
. .\scripts\env.ps1
.\.venv\Scripts\python.exe -m pip install --only-binary=:all: --target .local/value-api -r requirements-api.lock
$env:PYTHONPATH=".local/value-api;.local/value-deps"
.\.venv\Scripts\python.exe -B -m pytest -q tests/test_value_phase2.py tests/test_value_network.py
.\.venv\Scripts\python.exe -B -m battlemind.value_phase2 --output runs/value-phase2-FRESH
.\.venv\Scripts\python.exe -B scripts/benchmark-value.py --model-dir runs/value-phase2-FRESH --output runs/value-api-benchmark-FRESH
.\.venv\Scripts\python.exe -B -m battlemind.value_api --model-dir runs/value-phase2-FRESH
```

The last command runs until Ctrl+C. In another PowerShell window:

```powershell
$obs = (Get-Content runs/v4-development/v2-vs-gen1-heuristic/decisions.jsonl -First 1 | ConvertFrom-Json).observation
$body = @{snapshots=@($obs)} | ConvertTo-Json -Depth 20 -Compress
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8766/v1/value -ContentType application/json -Body $body
```

Actual output directories were runs/value-phase2-1 (22.62s pipeline time),
runs/value-api-benchmark-1 and runs/value-api-benchmark-2. Each benchmark
report includes the model and script digests. The ML directory includes
the frozen JSON models, source and input digests, partitions and report.
Seven focused tests passed. Starlette's test client emitted one AnyIO
deprecation warning. No battle collection or live policy changes occurred.
