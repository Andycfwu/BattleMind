# 9B.1 | Proposed fresh strategy allocation

**Prepared only. Requires a new request to run.** The [interrupted study](PHASE-9B-STATUS.md)
remains closed. Its rows are ineligible for fitting, threshold selection,
testing or exploratory estimates. No resume, top-up or 9C dispatch.

## ML · 60%

Use the original [9B plan](PHASE-9B-PLAN.md) and [registered formulas and
criteria](PHASE-8F-9C-PLAN.md) unchanged. Reserve the following before play.

| Cells | Pack | Games | Use |
|---|---|---:|---|
| 000–127 | fit1–4 | 3,072 | Standardize and fit one ridge model |
| 128–159 | dev1 | 768 | Select a threshold, then seal and reload |
| 160–223 | dev2–3 | 1,536 | Evaluate the frozen rule once |
| 224–255 | fit1–4 | 768 | Independent outside-shortlist probe |

Reproduce the entire original schedule and seeds 920000–920255. Fresh rooms,
run manifests and engine records, unmatched simulator randomness. Reject any
overlap with all 12,888 previous identities, including the failed prefix.
Familiar opponents and rosters limit generalization. No test observations or
outside alternatives enter fit or selection.

Use one fair randomization at the first eligible 7D disagreement, then play
7D. Only verified natural outcomes with complete commitments can supply the
centered randomized target. Same 28 observer features, .05 ridge penalty,
thresholds 0/.04/.08 with larger threshold on ties. No-hit games contribute
zero policy difference. No new networks or policy changes.

Require 60% usable hits per main split, 95% follow-up per assignment and at
most five points difference in exclusion rates. Require 100 usable test
decisions each way, positive lower 95% bounds and positive worst-case gains
over keep and take, plus positive point gain over the simple .10 rule.
Resample whole team pairs within packs 10,000 times. Test estimates are
off-policy. No automatic deployment or follow-up.

## Systems · 40%

Require [zero-game qualification](PHASE-9B1-READINESS.md) and verify source,
runtime, ledger, trace and historical hashes at launch. Recheck the same inputs
at closure. Preserve separate warmed play and audit engines with full choice
replay. Use one fresh room server per 24-game cell on 127.0.0.1 port 8000.
Require both validated handshakes within 20 seconds total and clean teardown.
Preserve the stage error before any downstream dispatch-count check.

Use only `runs/strategy-9b1-1`, created exclusively on authorized launch.
6,144 requested games maximum, 12,600 seconds total including preflight.
Reserve 300 seconds for reporting and 30 for cleanup, leaving 12,270 for
preflight, collection, audits and fitting. Concurrency one, one compute
thread, 150/75 s cell/game dispatch guards, 600 s per cell, 60 s and 300 turns
per battle, 2 s and 15 transitions per decision. Fail closed on startup,
cleanup, integrity, dispatch, unexpected warning, numerical, timeout, crash,
protocol or budget failure. Never retry. Clean caps, clause quarantines and
unknown commitments retain their original exclusion rules.

With the environment in the [status note](PHASE-9B1-STATUS.md), use
`python -B -u -m diagnostics.readiness9b.study prepare` for read-only validation.
The separate command `python -B -u -m diagnostics.readiness9b.study run`
has **not been executed**.
