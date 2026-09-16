# Normalization replacement — stopped before transport

2026-09-12. **Fixture repairs passed offline, but live verification remains
incomplete.** The one authorized [replacement specification](ACCEPTANCE-NORMALIZATION-REPLACEMENT.md)
reserved 12 instances, dispatched one original-engine instance, and stopped on
server startup failure. Zero battles, requests, policy decisions or instrumented
acceptance records were produced. There was no retry or second replacement.

The [first failed attempt](ACCEPTANCE-NORMALIZATION-RESULTS.md) remains unchanged:
12 planned/reserved, zero requested scenarios, omitted-EV validation failure.
Thirteen named original source/attempt files matched their before-hashes after
this replacement. Historical unknowns and exclusions remain unchanged.

## What was repaired and verified

All 12 synthetic team definitions now use the project's explicit Gen 1 EV
convention. Every team passed both pinned original and instrumented validators,
both during offline preparation and frozen preflight. Tests reproduce rejection
of every old omitted-EV team and ensure an invalid last fixture cannot be hidden
by the first passing fixture. Every target, seed, move list and protocol sequence
remains unchanged.

Six original-engine offline setup/parse checks passed. They exercised the same
preload, generated actual initial menus, established concealed Wrap/Clamp/fight
conditions, exhausted PP and parsed replacement/undo. Only the subject chose;
the other side never did. These were **zero committed turns, zero terminal
outcomes and zero live-transport assertions**. c0 reproduced the four intended
sampled IDs on these synthetic engine-generated menus in offline tests.

Separately versioned diagnostic cleanup fixes await PSClient's concurrent Future
correctly and allow a bounded complete end-file flush. Tests cover their behavior;
they were not exercised with live battle clients in this run. Production policies,
learner, instrumentation, mechanics, dependencies and eligibility were not edited.

Actual checks:

```powershell
. .\scripts\env.ps1
.\.venv\Scripts\python.exe -B -m pytest -q tests/test_acceptance_scenarios.py tests/test_acceptance_scenarios_replacement.py tests/test_acceptance_preflight.py tests/test_acceptance.py --junitxml=runs/acceptance-normalization-replacement-preparation-1/focused.xml
# 107 passed in 5.75s
.\.venv\Scripts\python.exe -B -m pytest -q -m 'not integration' --junitxml=runs/acceptance-normalization-replacement-preparation-1/offline.xml
# 422 passed, 14 deselected in 16.02s
.\.venv\Scripts\python.exe -B diagnostics/acceptance_scenarios_replacement.py --output runs/acceptance-normalization-scenarios-replacement-1
# Exit 1; single consumed replacement
git diff --check
```

The suite passed fixture, module-resolution, runtime, strict c0/V4/V5 compatibility,
full derived-build validation and ordinary zero-battle instrumented readiness.
Its post-run audit freshly rechecked **4,150 named inputs** plus the derived build.
No full historical archive scan or unrelated battle/training integration ran.

## Exact failure and case coverage

`instances/00-wrap-original/server.log` reports:

```text
Error: Cannot find module 'C:UsersWua02OneDriveDesktopCodexShowdowndiagnosticsacceptance_scenario_setup_v2.cjs'
Require stack:
- internal/preload
Node.js v24.19.0
```

The harness supplies the Windows Path in
`NODE_OPTIONS=f'--require "{SETUP}"'` at
`diagnostics/acceptance_scenarios_replacement.py:340`. The module loader received
that path without separators. The file exists and its bytes passed hashing;
this is a diagnostic preload launch failure, **not an engine normalization or
fixture-legality failure**. Ordinary readiness lacked these scenario-specific
environment options. The offline setup helper loaded the file directly, so it
did not validate this extra command-line parsing layer. Preflight therefore
missed a real operational dependency of the targeted path.

| Case | Planned instances | Dispatched | Probe completed | Passed | Failed startup | Never started / live status |
|---|---:|---:|---:|---:|---:|---|
| Wrap | 2 | 1 original | 0 | 0 | 1 | Instrumented absent; normalization unverified |
| Clamp | 2 | 0 | 0 | 0 | 0 | Both absent; unverified |
| fight | 2 | 0 | 0 | 0 | 0 | Both absent; unverified |
| Struggle | 2 | 0 | 0 | 0 | 0 | Both absent; unverified |
| Stale/rejected | 2 | 0 | 0 | 0 | 0 | Both absent; unverified |
| Replaced/cancelled | 2 | 0 | 0 | 0 | 0 | Both absent; unverified |
| **Total** | **12** | **1** | **0** | **0** | **1** | **11 never started; all six pairs unverified** |

