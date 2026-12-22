# Phase 9A.2 | Same search, less simulator startup

[Protocol](PHASE-9A2-PLAN.md) · [9A.1](PHASE-9A1-STATUS.md) · [Aggregate results](phase9a2.json) · [Report code](../diagnostics/reports/sim_speed.py)

## ML · 60% | Keep the decision fixed

Consider the planner deciding whether to use Razor Leaf or Sleep Powder. The observer's snapshot determines the candidate list and plausible opponent replies. Each alternative still gets its own fresh official Gen 1 battle for each sampled world. It uses the same hypothesized sets, synthetic seeds, legal menus and forced replacement handling. The networks still score the resulting observer views. The planner sometimes spends a second simulation step exploring a promising branch. Changing that branch, the ordering of the leaves or even one value could affect a close decision.

[Capture](../diagnostics/sim_speed/capture.py) replayed all 6,471 A decisions from 9A.1 through the original strict checkpoint and decision path. It intercepted only detached engine calls made by the search policy. Those requests contain observer-sampled hypothetical data and local simulation seeds. They remain ignored. The [paired benchmark](../diagnostics/sim_speed/profile.py) compared **2,690 roots and 560 expansion calls**, including all **17,719 returned transitions**, in order. Each returned observer object had to equal the original, including requests, public messages, replacements and terminal scores where present.

[Full parity](../diagnostics/sim_speed/parity.py) exercised the optimized inference path and warm simulation across all eight cells. It reproduced all 6,471 A decisions, 6,603 B decisions and 169 intervention records. Equality covers whole stored policy evaluations, candidate scores, probabilities, seeded draws, selected actions, resolved commands, game records and the original audit receipts apart from timers. This pass took 58.87 s, A p95 16.87 ms. Each fresh live audit used the original eager neural path with a separate detached process and a new player per game. This verifies observed decisions and traces. It cannot establish equivalent behavior on every possible input or matched Showdown outcomes.

## Systems · 40% | What we optimized

In the [original simulator](../scripts/planning-sim.cjs), each root clears pending children, builds a new Battle for every world/action combination and steps both sides through official choices. The [session](../diagnostics/sim_speed/session.py) keeps the Node process loaded across eight blocks. It sends an empty final expansion at each block boundary to destroy leftover siblings. The process retains loaded code, runtime optimizations and its bounded legal-set validation cache. No simulated state or model answer is reused. Play and audit have distinct pipes and only one may be active. Errors close the session. Both processes start inside the first cell and exit inside the last. The room server still starts and stops for every cell. The original engine, worker script, model files and frozen campaign code were untouched.

[Timing instrumentation](../diagnostics/sim_speed/timing.cjs) measured in-process construction, stepping and Node JSON decoding/encoding. A first pass measured 11.38, 10.62 and 0.23 seconds respectively. A second run measured 5.69, 5.43 and 0.14 seconds. Separate runs varied substantially, even with identical inputs. Timers exclude transferring bytes over the pipe. We focused on avoiding repeated process startup and warmup rather than rewriting battle mechanics or switching codecs.

| Same captured requests, order alternated by cell | Fresh per cell | Warm across cells |
|---|---:|---:|
| Process setup and handshake | 3.46 s | 0.42 s |
| Calls, including transport and output comparison | 18.63 s | 15.57 s |
| Total including resets and teardown | 22.35 s | 16.03 s |

The **28.31% reduction** describes a single paired simulator benchmark. It includes interpreter warmup and existing validation cache effects. The screen subtracted twice the 6.33 s saving from 330.27 s to represent separate play and audit streams, giving **39.70 s per block**. This justified the fresh test. Host activity, scheduler variation and unmatched games can move total runtime much more than this saving.

## Live qualification · all seven gates passed

**192/192 games, 20.8648 s per audited 24 games against the unchanged 39.9414 s ceiling.** The separate [qualification](../diagnostics/sim_speed/live.py) used 184.77 of 900 s with zero overrun. Source, ledger, old inventories, dispatch identities and model pins checked. Both play and audit workers handled eight blocks and 3,340 messages each including handshakes and resets. Both exited with code zero. No experiment process or port 8000 listener remained. Sampled CPU 189.44 s and peak summed RSS 1,686.2 MiB vs 1,373.6 MiB previously. Summed RSS can double count shared pages.

