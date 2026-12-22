# Phase 9A | Timing, evidence and reproduction

[Decision and results](PHASE-8F-9C-STATUS.md) · [Predeclared design](PHASE-8F-9C-PLAN.md) · [Public summary](counterplay/summary.json) · [Public block totals](counterplay/blocks.json) · [Hashes](counterplay/hashes.json)

## Budget accounting

The [single-use supervisor](../diagnostics/counterplay/budget.py) reserved all phases before 8F. Each phase includes startup, checks, collection, analysis, worker shutdown and ledger closure. The last 30 seconds are for shutdown. Each live phase additionally reserves 120 s for 9A reporting or 300 s for 9B and 9C reporting. The 150 s cell and 75 s game start guards operate **inside** collection time. Training, selection and the final panel never ran. Unused reservations remain locked by the top-level `held` state.

| Phase | Requested / reserved | Elapsed / reserved seconds | Sampled CPU seconds | Peak process-tree RSS |
|---|---:|---:|---:|---:|
| 8F | 0 / 0 | 67.73 / 600 | 46.20 | 559.5 MiB |
| 9A | 192 / 192 | 374.60 / 900 | 337.69 | 1,294.8 MiB |
| 9B | 0 / 6,144 | 0 / 12,600 | — | — |
| 9C | 0 / 3,456 | 0 / 7,500 | — | — |
| Total | 192 / 9,792 | 442.33 / 21,600 | 383.89 | — |

The ledger uses monotonic wall time. CPU is sampled at roughly one-second intervals and can miss short-lived subprocesses. Summed RSS can double count shared pages. The campaign folder contains 892 files and 251,645,366 bytes. Post-stop read-only diagnostics, release generation and software tests were separate engineering work. They collected zero games. No live phase overran.

### Why did 8F pass while 9A stopped?

8F projected **16,237 s** from 8E's 471.75 s for 384 games, allowing 25% headroom and 1,200 s overhead. This was a historical estimate using a different mix of work. 9A provided a direct measurement on this host. Mean time for its eight complete 24-game cells was **43.2106 s**. For each future phase, multiply that mean by its number of cells and by 1.20. Compare the result with that phase's limit, less reporting and shutdown.

| Phase | Cells | Raw forecast | With margin | Available | Difference |
|---|---:|---:|---:|---:|---:|
| 9B | 256 | 11,061.91 s | 13,274.30 s | 12,270 s | 1,004.30 s over |
| 9C | 144 | 6,222.33 s | 7,466.79 s | 7,170 s | 296.79 s over |

The tighter bound is `12,270 / (256 × 1.20) = 39.9414 s`. That allows 319.53 s across the pilot cells. Actual cell time was 345.68 s, so the gap was **26.15 s, or 7.57%**. Even the other seven cells averaged 41.13 s when the slowest is left out as a sensitivity check. All eight count for the decision. Raw forecasts fit without the agreed headroom. These projections do not prove that either phase would time out. Using the faster tactical arm for one third of 9C could reduce its cost. We kept the original projection and did not transfer unused time across phases.

| Pack | Rival | Opportunities | Played challenger | W/L/D | Runner + close (s) | Audit (s) | Entire cell (s) |
|---|---|---:|---:|---:|---:|---:|---:|
| dev2 | Tempo | 22 | 9 | 11/12/1 | 42.82 | 14.85 | 57.78 |
| dev2 | Pivot | 23 | 11 | 11/13/0 | 33.45 | 19.32 | 52.90 |
| dev2 | Finisher | 22 | 8 | 19/5/0 | 23.18 | 11.32 | 34.59 |
| dev2 | Relay | 22 | 8 | 16/8/0 | 29.99 | 18.10 | 48.24 |
| transfer | Tempo | 20 | 12 | 16/8/0 | 23.75 | 12.32 | 36.16 |
| transfer | Pivot | 21 | 10 | 18/6/0 | 29.96 | 16.73 | 46.82 |
| transfer | Finisher | 23 | 11 | 18/6/0 | 22.77 | 11.40 | 34.25 |
| transfer | Relay | 20 | 11 | 10/14/0 | 23.18 | 11.66 | 34.93 |

The runner and cleanup used 229.10 s. Verification and indexing used 115.69 s. Receipts and hashing within cells used another 0.89 s. The remaining 28.92 s outside cells includes 18.49 s preflight, inter-cell checks, reporting and supervisor closure. Scores in this table describe a mixture of randomized decisions and unmodified games against familiar rivals. No arm selection used them.

