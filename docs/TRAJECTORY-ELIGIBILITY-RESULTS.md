# Acceptance-backed eligibility — implemented and functionally verified

2026-09-16. The single authorized check completed **24/24 natural games**,
with **1,804/1,804 decision linkages** verified, including all **860 learner
decisions**. `legacy-v1` admitted **22** learner episodes; opt-in `acceptance-v1`
verified **24**. All 860 Steps and 24 terminal targets were constructed in
**diagnostic dry-run only**. Actual training episodes, optimizer calls, parameter
updates and newly trained checkpoints: **zero**.

The [design](TRAJECTORY-ELIGIBILITY.md) and
[frozen specification](TRAJECTORY-ELIGIBILITY-VERIFICATION.md) explain the rule.
The legacy default, original labels/unknown suffixes, actor/value mathematics,
sampling, rewards, optimizer, historical results and viewer defaults remain
unchanged. Neither V6 acceptance attempt passed; this check does not change that.

## Actual difference between rules

All new-rule episodes had reproducible frozen sampling, exact request/attempt/
acceptance/final-commitment evidence, complete streams and independent natural
outcome checks. No searching ahead or prefix-only admission was used.

| Match (zero based) | First legacy mismatch | Verified interpretation | Whole episode |
|---|---|---|---|
| 12, team indices a=1/b=2, a on p1 | rqid 56, `move:selfdestruct`, p=0.33308743433660326 | Explicit `gen1_fight`; `move fight` at engine input index 55 | 57 decisions; legacy leaves 32 learner labels unknown; new whole-episode target +1 |
| 23, team indices a=3/b=2, a on p2 | rqid 57, `move:explosion`, p=0.7101764881359272 | Explicit `locked_move`; `move clamp` at input index 53 | 32 decisions; legacy leaves 10 learner labels unknown; new whole-episode target +1 |

Match 23 also verified Explosion to Clamp at rqid 59/index 55 with the same
probability, and rqid 71/index 67 with p=0.439896916389204. There were **four
learner semantic-ID rewrites**, across those two games. Full unique attempts,
snapshot/request hashes and acceptance records are retained. The sampled
Self-Destruct/Explosion probabilities remain unchanged; no canonical-action
probability or sum over equivalent actions was substituted.

This retains **89 additional decision steps** as complete diagnostic episodes,
including 42 learner decisions whose legacy commitment labels remain unknown.
All 52 legacy unknown labels across both sides remain unchanged. The historical
label audit passed (1,804 decisions/labels, 24 games); its verified coverage stays
1,752/1,804 = 97.12%. No opponent-prediction label was upgraded.

| Learner mapping category | Decisions |
|---|---:|
| Exact ordinary move | 693 |
| Request-position switch | 102 |
| Locked Recharge | 27 |
| Gen 1 fight | 32 |
| Locked Clamp | 6 |

The learner faced 824 move requests and 36 forced-switch requests. Both players'
combined evidence included 102 fight branches and 43 locked-move branches.
Natural learner Wrap and Struggle were **not observed in this check**. Their
targeted synthetic live-transport coverage remains in the prior normalization
report, not a claim about naturally completed rewarded episodes here. No rejected,
replaced, cancelled or retried learner operation occurred. Acceptance/commitment
still does not certify execution or successful move effects.

## Outcomes, budgets and cleanup

The unchanged c0 policy had **22 wins, 2 losses, 0 draws** out of 24 completed
games against random. This is functional restricted-pool evidence, not policy
improvement. Both additionally admitted games happened to be wins. No policy
learned from them, and simulator randomness was unmatched.

Planned/reserved/requested/recorded/completed: **24/24/24/24/24**. Never requested,
missing, caps, timeouts, crashes, cancellations, invalid actions and cleanup
forfeits: **zero**. Known retained Clamp annotation warnings: **14** (both observer
logs); unexpected warnings: **zero**. No blocking failure or budget overrun.

| Phase | Allocation | Actual seconds |
|---|---:|---:|
| Preflight/readiness/freeze | 100 | 15.777 |
| Collection, per-game audits, server cleanup | 240 | 20.313 |
| Integrity, both rules, dry-run, isolation, report | 60 | 13.294 |
| Cleanup/accounting reserve | 20 | covered by total below |

Ledger total **49.387s**; externally timed process **49.540s**, under 420s.
Total noncollection overhead was 29.075s. Zero-battle readiness was inside
preflight; no separate game-based engineering test ran. No retry, top-up, second
attempt, synthetic preload or optional archive scan ran. Later read-only closure
took 0.452s and did not reopen any phase clocks or rewrite the ledger/report.

Collection Python CPU was 8.594s; last sampled server-tree CPU was 5.047s.
Sampled Python RSS peaked at 107,134,976 bytes; sampled server-tree RSS peaked at
438,714,368 bytes. These are collection samples, not total-system CPU/lifetime
peaks. The run had 338 files / 86,238,017 bytes at closure. Process cleanup checks
reported no owned survivors or listeners; a separate read-only listener check
also found none. Services were restricted to 127.0.0.1.

## Tests and retained evidence

Before collection: **488 offline tests passed, 14 integrations deselected, 35.52s**.
The final focused precollection suite passed **70 tests in 19.96s**. No historical
training integration or extra test game ran. Tests cover supported mappings,
missing/corrupt evidence, wrong request/attempt/checkpoint, repeated/invalid
operations, probabilities/draw/order, natural win/loss/draw fixtures versus
cleanup/incomplete outcomes, provenance, unchanged legacy behavior, private
isolation, failed-preflight accounting and dry-run optimizer rejection.

