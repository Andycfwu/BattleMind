# Phase 8A and 8B | Does the learned correction win games?

[Prior offline result](PHASE-7F-STATUS.md) · [Action-value training](PHASE-7D-PLAN.md)

One local exploratory comparison. No tuning, new fit, selection, fresh test rosters or default changes. Choose 7D as a candidate given its earlier offline performance. Its margin over 7E remained uncertain. The 7F archive cannot establish playing strength.

## Launch amendment before any games

The initial `runs/live-8ab-1` supervisor stopped after 2.55 s before worker entry because the Windows virtual environment redirects through an intermediate Python executable. Preserve the original frozen plan, zero-request ledger and log. Require that exact ledger and a tested direct parent or Windows virtual environment redirector. Use fresh `runs/live-8ab-2` with 1,497 s remaining, retaining the 90 s report and 30 s shutdown margins. All 288 slots remain unused. No battle can be retried. All scientific settings below remain fixed.

## ML · 60%

- Reproduce the untouched 7F sample and the direct and deep requests from 7E through the live adapter before any game. Require identical legal choices, matched simulation traces across variants, original one-turn scores and 7D predictions. Reject mismatched data, models, numerics, budgets or protected routes.
- Three policies play the same opponents. Tactical uses the frozen position scorer. Half and 7D use the same public switch head, adaptive simulator, beliefs and risk penalty. In light/broad positions half adds clip(2 × sampled relative utility, ±.60) to each tactical candidate. 7D adds clip(2 × (sampled relative utility + Q(candidate) − Q(tactical)), ±.60) instead. Both leave unsearched, deep and bypassed scores intact. Record the alternative half choice on 7D's own states. No additional simulation for this comparison. Preference weights are for inspection. The first legal maximum wins.
- Primary contrast is 7D minus half. Secondary contrasts are 7D minus tactical and half minus tactical. Report W/L/D, outright win rate, score (win 1, draw .5, loss 0), turns, decisions, same-state interventions, latency and incomplete slots. Only verified terminals score. Clean caps and narrowly quarantined clause mismatches stay unscored. Uncertain action labels remain unknown independently of terminal verification. No reward updates.
- Estimate score differences on jointly scored schedule slots, with worst/best bounds if all missing slots received adverse/favorable scores. Pair by team assignment and planned challenger within opponent and pack. Resample six unordered team pairs per pack with replacement, keeping all sides, opponents and arms together. Use 10,000 percentile draws, seed 8101, and report no interval if any pair lacks support. Twelve clusters share teams. Intervals are descriptive. Simulator randomness is unmatched. No population or unseen-team inference.
- Flag a promising contrast only for ≥5 percentage points, paired lower 95% limit above zero and positive worst-case difference. Require both 7D contrasts, ≥99% scored per arm, all audits and overall 7D p95 below 25 ms to recommend 7D for confirmation. Never promote based on this development panel. Estimate further sample needs from observed variation and cost after review.

## Systems · 40%

One dedicated sequential process with scoped registration of two opt-in policies. Keep production files, reviewed hooks, historical hashes and defaults untouched. Replay each journal with reloaded weights. All live inputs use frozen observer snapshots. Opponent, slot and provenance are offline metadata. Detached simulations have no server connection.

- Fresh single-use `runs/live-8ab-1`. One CPU inference thread. 1,500 s from supervisor entry, including parity and live work, reserve 90 s for reporting and 30 s for shutdown. 3 GiB output. Preflight parity limited to 300 s. Refuse cell dispatch below 150 s collection time or game dispatch below 75 s. Preserve 600 s/cell, 60 s/game, 300 turns, 15 simulated transitions and 2 s per planner call.
- Exactly 288 slots, 12 sequential 24-game cells. Fixed dev1 and dev2 packs, Tempo and Pivot, policy seed 8100, four slots per unordered pair swapping assignment and challenger. Reverse arm order on alternate pack/opponent indices. First scheduled 7D cell is also the live integration check. No additional smoke games. Familiar rosters and opponents, fresh identities. All services on 127.0.0.1 only. Script, data, models, settings and reference versions pinned before dispatch.
- Check private commitments and terminal evidence separately, roles and seeds, logs and journals, label coverage, replay and cleanup per cell. Stop on dispatch, integrity, invalid action, unexplained warning, timeout, worker, numerical, storage or cleanup failure. Keep partial evidence. No retries, resume, early stopping on outcomes or additional allocation.
