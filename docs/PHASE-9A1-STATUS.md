# Phase 9A.1 | Can we run the same policy faster?

[Qualification plan](PHASE-9A1-PLAN.md) · [Original pilot](PHASE-8F-9C-STATUS.md) · [Aggregate data](phase9a1.json) · [Read-only report](../diagnostics/reports/throughput.py)

## ML · 60% | What stayed identical

Consider a decision where the planner prefers Razor Leaf and proposes Sleep Powder. Faster inference must reproduce both preferences, all alternative scores, the sampled worlds' contribution to the trace, the seeded proposal and coin, and the command for the current request. A matching winner would prove none of these. The audit re-runs the observer policy from snapshots, checks the complete stored evaluation, resolves the command, checks separate journals and engine commitments, and validates outcomes. Only the recorded traces are compared. The official engine does not promise matched trajectories across campaigns.

[Inference scope](../diagnostics/throughput/fast.py) scripts and freezes the three strictly loaded action networks in memory on the pinned CPU stack. Numerical optimizations are disabled. It keeps legality and finite-logit checks. Both stages needing the same legal menu or public history tokens reuse that immutable result by snapshot object identity. Equal but distinct observations recompute. Public species types and type comparisons have bounded lookup caches. Neither decision outputs nor assignment draws are cached. Every new live audit uses the original eager actor and original feature functions in a separate replay pass with its own detached simulator. The live policy receives no journal, hidden state or outcome.

**Portability limit.** PyTorch 2.10 CPU warned during tests that TorchScript scripting is unsupported on Python 3.14. Exact reproduction here is evidence for this pinned configuration only. Keep this path opt-in. An upgrade or different inference backend requires another parity test. Model weights, training code and production defaults are unchanged.

### Paired offline timing

The prior [instrumented replay](PHASE-9A-REPRODUCIBILITY.md) attributed 21.67 of 62.64 policy seconds to detached simulation, 11.06 to replies and 10.17 to the action prior. A new first-cell Python profile also found 63 JSONL reads costing about 2.46 s cumulatively. Instrumentation changes runtime. Do not sum nested profile times.

The [paired benchmark](../diagnostics/throughput/profile.py) took 214.40 s including checks. Each implementation replayed the original 5,944 A decisions, 6,073 B choices and 173 randomized assignments, matching all receipts except their timers, all game records and commands. Every block used a new detached process per pass. Base ran first on even blocks, optimized first on odd blocks. Nothing forced cold caches.

| Same eight blocks | Original | Optimized | Reduction | Faster blocks |
|---|---:|---:|---:|---:|
| A policy calls | 69.67 s | 67.54 s | 3.06% | 5/8 |
| A decision p95 | 38.50 ms | 37.56 ms | 2.43% | pooled |
| Entire audit including A | 112.15 s | 97.50 s | 13.06% | 8/8 |

The larger saving came outside policy calls. In a closed cell, five readers can share one decoded decision file. Each read still compares the bytes. Consumers are read-only and separate attempt journals are independently decoded. No audit is skipped. The paired benchmark combines optimizations and cannot isolate the contribution of any single change. The 41.11 s historical projection in the profiling file assumes both passes get faster and omits new setup and server changes. It is not a qualification result.

## Systems · 40% | Live path

An unused loopback port took 2.06 s to refuse one Windows TCP probe. The [local server](../diagnostics/throughput/server.py) checks for an existing listener, launches the same reviewed command, waits for the exact process and loopback address and performs the normal handshake. A fresh server still closes after every block. Startup, audit and indexing all count. On this host, preflight checked 11,736 previous identities. The [supervisor](../diagnostics/throughput/live.py) used its own ledger, source freeze and output, with no ability to advance the old ledger.

### Live result · held on projected 9B time

192/192 fresh games finished. Original eager replay reproduced all 6,471 optimized A decisions. All 6,603 rival decisions also passed. All 13,074 choices were commitment verified. Zero mismatches, unknowns, invalid actions, warnings, caps, failures, timeouts, cancellations or missing games. 169 triggers (88.02%), 82 challengers (48.52%), 87 keeps, 20 switch and 149 move proposals. Both assignment arms had 100% verified follow-up. No-hit games numbered 23. A recorded 127 wins, 63 losses and 2 draws across this restricted randomized schedule. No learning or strength comparison.

