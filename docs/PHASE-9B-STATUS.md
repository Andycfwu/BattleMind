# Phase 9B | Stopped before model fitting

The [new allocation](PHASE-9B-PLAN.md) closed after 32 complete cells.
**768 of 6,144 games dispatched, all 768 audited.** Cell 032 stopped at
server startup. The 5,376 unstarted slots are closed. No retries, new
checkpoint, threshold selection, test estimate, promotion or Phase 9C.

## ML · 60% | What the data establish

The randomized player kept 7D's choice 337 times and took the challenger
374 times. It never encountered a qualifying disagreement in 57 games.
There were 133 switch challengers and 578 move challengers. The two
uncertain-commitment games contained 23 and 5 unknown labels respectively.
Both had a trial. Keeping those exclusions leaves 336 usable keep and
373 usable take observations. The terminals themselves passed audit.

| Rival | Scheduled here | Keep | Take | No hit | Usable trial |
|---|---:|---:|---:|---:|---:|
| Tempo | 192 | 88 | 97 | 7 | 185 |
| Pivot | 192 | 84 | 102 | 6 | 184 |
| Finisher | 192 | 79 | 88 | 25 | 167 |
| Relay | 192 | 86 | 87 | 19 | 173 |
| Total | 768 | 337 | 374 | 57 | 709 |

Only the first two of eight fit cycles ran. Each covered four fit packs,
four rivals, six pairs per pack and all four side/assignment combinations.
The randomized collector recorded 476 wins, 284 losses and eight draws.
These are descriptive outcomes of exploratory play. They cannot measure
improvement over search. Fitting requires all 3,072 fit slots plus 768
selection slots before the 1,536 test games begin. The separate 768-game
outside-shortlist probe also never began. No learned strategy was evaluated.

## Systems · 40% | Why it stopped

The [standalone supervisor](../diagnostics/strategy/live.py) checked the passed
9A.2 evidence and the [collector](../diagnostics/counterplay/collect.py)
screened 12,120 prior identities. Preflight took 14.51 s. In
`runs/strategy-9b-1/9b/panel/cell032`, `server.log` records the listener
on 127.0.0.1 port 8000. The only event in `events.jsonl` is a run-level
`TimeoutError`. All 24 battle rows say `not_started`, decisions are empty
and the dispatch log ends at cell031, match 23. The per-cell summary uses
“requested” for 24 planned slots. The supervisor counts actual dispatches.

The [startup context](../diagnostics/throughput/server.py) verifies the
listener PID and awaits the [WebSocket check](../src/battlemind/environment.py)
inside a 20 s guard. That check allows 3 s to open and 5 s total to obtain a
Showdown challenge and exit. The [runner](../src/battlemind/runner.py) records
the server PID only after context entry and runs another check before play.
The failed cell ran for 8.06 s with zero sampled server RSS and no server
CPU sample. The time between the run manifest and server log last writes
was 2.52 s vs a median 0.27 s for the prior cells, followed by 5.54 s to
the event log write. These file times are clues only. The evidence strongly
suggests an initial health-check timeout. It cannot identify the stalled
operation or establish a CPU, network or engine cause.

The runner catches the error and writes the unstarted rows. The collector
then expects another 24 dispatches. The resulting dispatch-count exception
in `9b/worker.log` is secondary. The prefix itself is ordered and complete.
Before another allocation, add stage-specific timing and exception context
around startup, check run errors before asserting dispatch completeness,
and test the exact loopback handshake and cleanup without collecting games.
Keep ownership checks, bounded timeouts and no retries.

The ledger charged 687.46 of 12,600 seconds including failure cleanup.
The completed cells spent 417.33 s running and closing and 233.57 s
auditing. Sampled CPU was 690.59 s and peak summed RSS 1,940 MiB.
The panel used 1,389,745,203 bytes. The two players accounted for
28,660 and 29,068 decisions. All 18 warnings were recognized annotations.
Zero invalid actions, caps, clause quarantines, match timeouts, crashes,
cancellations or missing dispatch outcomes. One campaign-level startup
failure. Cleanup passed and no experiment process or port 8000 listener
remained on inspection.

## Reproduction

Local evidence under `runs/strategy-9b-1` includes `ledger.json`,
`9b/entry.json`, `9b/worker.log`, `9b/panel/freeze.json`,
`9b/panel/requests.jsonl` and 32 cell receipts. The [public counts](phase9b.json)
include the hashes. The campaign stopped before its final inventory,
report and worker exit receipt. The post-stop panel digest records the
retained bytes at review time only. The [read-only review](../diagnostics/reports/strategy.py)
reconciles the ledger and schedule, rebuilds labels, validates terminal
and role evidence, checks prior disjointness and verifies the seeded draws.
Local verification needs the original ignored inputs and working tree,
including pre-existing uncommitted files in the source manifest.

The consumed command was `python -B -u -m diagnostics.strategy.live run`.
Do not rerun. Offline verification passed, including all 45 focused tests.

```powershell
. .\scripts\env.ps1
$env:PYTHONPATH=".local/event-deps;.local/value-api;.local/value-deps"
$env:PYTHONUTF8='1'
$env:OMP_NUM_THREADS='1'
$env:OPENBLAS_NUM_THREADS='1'
.\.venv\Scripts\python.exe -B -m diagnostics.reports.strategy
.\.venv\Scripts\python.exe -B -m diagnostics.reports.strategy --verify-local
.\.venv\Scripts\python.exe -B -m pytest -q tests/test_strategy.py tests/test_counterplay.py tests/test_counterplay_live_path.py tests/test_counterplay_results.py tests/test_sim_speed.py tests/test_sim_speed_report.py
```