| Pack | Rival | Turns | Transitions | A decisions | Trials | Whole seconds |
|---|---|---:|---:|---:|---:|---:|
| dev2 | Tempo | 631 | 1,924 | 733 | 22 | 19.56 |
| dev2 | Pivot | 1,353 | 4,038 | 1,450 | 23 | 35.97 |
| dev2 | Finisher | 542 | 1,621 | 642 | 20 | 16.67 |
| dev2 | Relay | 816 | 2,373 | 921 | 22 | 22.96 |
| transfer | Tempo | 573 | 1,857 | 658 | 22 | 17.20 |
| transfer | Pivot | 628 | 2,118 | 720 | 21 | 18.85 |
| transfer | Finisher | 503 | 1,634 | 591 | 21 | 15.58 |
| transfer | Relay | 742 | 2,080 | 831 | 21 | 20.11 |

All 6,546 A and 6,639 B decisions reproduced. 172 trials (89.58%), 84 challengers (48.84%), 88 keeps and 20 games without an intervention. 154 move and 18 switch proposals, 100% follow-up in both groups. A latency p50/p95/p99 of 1.81/17.95/28.05 ms. Zero invalid actions, unknown commitments, client warnings, caps, crashes, timeouts, cancellations, missing games or exclusions. The randomized pilot finished 109/79/4 W/L/D. The earlier 127/63/2 was also a randomized pilot. No strength conclusion or model selection follows from unmatched outcomes.

Of 166.92 timed cell seconds, 105.56 were runner plus close, 60.80 audit, 0.56 indexing and receipts. The **49.46% lower live average** compared with 9A.1 cannot be attributed to the worker change alone. Preflight also fell from 21.28 s to 11.04 s before the first worker started. That and the repeated in-process measurements point to substantial host variability. The 28.31% paired simulator result is the more defensible optimization claim. A slower host could still miss a multi-hour deadline.

| Future schedule | Raw seconds | Including 20% | Available |
|---|---:|---:|---:|
| 9B | 5,341.40 | 6,409.67 | 12,270 |
| 9C | 3,004.54 | 3,605.44 | 7,170 |

9A.2 clears the feasibility criterion for proposing a **fresh** 9B allocation with this worker lifecycle. Prior holds and ledgers stay closed. Do not train on any pilot or resume prior allocations. 9C still requires the separate 9B learning gate. No training, selection, promotion or follow-up games ran. The inherited TorchScript path still carries the Python 3.14 support warning.

## Verification

[Public JSON](phase9a2.json) contains per-cell measurements and exact plan, ledger, profile, parity, report and inventory hashes. The retained paths are runs/sim-capture-9a2-1, runs/sim-profile-9a2-1, runs/sim-parity-9a2-1 and runs/sim-speed-9a2-1 (ledger.json, 9a/report.json, 9a/workers.json and 9a/panel). Local checks require these ignored artifacts and the historical working tree. Use the [pinned environment](PHASE-9A-REPRODUCIBILITY.md). Aggregate mode only requires NumPy.

Historical commands, consumed once. **Do not rerun collection.**

```powershell
.\.venv\Scripts\python.exe -B -u -m diagnostics.sim_speed.capture
node diagnostics/sim_speed/timing.cjs | Tee-Object -FilePath runs/sim-capture-9a2-1/timing.json
.\.venv\Scripts\python.exe -B -u -m diagnostics.sim_speed.profile
.\.venv\Scripts\python.exe -B -u -m diagnostics.sim_speed.parity
.\.venv\Scripts\python.exe -B -u -m diagnostics.sim_speed.live qualify
.\.venv\Scripts\python.exe -B -m diagnostics.reports.sim_speed --export
```

Read-only commands. 23 pre-dispatch checks passed. Final focused suite 52 passed with two inherited TorchScript warnings, zero additional battles.

```powershell
.\.venv\Scripts\python.exe -B -m diagnostics.reports.sim_speed
.\.venv\Scripts\python.exe -B -m diagnostics.reports.sim_speed --verify-local
.\.venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider tests/test_sim_speed.py tests/test_sim_speed_report.py tests/test_throughput.py tests/test_throughput_results.py tests/test_counterplay.py tests/test_counterplay_live_path.py tests/test_counterplay_results.py --tb=short
```
