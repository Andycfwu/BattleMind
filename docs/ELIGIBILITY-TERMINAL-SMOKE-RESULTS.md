# Terminal-v2 lifecycle smoke — stopped in preflight

2026-09-19. **Incomplete: zero servers started, zero games/scenarios requested,
zero experiment optimizer updates.** The one authorized attempt stopped before
startup because mandatory preflight left less than the existing 35-second
startup/cleanup reservation. No repair, retry, resumed allocation or full
comparison was executed. This is a preparation-budget failure, not evidence
against terminal-v2 or either eligibility rule.

[Predeclared specification](ELIGIBILITY-TERMINAL-SMOKE.md) ·
[Configuration](../configs/eligibility-terminal-smoke.json) ·
[Dependency manifest](../configs/eligibility-terminal-smoke-inputs.json) ·
[Prior terminal repair](TERMINAL-VALIDATION-REPAIR.md).

## What ran and where it stopped

The single-use directory is `runs/eligibility-terminal-smoke-1`. Actual command:

```powershell
. .\scripts\env.ps1
.\.venv\Scripts\python.exe -B diagnostics/eligibility_smoke.py --output runs/eligibility-terminal-smoke-1
```

Its first worker ran the focused offline command below, with no live substitutes
allowed to start a server, play a match or invoke the optimizer:

```powershell
.\.venv\Scripts\python.exe -B -m pytest -q tests/test_eligibility_smoke.py tests/test_terminal_evidence.py tests/test_eligibility_startup.py -m 'not integration' --junitxml=runs/eligibility-terminal-smoke-1/offline.xml
```

**81 passed in 4.73s.** Tests exercise real smoke phase orchestration through
selection/final/report/close using controlled collection/update substitutes,
explicit side-swapped selection indices, checkpoint save/load, failure stops,
zero-request reporting, immutable stopped ledgers and the historical terminal
regressions. AST specialization confirms the original collection behavior when
the new context is absent. Synthetic test checkpoint writes are not experiment
updates. No integration suite or additional test games ran.

Preflight passed its required-input hash inventory, strict original c0/c6 and
V4/V5 checks, original runtime/engine checks, validation of all four ordinary
teams plus the explicit-EV fixture, matching derived-engine validation, recording
build/dependency verification, module resolution and entry-script syntax check.
These checks precede the recorded failing line. Then
`diagnostics/acceptance_readiness.py:106` raised:

```text
ValueError: Insufficient startup/cleanup reservation
```

The 90s phase withholds 3s for supervision/accounting. After approximately 57s
of preparation, about 30s of worker time remained, below the preserved 35s
startup guard. The retained earlier preflight took 35.37s; that estimate did not
adequately predict this preparation cost. No per-operation timing trace exists
to attribute the difference solely to hashing, filesystem or validation work.
The guard correctly prevented startup. The phase did not overrun its deadline.

Neither normal nor preloaded startup was attempted. The offline first-request
construction check, live clause fixture, source-freeze completion and collection
were never reached. The fixture's team legality passed; its intended starting
state and live terminal ordering remain unverified by this attempt.

## Accounting

| Phase | Planned | Reserved/requested/completed | Never requested | Actual seconds |
|---|---:|---:|---:|---:|
| Focused tests | 0 | 0 / 0 / 0 | 0 | 6.391075 |
| Preflight | 0 | 0 / 0 / 0 | 0 | 57.064286 |
| Training, 12 per arm | 24 | 0 / 0 / 0 | 24 | not started |
| Selection, 4 per arm | 8 | 0 / 0 / 0 | 8 | not started |
| Final, 4 per initial/selected arm | 12 | 0 / 0 / 0 | 12 | not started |
| Separate synthetic terminal probe | 1 | 0 / 0 / 0 | 1 | not started |
| Reporting | 0 | 0 / 0 / 0 | 0 | 0.650636 |
| Cleanup/accounting | 0 | 0 / 0 / 0 | 0 | 0.002906 |

The attempt's measured total is **64.671491s**, including imports and transition
overhead. All phase and aggregate overruns are zero. The 45 planned slots were
never requested; three permitted diagnostic slots were intentionally unallocated.
Final arms report zero actual requests and null win rates, not missing games or
losses. There are no rewards, admitted/excluded training episodes, selected
checkpoints, outcome metrics, decision replays or normalization observations.

Cleanup found no listener on port 8000 and no remaining worker process. A separate
read-only closure check found no Showdown Node process either. The ledger marks
cleanup `stopped` because its success flag incorporates the earlier experiment
failure; the empty listener/process evidence shows no additional cleanup failure.
CPU/peak-memory metrics were not sampled during preparation and are unavailable.
No client warnings, battle failures or caps exist because collection never began.

## Evidence and preservation

The untouched ledger, `preflight-console.txt`, `preflight-process.json`,
`tests-console.txt`, `offline.xml`, `report.json`, `verification.json` and
`closure.json` record the failure and zero-request accounting. Readiness retained
only its private session/path-writability check and `normal-readiness/resolution.json`.

Preflight had not written `freeze.json` or its complete hash inventory when it
stopped. **There is no completed precollection freeze.** The separately labeled
`post-stop-review/` preserves 95 relevant source/configuration files after the
stop; it must not be represented as a successful freeze or readiness certificate.
Its `review.json` rechecks all 20 explicitly pinned inputs and verifies that all
15 files already produced by the stopped attempt remained byte-identical. This
is a targeted check, not a full historical-archive scan. The consumed historical
attempts, exclusions and original models remain unchanged.

SHA-256 identities:

- Smoke configuration: `01b32189003e38ff5b01184315ed2dc8c996a37ad4ce1738909f45b1c928e4a9`.
- Stopped ledger: `e7c2615d36289b364b18415a9d21a55c8135bb99afa491b3bfab8346f346fa51`.
- Post-stop review: `48f564f8c4f83275b013c49b876d7d40bb59beaea81e40c8d65f92a9984765df`.
- Original c0: `f7734489bce5d74ce2dedffd8ab274a8483810a03e09b48a26ea0ebf28d44287`.

The read-only review finished 129.036461s after attempt entry, separately from
the immutable 64.671491s ledger clock. Final documentation/closure timing is
recorded in the separate `documentation-closure.json`; no stopped clock is extended.

## Implementation and conclusion

New smoke-specific files are `diagnostics/eligibility_smoke.py`,
`eligibility_smoke_report.py`, `terminal_smoke_probe.py`, the two
`terminal_smoke_setup*.cjs` files, two configurations, the one fixture and
`tests/test_eligibility_smoke.py`. The existing collector gained an explicit
optional context for terminal contract, provenance and selection match indices;
the Windows launcher recognizes the isolated terminal setup name. The existing
startup preservation test covers the default collector path. No model, feature,
reward, optimizer, sampling, eligibility or engine instrumentation code changed.

**Lifecycle success: unverified. Targeted live terminal coverage: unverified.**
Offline phase orchestration passes, but it cannot substitute for real rollouts,
two reconstructed updates, frozen selection/final evaluation and the natural
clause ending. This smoke provides no evidence of improved battle strength.

The full comparison is **not ready on this evidence**. The specific prerequisite
is a separately authorized preparation-timing/allocation review that can satisfy
the existing startup reserve within the aggregate ceiling, followed by separately
authorized live verification. No allocation is increased here and no follow-up
is executed. Both V6 attempts and all previous research conclusions remain intact.
