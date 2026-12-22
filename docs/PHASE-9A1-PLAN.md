# Phase 9A.1 | One throughput qualification

[Original protocol](PHASE-8F-9C-PLAN.md) and [held pilot](PHASE-8F-9C-STATUS.md).
One separate development check under runs/throughput-9a1-1. No change to prior gates, game identities, models, assignments or defaults. No fitting, selection, 9B or 9C dispatch. No retry or resume.

## ML | 60%

Require exact retained trace and command reproduction plus faster aggregate policy and audited replay, replay p95 under 50 ms. Alternate order across all eight original blocks. The same strict loader runs before scripting the existing actor forward with numerical optimizations disabled. Share only immutable feature work on the very same observation and bounded public type-table lookups. No shared policy outputs, histories across players, or sampled actions. For fresh games require independent original eager-policy replay with fresh models, detached worker, feature generation and RNG. Any differing decision, full trace, probability, draw, label audit or command is blocking.

Use the unchanged 9A pilot gate and schedule, seeds 910000–910007, two packs times four rivals, 24 starts each. New run and engine identities disjoint from the old 192 and prior 11,544. The gate requires 192 starts, at least 70% opportunity, 35–65% challenger, both switch and move proposals, at least 95% verified follow-up per assignment with gap at most five points, A p95 below 50 ms and both phase projections fitting with 20% headroom. No matched simulator randomness or strength claim.

## Systems | 40%

One local worker on CPU, one torch thread, concurrency one, official Gen 1 OU on 127.0.0.1 only. 900 s from supervisor start including preflight and shutdown. Collection deadline 750 s, reporting 120 s, cleanup 30 s. Original 150/75 s cell/game launch reserves, 600 s cell, 60 s and 300 turns/game, two seconds and 15 detached transitions per decision. Keep failures, no replacement games. Stop on original operational, integrity, time or cleanup failures. Clean caps and strict clause quarantines remain unscored.

Each cell retains its own server, separate player journals and full audit. Check no existing listener and require the new PID on loopback before WebSocket health checks. Avoid waiting for TCP refusal. Only the closed decisions journal is decoded once with byte comparison on every reuse. Independent original player reconstruction, engine records, request legality and all cross-checks retained. Include all eight whole cell times from original collector including starts, closes, proof and hashing. Cost limit is min(12270/(256 × 1.20),7170/(144 × 1.20)) = 39.94140625 s per cell. Host load, game lengths and setup vary. Offline savings only screen feasibility. No dropping outliers.

Freeze this document, sources and offline profile in the single-use ledger before dispatch. Run with the environment in [9A reproduction](PHASE-9A-REPRODUCIBILITY.md) using python -B -m diagnostics.throughput.live qualify.
