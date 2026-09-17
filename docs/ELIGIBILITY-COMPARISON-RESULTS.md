# Controlled eligibility comparison — stopped before any game request

2026-09-16. The single authorized attempt is **incomplete**. Operational
preflight passed, then the new experiment orchestrator raised `FileNotFoundError`
before reserving its first cell. It tried to exclusively write
`runs/eligibility-comparison-1/batches/legacy-b1.json` without creating `batches/`.
This is an implementation error in `diagnostics/eligibility_compare.py:373`;
the shared `save` helper intentionally does not create parent directories.
It is not a failure of acceptance evidence, the engine, or a learning update.
The frozen implementation and failure are retained. No repair/retry, replacement,
resume, top-up or second attempt was executed.

[Frozen specification](ELIGIBILITY-COMPARISON.md) ·
[Configuration](../configs/eligibility-comparison.json) ·
[Ledger](../runs/eligibility-comparison-1/ledger.json) ·
[Exact traceback](../runs/eligibility-comparison-1/training-console.txt) ·
[Partial report](../runs/eligibility-comparison-1/report.json).

## What was implemented and frozen

The isolated diagnostic orchestrator plans equal original-1× actors, fixed
V2/V5/historical-c6 training opponents, six 72-game batches per arm, and separate
selection/final phases. Each training cell computes both eligibility rules, but
the update boundary accepts only its own arm's assigned set and matching fresh
training provenance. The existing model mathematics, eligibility implementation,
sampling, predictor, checkpoints, hooks and viewer defaults were not edited.

The original initialization passed its strict loader and equals
`Parameters.initial()`. V4/V5 dependencies and historical c6 passed their intended
compatibility checks. Preflight validated the teams against the original and
instrumented engine, verified the derived build/dependency layout and runtime,
and performed a zero-battle normal instrumented-server handshake on 127.0.0.1.
Synthetic preloads were prohibited. The freeze was written after readiness and
before any game request. The chosen schedule uses complete four-game blocks;
selection uses 20-game cells with offsets 0/8/20 and equal coverage across arms
and candidates. None of those planned schedules actually ran.

`diagnostics/eligibility_compare_report.py` supplies partial accounting and the
planned independent trajectory/update/selection audit. Its complete-run path
remains unverified by this attempt. `verification.json` correctly reports
`ok: false` because collection is incomplete. Hash preservation and operational
readiness do not certify the unexecuted learning pipeline.

## Actual accounting

| Phase | Planned games | Cell-reserved | Requested | Completed | Never requested | Actual phase seconds |
|---|---:|---:|---:|---:|---:|---:|
| Training, both arms | 864 | 0 | 0 | 0 | 864 | 0.650419 |
| Selection, both arms | 360 | 0 | 0 | 0 | 360 | not started |
| Final, three arms | 864 | 0 | 0 | 0 | 864 | not started |
| Total | 2,088 | 0 | 0 | 0 | 2,088 | — |

Phase capacities were protected before preflight; that is distinct from a cell
reservation or actual game request. Every training/selection arm requested zero;
each of the three final arms requested zero. No planned slot is a missing battle
record, ordinary loss, or capped game. There was one experiment-level worker
failure, zero battle-level failures, zero wins/losses/draws, zero caps/timeouts/
cancellations/invalid actions, and zero actual updates or skipped completed
batches. No candidate or selected checkpoint was created. Rates, eligible-step
counts, retention differences, reward/gradient/movement metrics, label coverage,
opponent comparisons and confidence intervals are **unavailable**, not evidence
of equality or a zero effect. No normalization was observed in this attempt.

The predeclared wall allocation was 120s offline checks, 100s preflight, 1,250s
training, 500s selection, 1,250s final, 360s reporting and 20s cleanup: 3,600s.
Actual preflight was 13.293121s; partial reporting 0.648003s. Main process time
was 15.076797s (external shell stopwatch 15.199955s), with no overrun. The ledger
charges 135.076797s because it conservatively includes the full 120s offline
reserve, not because checks actually took 120s. Measured test subprocesses took
31.877122s plus 43.484941s. A separate read-only post-stop preservation check
took 2.370800s within the reporting reserve; it did not reopen the ledger.

Readiness itself took 3.866422s, including 3.819007s startup and 0.043758s cleanup.
Its sampled sum of per-process peak RSS was 396,353,536 bytes (about 378 MiB),
and sampled CPU was 1.90625s. These are startup samples, not total experiment
CPU or battle resource use. `report.json` resource zeros refer only to nonexistent
collection cells. Peak resources for the complete harness were not recorded.
All worker/readiness ownership records show no remaining owned PIDs; port 8000
has no remaining listener. The preserved attempt contains 106 files, 3,016,431
bytes at closure. No broad historical archive scan was performed.

## Tests and actual commands