## Slowdown investigation

We matched all eight 8E control cells to the same pack and opponent in 9A. These are separate games and host conditions. Compare runner counters recorded with identical definitions, excluding the extra 8E shadow passes.

| Measurement | 8E control | 9A |
|---|---:|---:|
| Games | 192 | 192 |
| Turns | 5,493 | 5,211 |
| Player A decisions | 6,232 | 5,944 |
| Detached transitions | 16,010 | 15,507 |
| Internal runner wall | 121.30 s | 215.37 s |
| Match wall inside runner | 85.80 s | 148.54 s |
| A inference inside matches | 44.32 s | 76.39 s |
| Python CPU inside runner | 58.64 s | 95.25 s |
| Server CPU last samples, summed | 31.20 s | 53.70 s |
| Mean direct / light / broad / deep decision (ms) | 1.46 / 12.14 / 14.87 / 28.80 | 2.46 / 21.32 / 27.72 / 50.78 |

The counters overlap. Do not add them. The first runner spent 22.36 s outside match timers versus roughly 6.2–6.5 s in the rest. This includes process lifecycle work. A system CPU snapshot during the second cell read 82% utilization. Slower direct decisions, higher server CPU and higher Python CPU despite fewer turns are consistent with host contention. We lack a controlled idle-machine comparison. A cold launch, filesystem delays, scheduling and code overhead cannot be separated exactly.

Two bounded **offline** diagnostics used this campaign's original observer journals after closure.

- [Assignment timing](../diagnostics/reports/counterplay_cost.py) reconstructed all frozen teacher outputs and reproduced 5,944 intervention decisions. Wrapper time alone totaled .786 s in a 7.87 s diagnostic, with p95 3.46 ms on actual triggers. This excludes calculating the teacher, I/O and the live transport.
- [End-to-end policy replay](../diagnostics/reports/counterplay_profile.py) reproduced the complete records and legal commands on all 5,944 observations, including 173 assignments. One detached official simulation worker processed 15,507 transitions. The diagnostic took 74.26 s including setup, 62.64 s inside policy calls. Engine round trips used 21.67 s, opponent forecasts 11.06 s, action priors 10.17 s and first/continuation leaf evaluation 5.68 s. Timers are exclusive and include blocking. These measurements explain where to look, without replacing live costs.

196 of 5,944 decision snapshots repeated after omitting request ID. Their total live policy time was 4.76 s. Among 4,579 ordinary prior inputs, 287 repeated. Of 2,409 reply inputs, 211 repeated. Reusing results across campaigns, players or the independent verification pass would compromise the audit. Caching sampled choices would also interfere with assignment. No such reuse was implemented.

A useful next engineering test would be to profile the detached worker's per-branch [construction](../scripts/planning-sim.cjs) and repeated inference on the same fixed sample under controlled CPU load. An optimization should reproduce every decision, proposal, probability, simulated transition and command with both audits still enabled. Saving the required 26.15 s would take about 17% off a hypothetical two passes of 76.39 s each if other costs were fixed. This is a target, not measured savings. A new live qualification needs its own budget and cannot reopen this ledger.

## Integrity and handoff

- One sequential process, original Gen 1 OU on `127.0.0.1:8000`. Python 3.14.3, NumPy 2.5.2, PyTorch 2.10.0+cpu with one thread, poke-env 0.16.1, Node 24.19.0, Showdown `2f5b273925862ac242b419086c1e7a8868b51da1`. The [collector](../diagnostics/counterplay/collect.py) used 60 s and 300 turns per game, 600 s per cell and up to 15 detached transitions and 2 s per decision. Live p50/p95/p99 were 3.95/42.97/63.99 ms.
- The 8F freeze covered 126 files. The 9A entry covered 147, pinning the live driver, all three schedules and reserved rosters before collection. Its freeze also records 206 project inputs. The validator checked 80 distinct lineups. The 16 new ones recombine existing EV sets using seed 9393 without Wrap or Clamp and share at most four species with each prior lineup. These are new combinations of known sets, not independent evidence about unseen species. No 9C game ran.
- [Runner scope](../diagnostics/counterplay/player.py) registers names only in a dedicated process. The assignment RNG belongs to a new instance for each game. A draw for the proposal precedes the decision draw even when only one candidate qualifies. The schedule uses seeds 910000 through 910007 and the runner's per-game, per-side hash. Showdown randomness is uncontrolled.
- The [evidence audit](../diagnostics/counterplay/evidence.py) rechecked separate journals, request IDs, snapshots, commands, selection probabilities, verified engine sequence, terminal evidence and complete schedules. All 5,944 A and 6,073 B decisions reproduced. Each side appeared 96 times for A. There were zero invalid actions, warnings, unknown commitments, clause quarantines, caps, crashes, cancellations, timeouts or missing games. The campaign compared identities against 11,544 earlier entries and additional older run/engine indexes. No collisions. All servers closed, and no experiment worker or port 8000 listener remained. Historical V6 and terminal-v2 status remain incomplete.
- A preflight test caught a duplicate keyword in the proposal serializer. Replacing the duplicate constructor argument with a dictionary override fixed it before launch. A retained 24-game cell reproduced 742 A decisions and 24 verified original terminals. Its hypothetical assignments supplied no new results. The initial offline suite passed 908 tests. The final suite passed 918 including 27 focused tests. One 4B provenance check skipped, 14 integrations deselected, one Starlette deprecation warning. No extra live test games.

