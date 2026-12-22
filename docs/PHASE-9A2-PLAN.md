# Phase 9A.2 | Detached simulation throughput

[Prior protocol](PHASE-9A1-PLAN.md) and [original gates](PHASE-8F-9C-PLAN.md) apply unchanged. Single new development qualification only, under runs/sim-speed-9a2-1. No retry, resume, fitting, selection, 9B or 9C. Both prior ledgers remain held.

## ML · 60%

Require all 6,471 prior A traces, decisions, commands and 169 draws reproduced using the original policy and again with optimized inference. Check the other 6,603 decisions, labels, terminal receipts and exact game records. On captured detached calls, require equality of every returned observer object and terminal, in order, with all 17,719 original transitions including expansion waves. No simulator changes, hypothetical state reuse or pruning. Capture only synthetic worlds sampled from observer inputs. Keep all captures private. Stop on any mismatch.

Use identical 9A.1 models, one decision coin, trigger, costs, opponents, rosters, assignments and seeds 910000–910007. Disjoint identities from 11,928 prior games. Live journal replay uses independent eager weights, fresh feature work and a separate simulator process. Compare complete decision traces and resolved commands. No match outcome equivalence claim.

## Systems · 40%

The single authorized live allocation requires the above parity, offline optimized p95 below 50 ms and projected cost at most 39.94140625 seconds per audited block. Offline alternate cold-first and warm-first across eight blocks. Include startup, reset and exit. Screening estimate subtracts twice the measured aggregate simulation saving from the previous 330.27 seconds then divides by eight, assuming similar savings in replay. This estimate cannot pass the live gate.

One sequential loopback campaign, one torch thread. Two independent detached processes (play and audit) alternate, never concurrent simulations. Start each inside the first timed block, reset every block with an empty final expansion, close both inside the eighth timed block or on failure. Every root clears pending nodes. Keep original pipe limits, engine hashes, fresh room server per block, policy limit 2 s and 15 transitions. Single-use ledger and plan/source freeze before dispatch. 192 games, 8 × 24, concurrency one, 300 turns/60 s per game, 600 s per cell. 900 s total, 750 collection including preflight, 120 reporting, 30 shutdown with original 150/75 s dispatch guards. Stop on original integrity, operational, budget or cleanup failures. Preserve unscored caps and clause quarantines.

Use all eight observed whole-cell times including audit, startup, teardown and receipt hashing. Require count, frequency, balance, follow-up, diversity and p95 gates from 9A.1 and both 20% margin projections (256 cells within 12,270 s and 144 within 7,170 s). No promotion. Use the pinned local environment and python -B -m diagnostics.sim_speed.live qualify once.
