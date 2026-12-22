# 9B.1 | Startup qualification passed, learning study prepared

The [closed experiment](PHASE-9B-STATUS.md) remains a 768-game interrupted
fit partition. Its failure review and public counts reproduced from the
original records. This phase used **zero battles and zero learner updates**.
The [next experiment](PHASE-9B1-EXPERIMENT.md) has no ledger or output yet.

## ML · 60% | Keep the question testable

The question is whether state can predict when to take a challenger to
7D's action. A model that beats “always keep” might just prefer every
challenger. The gate also requires beating “always take” and a simple
correction threshold. An offline, balanced example verifies the difference.
When half the states reward each action, a perfect conditional rule gains
0.5 score units over each constant. When every state rewards the challenger,
that same rule still beats keep but fails against take. These checks measure
the estimator, with no inference about actual strength.

Read-only preparation reproduced the frozen schedule across all 256 cells,
checked 183 source and evidence entries, confirmed the model inputs and
reviewed all roster fixtures. The new [study launcher](../diagnostics/readiness9b/study.py)
checks the digest of the failed panel, extracts only run-hash-plus-index
and engine identities for exclusion, and checks them against 12,120 older
games. None of those 12,888 identities may recur. The 709 potentially usable
decisions from the failed study never enter training. The schedules still
use the same policy seeds, so repeated decisions and familiar teams remain
possible. Simulator randomness is independent of those seeds.

Keep the same 3,072 fit, 768 selection, 1,536 test and 768 exploratory
allocations. The full experiment still requires authorization. The model
and its held-out benefit remain untested.

## Systems · 40% | What changed

Showdown prints its listener message immediately after calling listen in
`server/sockets.ts`. It schedules the challenge separately in `server/users.ts`.
The prior client could exhaust a five-second health check while most of
the 20-second startup allowance remained. The previous log cannot separate
open, challenge and close. The [new lifecycle](../diagnostics/readiness9b/server.py)
applies one absolute deadline across launch, ownership and both WebSocket
checks. It verifies the actual challenge format, forbids redirects and
proxies and requires clean closure. It preserves the pinned engine, PID
and bind checks, and the process-tree teardown. It never retries.

The study checks the runner's recorded error before checking the number
of dispatched games. Stage timings and errors go to each cell's
`startup.json`. Confirmation and a live process are prerequisites for
dispatch. The existing global supervisor and per-game limits remain.
No changes to gameplay, the frozen runner, dependencies or older ledgers.

### Observed zero-battle results

The [probe plan](PHASE-9B1-READINESS.md) ran once. All **48/48** fresh
processes passed **96/96** handshakes and cleanup on 127.0.0.1 port 8000.
Elapsed 82.40 of 180 s. Mean startup 1.645 s, nearest-rank p95 1.753 s,
maximum 1.942 s excluding cleanup. Median listener wait 279 ms, first
challenge 1,292 ms, second challenge 4.8 ms and cleanup 43 ms. No remaining
experiment processes or listener. No startup ran over five seconds. The
original stall did not recur. A controlled clock test exercises a six-second
challenge and separate hanging operations verify genuine deadline failures.
This series cannot establish long-run reliability with active battles.

The old prefix used about 20.34 seconds per audited cell. At that pace
256 cells would take about 87 minutes before additional overhead, or
104 minutes with 20% headroom. This extrapolates from early fit games
only. The 210-minute cap includes preflight, fit, audit and closure.

[Public stage times and hashes](phase9b1.json) omit process identifiers
and message bodies. Local evidence includes `runs/readiness-9b1-1/ledger.json`
(SHA-256 `61afb1e131ffe2e4eb40ef49346d4e334a94ee46d27b23ee5c615777f11b0232`)
and `start000` through `start047` with startup traces and server logs.
Local preparation requires the ignored runtime, models and frozen sources,
including pre-existing workspace files covered by historical hashes.

### Verification commands

The consumed command was `python -B -u -m diagnostics.readiness9b.probe`.
The separate study command ending in `run` has **not** been executed.
Read-only checks and [offline tests](../tests/test_readiness9b.py) follow.
66 passed with two existing PyTorch warnings about TorchScript on Python 3.14.

```powershell
. .\scripts\env.ps1
$env:PYTHONPATH=".local/event-deps;.local/value-api;.local/value-deps"
$env:PYTHONUTF8='1'
$env:OMP_NUM_THREADS='1'
$env:OPENBLAS_NUM_THREADS='1'
.\.venv\Scripts\python.exe -B -u -m diagnostics.reports.strategy --verify-local
.\.venv\Scripts\python.exe -B -u -m diagnostics.readiness9b.study prepare
.\.venv\Scripts\python.exe -B -u -m pytest -q tests/test_readiness9b.py tests/test_strategy.py tests/test_counterplay.py tests/test_counterplay_live_path.py tests/test_counterplay_results.py tests/test_sim_speed.py tests/test_sim_speed_report.py tests/test_throughput.py
```
