# Phase 7F | Independent decision validation

[Previous study](PHASE-7E-STATUS.md) · [Ranking and scoring definitions](PHASE-7E-PLAN.md)

Freeze this plan before scoring. One offline run in `runs/validation-7f-1`. The prospective challenger is 7E. Compare against original sampled search, the half-strength correction and the 7D numerical action-value blend. No fitting, new games, opponent updates or live changes.

## ML · 60%

Use the audited 960-game Phase 4 final archive. These are different battles from the Phase 5 and Phase 7 learning partitions and 360-game development comparison. Phase 4 reported other results here. Both packs are familiar from prior development. This is a test of transfer to different recorded states and generating policies. It cannot certify unseen teams or live play.

- Order player A requests per game by the existing 7411 hash. Skip exact observer-content repeats (ignore request ID) against 7D/E fit and validation, all Phase 7 panel A observations, and already selected observations. Process the fixed campaign schedule. Screen by the frozen tactical gate and compute allocator alone.
- **Main** takes the first eligible one-turn request per represented game. **Close** takes the first eligible one-turn request with tactical top-two gap ≤0.10. One observation can qualify for both. An extra close observation never enters the main mean. Exclude direct and deep decisions where all four interventions are identical by construction. Record omissions. Freeze both lists before scoring.
- Use the same Phase 7E four-way decision implementation and 48 independent reference draws per shortlisted action. The reference runs after choices. It shares beliefs, a value model and scoring assumptions with the planners. Regret is the best reference score minus the chosen action's reference score. Lower is better. Also report agreement, pair accuracy, changes and half-reference stability. All differences are ranker minus control.
- Preserve all four team assignments and both sides in the archive audit. For uncertainty resample six unordered team pairs with replacement within each pack, synchronizing all five cycles, both opponents, both generating policies and all sides. Sensitivity resamples 30 pair-cycle clusters per pack. 5,000 paired draws per scheme, seed 7611, percentile 95% limits. Reweight by represented games in each draw. Only twelve pair clusters with shared teams, so interpret intervals descriptively. Break out packs, generators and opponents. No selecting another winner on these results.

## Systems · 40%

Verify source, data and frozen checkpoints before and after. Reproduce the original generating policy on each selected observation, separately compute a fresh tactical anchor for 7E's replay interface and verify legal commands. Keep identities, outcomes and private logs outside model inputs. One CPU thread, one detached simulator worker, no server. At most 1,920 distinct observations, 15 transitions and 2 seconds per arm per observation. Rotate order, require identical underlying traces and repeat every 31st with a different request ID. Count repeats and reference costs separately. Stop dispatch at 840 seconds, reserve 60 for cleanup and reporting. Fresh output, no retries. Fail closed on integrity, numerical, time or cleanup errors.

**Gate to propose live testing.** Require ≥600 main and ≥120 close games, all pair clusters represented in each, equal transitions, audit success and ranker p95 ≤120% of sampled. Main regret must have a strictly negative upper pair-cluster limit against each control, with no lower mean agreement. Close mean regret must be no worse against each control. Flag regressions where a lower bound is positive. Keep the tactical default regardless. Publish portable aggregate totals and a reproducible decision report. A failed gate is a reason to hold back the ranker, not a prohibition on a separately designed simpler live baseline.