Dispatched/started means a consumed worker slot, not a battle room. `room` is null.
There are no observed raw battle requests, frozen live snapshots, sampled IDs or
probabilities, commands, attempts, accepted/rejected choices, commitment indices
or execution events to report. Instrumented linkage checks, corruption checks
and live policy-isolation assertions were never reached. Their offline tests
remain distinct from live proof. No semantic-ID or command-text normalization
was observed by this replacement. Earlier 24-game coverage (including one Wrap
continuation without semantic rewrite) remains historical evidence only.

## Time, resources, integrity and cleanup

| Phase | Allocation | Recorded duration |
|---|---:|---:|
| Preflight | 80s | 14.802s |
| Collection, stopped at first startup | 140s | 5.049s |
| Post-run audit | 65s | 7.112s |
| Cleanup/accounting phase | 15s | 0.003s |

The ledger reports **27.431s** through closure; the external command stopwatch
reports **27.577s** including process startup/exit. No phase overran or borrowed
an allocation. The preparation's earlier full-scan timing of 54.674s was a
conservative feasibility observation; all hashes were read again during the
replacement, regardless of filesystem cache effects. Read-only diagnosis and
documentation timing is separately retained in preparation closure records,
without reopening or charging stopped ledger phases.

The failed instance lasted 4.299s including server launch/cleanup; Python CPU was
0.03125s and RSS 58,163,200 bytes. Server resource sampling was sparse because
the process exited before readiness (largest observed process RSS 5,910,528 bytes);
this is not a reliable peak estimate. Raw samples are retained. Output contained
102 files / 7,659,704 bytes at read-only closure.

Zero naturally completed battles, cleanup forfeits, caps, timeouts, policy-invalid
actions, rewards or performance games occurred. There was **one Node preload
startup error**. No wrapper warnings were captured because clients never started;
that does not establish live warning compatibility. All owned readiness, failed
server and worker processes stopped. Port 8000 has no listener. Cleanup was
checked again independently using process creation times to avoid PID-reuse
mistakes. No files were served by a viewer.

## Artifacts and hashes

Run: `runs/acceptance-normalization-scenarios-replacement-1`.
Preparation/tests/read-only closure:
`runs/acceptance-normalization-replacement-preparation-1`.
`case-accounting.json`, `report.json`, `verification.json`, worker outputs and the
failed instance's `server.log`/`lifecycle.json` retain the actual failure. Source
copies, `required-inputs.json` and `artifact-hashes.json` freeze the checked scope.

| Artifact | SHA-256 |
|---|---|
| Replacement config | `b127ce354cf7f68e994b52d690e54aa898c01e29b2d1db5038358199d16f3a6a` |
| Replacement specification document | `4673195f924275b5484a727ff1ec4af9dfd2a353c9436df2dcf0b3ce1b3a21d1` |
| Replacement harness | `745852f387e49d8f7291efcca9b5ed4c071013702d463e6d04d6b36bf1829aee` |
| Setup preload, unchanged bytes | `8e1d99c887c9ec7e1de1a2395df8d5aabe118f637018a062dbbe1c5a3d6af168` |
| Offline setup freeze | `76b77aa9a62994807b9eb7a8b4d9d3c6061fd0a85f23fdb2ac2a4e38e5e3e2c6` |
| Run freeze | `9b8ee1ef8fff9ec0bd4aa3c66e9b7046146bb8b5287a350ca71747fe38182246` |
| Consumed replacement ledger | `71c08b19dc3f95a49e51c34229d0859491106d35ea683e6b45f10a1dccfb4a50` |
| Report | `0caeb9f417e8e1a9dbaf41ceab6bb5e5e410e62f774d7a59437b31da23c44665` |

Full artifact paths/hashes, test XML hashes, unchanged-original counts and cleanup
are in `readonly-closure.json`. The pinned c0/V4/V5 and r5 engine hashes are
unchanged from the replacement specification. Generated artifacts remain ignored.
All changes are new diagnostic/config/test/document files; tracked production
diffs are empty. The original untracked scenario files were preserved byte-for-byte.

## Supported conclusion and remaining gap

The EV defect is repaired and all six starting conditions have offline support.
The replacement provides **no additional live normalization or eligibility
evidence**. It cannot justify broadening the currently proposed future eligibility
rule. All requested targeted transport cases remain unverified, and historical
uncertain episodes remain excluded.

One next action would be a separately scoped repair of Windows preload argument
serialization, with a zero-battle test using the **exact** inherited NODE_OPTIONS
environment before any future scenario reservation. That work and another live
allocation are not executed here. No retry, learning, policy change, eligibility
change, commit, push or deployment followed this stop.