Dry-run tests replace optimization/model-save functions with failure sentinels.
The actual functional report compares immutable parameter values and checkpoint
bytes before/after. Diagnostic Episodes have a nontraining phase rejected by
the existing optimizer; their arrays are read-only. Explicit training provenance
construction was tested only on temporary fixtures, without invoking an update.

An independent AST comparison confirmed the legacy trajectory body, gradient
function, update function and legacy audit function are unchanged. Strict c0,
V4 and V5 loaders passed; no compatibility profile was relaxed. Historical
whole-source audits still require their historical freeze. Hooks, instrumentation,
policy/scoring/schema code and installed dependencies were not edited.

The separate retained comparison hashed **636 named input files before/after**
and again at final closure; all were unchanged:

- Prior instrumented verification: 24 legacy / 24 acceptance-backed technical
  episodes; all diagnostic, zero actual training use.
- Original REINFORCE `training/b1-vs-v5`: 21 legacy / 0 acceptance-backed episodes.
  All 24 lack request-bound evidence, so the new rule cannot certify them.
  Original historical eligibility and trained counts are untouched.
- Six instrumented targeted probes: all original acceptance traces validate;
  four policy cases replay eight sampled decisions and cover Wrap/Clamp/fight/
  Struggle. Both protocol-driver cases retain their rejected/replaced/cancelled
  dispositions and null learner probabilities. All six probes ended in cleanup;
  none receives a terminal reward or enters a trajectory dataset.

The first development-only report incorrectly matched the public `|tier|` header
as a `|tie` result; exact tie-token matching fixed it before tests/freeze/collection.
That superseded report remains under `runs/eligibility-review-1/retained-natural`.
The checked report and final retained comparison supersede it without rewriting
any historical input. An initial import typo was likewise fixed before collection.
There were no post-freeze implementation/scientific changes.

Private corruption on disposable copies changed eligibility/audit results while
actor/value replay, predictor outputs, observer public-memory evidence and viewer
projection stayed identical. No private records were served and no viewer was
started. Strict corrupted JSON can abort a report; it never causes a fallback
to legacy or an admitted prefix.

## Commands and artifacts

Commands actually run, from the project root (`scripts/env.ps1` loaded for Node):

```powershell
. .\scripts\env.ps1
.\.venv\Scripts\python.exe -B -m pytest -q tests/test_trajectory_eligibility.py --junitxml=runs/eligibility-review-1/focused.xml
.\.venv\Scripts\python.exe -B diagnostics/eligibility_retained.py --output runs/eligibility-retained-comparison-1
.\.venv\Scripts\python.exe -B -m pytest -q -m "not integration" --junitxml=runs/eligibility-review-1/offline.xml
.\.venv\Scripts\python.exe -B -m pytest -q tests/test_trajectory_eligibility.py tests/test_acceptance_instrumented_only.py tests/test_acceptance_preflight.py --junitxml=runs/eligibility-review-1/precollection.xml
.\.venv\Scripts\python.exe -B diagnostics/eligibility_verify.py --output runs/trajectory-eligibility-verification-1
git diff --check
```

The consumed live directory contains `specification.json`, `freeze.json`, source
copies, `required-inputs.json`, `ledger.json`, `report.json`,
`eligibility-comparison.json`, `instrumented/run.json`, original decision/event/
battle/label logs, per-match acceptance audits, and private sealed recording.
The model copy is `inputs/initial.json`. These ignored outputs must be retained
for replay; a source-only clone does not contain the historical checkpoints.

`runs/eligibility-retained-comparison-1` contains both retained rule comparisons,
case analysis, before-hashes and closure. `runs/eligibility-review-1` contains
test XML, live console/external timing, and `final-closure.json` with every fresh
artifact hash, unchanged historical inputs and the AST comparison.

| Artifact | SHA-256 |
|---|---|
| Frozen machine specification | `1162b7edc7d97fd854d91199ba8e8c7f3d7e3b94549be1bfa572458af7135f95` |
| Source/input freeze | `27e46adac0ce624859e837922e44d832b871af5356f6ab7735d3b326ca042cbe` |
| Consumed ledger | `f7e53f50fc1bde9c40a2273c0304cc477c8714f222ae5f7ba96bd94b8cc0dd5a` |
| Functional report | `00b308513c59ed81f06553ac8d199b44f581505ef35b5d4e950af81a3cfda446` |
| Eligibility comparison | `a2728256c5f41b826f4ef97c77cbdcefd42f26b69d3d1e6ffc0843c04a0777c1` |
| Unchanged c0 | `f7734489bce5d74ce2dedffd8ab274a8483810a03e09b48a26ea0ebf28d44287` |

## Conclusion and limits

The opt-in rule works at the actual trajectory boundary, without changing the
legacy default. Natural, completely verified episodes reach that boundary as
diagnostic trajectories. Two previously excluded **types in fresh records** are
now admitted with explicit certificates; historical episodes are not recovered.
Parameters and checkpoint bytes are unchanged, and no learning occurred.

This supports a separately authorized **controlled legacy-versus-acceptance
eligibility learning experiment on new recordings**. It does not establish a
strength gain or an unbiased estimator. Such a comparison must retain exclusion
rates and unmatched simulator randomness, isolate the rule from other training
settings, and keep fresh selection/evaluation separate. The current 24-game
verification records must not become its training batch.

Limits: fixed Gen 1 pool and pinned build; only two naturally completed episodes
needed semantic rewrites here; no natural Wrap/Struggle reward example or live
disconnect/recovery injection; natural draws tested offline but absent live.
Unsupported branches and uncertain/incomplete evidence still exclude whole
episodes. More valid data does not eliminate action/state/length-dependent
selection bias. No further collection, learning or follow-up was executed.