```powershell
. .\scripts\env.ps1
.\.venv\Scripts\python.exe -B -m pytest -q tests/test_eligibility_comparison.py tests/test_trajectory_eligibility.py tests/test_actor_step.py -m 'not integration' --junitxml=runs/eligibility-comparison-review-1/focused.xml
.\.venv\Scripts\python.exe -B -m pytest -q -m 'not integration' --junitxml=runs/eligibility-comparison-review-1/offline.xml
.\.venv\Scripts\python.exe -B diagnostics/eligibility_compare.py --output runs/eligibility-comparison-1 *> runs/eligibility-comparison-review-1/execution-console.txt
.\.venv\Scripts\python.exe -B diagnostics/eligibility_compare.py --report --output runs/eligibility-comparison-1
git diff --check
```

The first focused invocation had **85 passes and one failure**: the initial
selection-offset calculation did not produce the documented team balance.
That schedule error was corrected before freeze or collection to offsets
0/8/20. The full offline invocation then had **499 passes, 14 integrations
deselected**, in 42.49s pytest time. It includes all focused cases. No integration
suite or extra test games ran. Retained routing tests use temporary copies and
never optimize on their diagnostic episodes; historical inputs are unchanged.

Tests exercise equal arm settings, complete blocks, exact original update math,
empty-batch skip, wrong-phase/cross-arm rejection, retained 22/24 eligibility
routing, single-use request accounting, immutable evaluation and selection ties.
**They did not exercise fresh training-phase directory initialization.** The
passing suite therefore missed the first manifest write failure. A future
offline regression must enter `collection(..., 'training', ...)` from a fresh
root, reach the collection boundary without starting a server, and validate all
required output parents and exclusive-write behavior. This gap is not covered
by successful engine readiness.

## Hashes and preservation

| Artifact | SHA-256 |
|---|---|
| Original initialization | `f7734489bce5d74ce2dedffd8ab274a8483810a03e09b48a26ea0ebf28d44287` |
| Historical c6 | `597d456a01f009e4638f537d56b950983b4b2de7893f585418de1a567c51bff4` |
| Original V4 predictor | `44a403e1771cf15f31987a08d31c7856900f04d3fc2eca2c957a23704f04a252` |
| Selected V5 | `35c2071bf94364bd8812a196091ab06c0d7c1fa994a6e0a4003c23d2ac8bcd6e` |
| Freeze | `66365f57fe08cef385f3635fb286dbf92f53a76774a3b18855a467224399b319` |
| Frozen JSON specification | `16c7912c5daded5a01a633d18311d819563aa40df248e724c241888762c0a8fa` |
| Frozen document | `e681db621659a1366fe09cea9cad1f9fa2a9b00195dcfea3d21f52b3c65514cf` |
| Required-input manifest | `b3b3e21fe1e28e3f0e25aa90d627c35a790e508d6a36b929b738ae137fea8255` |
| Stopped ledger | `d11bb5bc87b3a601ed3ef3f421307620624211b60d53596fa42316effcce3864` |
| Closure | `3460b2c3110beb776b5282c15585c213b0f45cd81a28862253b1dcd7530e137c` |

The post-stop check rehashed all **4,137 named required inputs**, all **78 frozen
source files**, frozen copies, and the **208 files in the initial preservation
inventory**: no changes before these new README/STATUS documentation updates.
The exact inventories/results are in
`runs/eligibility-comparison-review-1/before-hashes.json`, `preservation.json`,
and `attempt-hashes-after.json`. The source freeze and all original failed
attempts, unknown labels, exclusions, models and historical results are retained.
The ignored output directory and closed ledger must not be resumed or overwritten.

A final read-only `--report` check left all 106 attempt files unchanged. The only
changes against the initial preservation inventory were the intentional README
and STATUS updates. `git diff --check` passed; Git emitted only its existing
Windows line-ending notices. This check took 0.674666s, separately recorded in
`runs/eligibility-comparison-review-1/final-check.json` within the reporting
reserve. Pre-existing uncommitted implementation changes were preserved.

## Supported conclusions and next action

1. Additional trustworthy experience in this experiment: **not measured**.
   The earlier 24-game functional result remains separate historical evidence.
2. Effect on updates or behavior: **not measured; zero updates**.
3. Acceptance-v1 versus legacy final performance: **unavailable**.
4. Either arm versus initialization: **unavailable**.
5. The immediate limitation is the missing batch directory and missing startup
   regression coverage. Even a completed single pair would not establish
   variability across training seeds or generalization beyond the fixed pool.
6. The single justified next action is a narrowly scoped **offline repair and
   regression test of fresh orchestration startup**, preserving this consumed
   attempt. Another live experiment would require separate authorization.

No historical conclusion changes: V6 acceptance remains incomplete, and the
earlier REINFORCE/actor-step runs demonstrated updates/movement without an
established battle improvement. No automatic follow-up was executed.