| Pack | Rival | Turns | Detached transitions | Run + close (s) | Audit (s) | Whole cell (s) |
|---|---|---:|---:|---:|---:|---:|
| dev2 | Tempo | 622 | 1,809 | 24.91 | 13.00 | 38.01 |
| dev2 | Pivot | 882 | 2,898 | 30.76 | 17.62 | 48.52 |
| dev2 | Finisher | 549 | 1,529 | 21.19 | 11.77 | 33.05 |
| dev2 | Relay | 1,009 | 2,571 | 31.06 | 22.66 | 53.87 |
| transfer | Tempo | 538 | 1,712 | 21.64 | 11.94 | 33.67 |
| transfer | Pivot | 733 | 2,518 | 28.25 | 15.83 | 44.23 |
| transfer | Finisher | 477 | 1,738 | 20.78 | 10.42 | 31.29 |
| transfer | Relay | 928 | 2,944 | 30.29 | 17.22 | 47.64 |

The eight blocks took 330.27 s including 208.88 s runner and close, 120.47 s audit and 0.92 s receipts and indexing. Whole run 362.69/900 s, zero overrun, sampled process tree CPU 354.55 s, peak summed RSS 1,373.6 MiB (shared pages may count twice). Listener and worker checks were clear after closure. A latency p50/p95/p99 was 3.42/41.23/62.40 ms. All original integrity, frequency, assignment, follow-up, diversity and latency gates passed.

The mean fell from 43.21 to **41.2842 s**, 4.46% lower. The 39.9414 s target still requires **3.25%** less time, 10.74 s over the eight blocks. With the original 20% headroom, 9B projects to 12,682.51 s against 12,270 available. 9C alone projects to 7,133.91 against 7,170. Both remain locked. There was no budget overrun and no model was trained.

### What limited the speedup?

The new games had 5,738 turns versus 5,211 and 17,719 transitions versus 15,507. Grouping A journal policy_ns by policy_evaluation.budget gives the following per-call means.

| Route | Old calls | New calls | Old ms | New ms |
|---|---:|---:|---:|---:|
| Direct | 3,535 | 3,781 | 2.460 | 2.149 |
| Light | 916 | 899 | 21.319 | 21.211 |
| Broad | 1,199 | 1,496 | 27.721 | 27.056 |
| Deep | 294 | 295 | 50.778 | 50.414 |

Total A inference rose from 76.39 to 82.54 s despite lower means on each route. Applying new means to old counts gives 74.29 s as a sensitivity check only. Runner time outside matches fell from 80.56 to 46.65 s. The original first cell was unusually slow. Removing the first cell from both schedules gives 41.13 vs 41.75 s. All cells count. Host load, game length, sampled state difficulty and startup variance prevent causal claims from the two live averages.

The best next target is the detached simulator. Measure construction, stepping and serialization separately on retained broad-search requests and check observer outputs and continuations exactly before considering any implementation change. No evidence here calls for a CPU purchase or changing what the planner sees.

### Reproduction and tests

Use the environment from [9A reproduction](PHASE-9A-REPRODUCIBILITY.md). The portable report requires NumPy. Local verification requires the original ignored runs and dependencies. Source hashes include historical working-tree inputs, so a clean clone alone cannot recreate the private audit. [Aggregate JSON](phase9a1.json) includes SHA-256 for the plan, paired profile, ledger, report and inventory. The original ledger remains held. Historical commands for the consumed outputs, **do not repeat**:

```powershell
.\.venv\Scripts\python.exe -B -u -m diagnostics.throughput.profile --output runs/throughput-profile-1
.\.venv\Scripts\python.exe -B -u -m diagnostics.throughput.live qualify
.\.venv\Scripts\python.exe -B -m diagnostics.reports.throughput --export
```

Read-only checks:

```powershell
.\.venv\Scripts\python.exe -B -m diagnostics.reports.throughput
.\.venv\Scripts\python.exe -B -m diagnostics.reports.throughput --verify-local
.\.venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider tests/test_throughput.py tests/test_throughput_results.py tests/test_counterplay.py tests/test_counterplay_live_path.py tests/test_counterplay_results.py --tb=short
```

25 pre-dispatch checks passed. A later source-only test fixture incorrectly placed its stand-in outside the repository and failed the relative-path constraint. Using an in-tree test input fixed that test. Final focused suite 38 passed with two TorchScript deprecation warnings. No additional battles. The ledger, worker log, report and eight raw cells live under runs/throughput-9a1-1. The paired measurements live under runs/throughput-profile-1.