### Artifacts

Raw data stays ignored under `runs/counterplay-9-1`. Each phase has an entry, worker log and report. `9a/panel` holds the schedule, requests, eight audited cells, game index and 883-file inventory. The two timing checks live separately in `runs/counterplay-9-review-1/overhead.json` and `runs/counterplay-9-profile-1/profile.json`. The portable summary includes timings and their hashes. Source alone cannot restore private journals or old weights.

| Artifact | SHA-256 |
|---|---|
| Frozen [plan](PHASE-8F-9C-PLAN.md) | `21ff527befe076f0fe607340dd28a6d9414c62035103f042714bc56cc28c0980` |
| `ledger.json` | `08a53c369a201e51ce99cbf71732f8d89c62d1881cf7fec05f5d65264a98a39d` |
| `8f/report.json` | `f14c95f6299b6c3f3e77159e0863e6c590a094d14836d379e179c34b9f02eb0e` |
| `9a/report.json` | `7a45c5b76f54f62f12f5aa572949552b29e582b1e90f6797bfa8b8e158e12fb3` |
| `9a/panel/freeze.json` | `7dad6e30453cdd2fc2956b73f1533a2f793a13197798e2d00551603711d2f502` |
| `9a/panel/hashes.json` | `87d92a38a81899ae1a608631dea051e3db5803f4ca12f34c8eff5ebb92b90d88` |
| [Public hashes](counterplay/hashes.json) | `9e19c73a5ffb2730dbfbf67b4872c224a9e555f81b9e4d01425d9262fdc6351a` |

### Reproduction

Run from the project root. The first report needs only NumPy and the public aggregates. The remaining commands use retained dependencies and local inputs. The public `pairs` arrays are ordered by the scheduler's six unordered team pairs. The seven columns are keeps, takes, keep points, take points, sum of keep forecasts, sum of take forecasts and switch proposals. There are four starts per row. W/L/D also includes no-trigger games.

```powershell
. .\scripts\env.ps1
$env:PYTHONPATH=".local/event-deps;.local/value-api;.local/value-deps"
$env:PYTHONUTF8='1'
$env:OMP_NUM_THREADS='1'
$env:OPENBLAS_NUM_THREADS='1'
.\.venv\Scripts\python.exe -B -m diagnostics.reports.counterplay
.\.venv\Scripts\python.exe -B -m diagnostics.reports.counterplay --verify-local
.\.venv\Scripts\python.exe -B -m diagnostics.reports.counterplay_support
.\.venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider tests/test_counterplay.py tests/test_counterplay_live_path.py tests/test_counterplay_results.py --tb=short -rs
.\.venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider -m "not integration" --tb=short -rs
```

Historical invocations below document the single-use operations. **Do not rerun these paths.** The release check above reads and verifies existing evidence.

```powershell
.\.venv\Scripts\python.exe -B -m diagnostics.counterplay.budget 8f
.\.venv\Scripts\python.exe -B -m diagnostics.counterplay.budget 9a
.\.venv\Scripts\python.exe -B -m diagnostics.reports.counterplay_cost --output runs/counterplay-9-review-1
.\.venv\Scripts\python.exe -B -u -m diagnostics.reports.counterplay_profile --output runs/counterplay-9-profile-1
.\.venv\Scripts\python.exe -B -u -m diagnostics.reports.counterplay_export --export
.\.venv\Scripts\python.exe -B -m diagnostics.reports.counterplay_chart docs/counterplay/pilot.svg
```
