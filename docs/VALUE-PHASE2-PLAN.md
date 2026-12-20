# Phase 2 protocol

Use the original V4 whole-battle splits and verification gates. Exclude all 48
development games against switch-active. Fit on 72 games and validate on 24.
Lock checkpoints before opening V4 evaluation. Primary evaluation uses the 96
switch-active games. Also report the remaining 192 by opponent. Both sides are
scored. This is retrospective transfer to a reserved strategy. Switch-moderate
shares its family, and Phase 1 previously used these records.

Keep outright-win labels, equal battle and within-battle side weights and
Phase 1 turn bands. Compare a constant, standardized logistic regression with
L2 penalty lambda/2 times squared slopes (LBFGS, 150 iterations per candidate,
lambda .0001/.001/.01/.1 selected on validation), and 32/16 ReLU models.
Use the same expanded inputs for the full linear and neural models. Keep
Phase 1 neural optimizer and schedule, seeds 42/43/44. Average predictions across
seeds. Log individual seed losses. Retrain with material only, original 31
features, and each group removed, masking columns to preserve initialization.
Groups are material, status, active HP/boosts, request context, type matchup
and two-turn public history. Compare each to full on identical snapshots.
Positive removed-minus-full log loss suggests predictive contribution. Correlation
and retraining prevent causal interpretation.

Report log loss, Brier, calibration and paired whole-game bootstrap differences
(1,000 draws, seed 42). Intervals describe this schedule and are exploratory
across multiple ablations. Serve the predefined full neural ensemble regardless
of outcome. No selection by test results.

Use one CPU thread and one FastAPI worker on 127.0.0.1. Benchmark HTTP JSON
with persistent connections, batch sizes 1 and 16, concurrency 1 and 4, three
rounds of 100 requests per condition after 10 warmups. Rotate 64 development
snapshots. Measure end-to-end request latency, requests and positions per second,
failures and parity with direct inference. No battles or policy updates.
