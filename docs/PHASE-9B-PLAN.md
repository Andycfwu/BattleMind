# Phase 9B | Learning when to overrule search

This single fresh allocation follows the [passed qualification](PHASE-9A2-STATUS.md).
Preserve all three closed pilots. No outcome from them enters the learner.
The [original protocol](PHASE-8F-9C-PLAN.md) specifies the triggers, model,
estimator, gates and stopping rules. The only operational changes are a separate
9B supervisor, updated prior identity checks and the qualified 9A.2 execution path.

## ML · 60%

On the first eligible disagreement only, choose fairly between frozen 7D and
its strongest supported challenger. Play out the rest with 7D. Center the final
score on the frozen pre-action forecast, multiply by +2 for take and −2 for keep.
Fit one ridge model on usable fit hits, regularization .05, 28 visible pair
features standardized on fit only. Select threshold 0, .04 or .08 by estimated
gain over keep on usable selection hits, breaking ties upward. Freeze and reload
before the first test game. Test games remain randomized for estimating policy
differences. The model does not control a live arm here.

| Split | Packs | Cells | Games | Permitted use |
|---|---|---:|---:|---|
| Fit | fit1–4 | 128 | 3,072 | Estimate coefficients |
| Select | dev1 | 32 | 768 | Pick threshold |
| Test | dev2–3 | 64 | 1,536 | Evaluate once |
| Outside | fit1–4 | 32 | 768 | Separate uniform outside-shortlist probe |

Use the original support and follow-up checks. Stop on insufficient development
support. Test advancement requires both constant-policy lower 95% limits and
worst missing-case estimates above zero, positive point gain over the simple
.10 rule and at least 100 usable test decisions each way. Report block bootstrap
intervals within packs, sensitivity to .5 centering, exclusion counts and repeats.
Neither 9C nor promotion is authorized by this run.

## Systems · 40%

Run once from the reviewed PowerShell environment with the event, value API and
value dependencies on PYTHONPATH, OMP and OpenBLAS threads set to one.
`python -B -u -m diagnostics.strategy.live run` owns `runs/strategy-9b-1`.
6,144 starts, 12,600 seconds total including preflight and fit, with the last
300 seconds before shutdown reserved for reporting and the final 30 for cleanup.
256 sequential 24-game cells. Cell seeds 920000–920255, all four original rivals,
both assignments and sides. Loopback only, port 8000. Original 150/75-second
guards, 600 seconds per cell, 300 turns and 60 seconds per game. No retry,
resume or budget borrowing. Stop on technical failures per the original plan.
Retain clean caps, clause quarantines and uncertain commitments without rewards.

Check all 12,120 earlier identities. Fresh room server per cell. Independent
detached play and audit processes must reset every cell, replay exactly and exit
cleanly after 256 cells. Record dispatches, proof receipts, inventory, checkpoint,
report, sampled resources and final reconciliation. Stop at a held or failed gate.
