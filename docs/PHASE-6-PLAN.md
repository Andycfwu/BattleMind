# Phase 6 | Calibrated search and transfer

Frozen design before collection. [Allocation](../configs/phase6.json) · [Prior result](PHASE-5-STATUS.md).
This is the ML/systems roadmap, separate from the incomplete historical V6 memory experiments.
Keep the original four policies, V4/V5, Phase 5 value and reply ensembles, Gen 1 OU,
pinned loopback engine, label rules and legal masks frozen. All work is local on CPU.

## Questions and decisions

1. Does calibration and a short sequence of public opponent events improve eight-way reply
   probability on unfamiliar opponents? Primary ML contrast is the adaptive mixture minus
   the unmodified Phase 5 ensemble in weighted log loss for player A against Pressure
   and Counter, on the same eligible final observations across generating arms. Report
   multiclass Brier, accuracy, ten-bin ECE, switch Brier vs constant frequency, binary
   reliability and earlier vs later turns. Check whether disagreement flags higher error.
   Include simple counts, temperature with switch offset, state residual, GRU residual and
   a history removal diagnostic. Track frozen value calibration as a separate diagnostic.
2. Can using calibrated probabilities and uncertainty to allocate official simulations
   beat the Phase 5 tree? Primary competitive estimate is adaptive minus tree, equal
   weight over roster pack × opponent strata. Also compare with tactics, the calibrated
   tree, integrated 4C and imitation. Prefer a new default only with at least 99% scored
   in each compared arm, positive lower 95% limits and positive worst-case missing bounds
   against tree and tactics, at least +5 points estimated vs tactics, zero invalid actions
   and p95 below 20 ms. 65–70% is a stretch target on this panel. Preserve weaker results.
3. Measure decision p50/95/99, searched and gated costs, throughput, transitions, action
   changes, tree vs reduced work and sensitivity to risk on identical development requests.
   Demonstrate the actual choices on a completed, audited local recording. Only release
   allowlisted, own-player explanation fields after completion. No extra demo games.

## Development, training and testing

- 288 development games add tactical versus Tempo, Pivot, moderate switching and max power
  on three prior development packs. Include 192 prior fit, 144 anchor and 576 selection
  games in supervised development. No Phase 5 transfer/final examples. Group all perspectives
  and turns of a four-game team/side block together. Prior fit games already seen by
  the frozen base are fit-only. For every other cell use a deterministic permutation of its
  six blocks seeded from the cell identity and 6200. Four blocks fit, one validates and
  one calibrates. Keep caps, unmatched commitments and quarantines excluded as in Phase 5.
- Freeze each observer's public events from at most the last twelve **earlier** turns,
  preserving replacements, locks, absent announcements and uncertainty. No current
  submission, private labels, true opponent team, simulator seed, identity, result or
  future feature. Predict the same paired, genuine, verified reply as Phase 5. Only the
  offline join sees the other side. Equal games, then sides, then requests.
- Fit bounded logit corrections to the frozen reply predictions with a state MLP and
  a GRU using the same state and public history. Three seeds, CPU AdamW, weighted
  cross-entropy, gradient norm cap 1, earliest minimum validation log loss per seed.
  Fit temperature and a common offset to both switch logits on calibration only,
  by lowest weighted log loss on the declared grid. Keep the unmodified base.
  Shrink toward calibrated base at low support and high disagreement. Freeze exact
  feature, search and timing rules together with code before their first live use.
- Calibrated changes only the tree's root reply. Adaptive uses the mixture, a bounded
  paired downside penalty and smaller, deterministic branch budgets. Same tactical
  menu, gate, public projections, leaf value, masked reply support, legal fallbacks,
  maximum ±0.60 score adjustment and 15-transition ceiling. Compare matched development
  decisions with components removed. No post-final model selection or fine-tuning.
- 3,456 fresh final games. Six frozen policies × four opponents × three packs of four
  reserve teams × two cycles × 24. Two familiar opponents (V2 and V5) and two new
  fixed reference strategies (Pressure and Counter). All twelve rosters distinct from
  the earlier 48 and each other. Reject five shared complete sets with an earlier team.
  Species, sets and strategy families can overlap. Both team assignments and both actual
  player sides per pair. Alternate arm order by pack, opponent and cycle. Policy seeds
  do not match Showdown randomness. The panel supports local comparisons only.
- Score wins/draws/losses 1/0.5/0. Report outright wins and Wilson limits separately.
  Use 10,000 paired block bootstrap draws within strata, plus sensitivity to repeating
  team pairs across cycles and opponents. For forecasts resample paired whole blocks,
  never individual turns. All secondary comparisons descriptive. Record warnings, caps,
  failures, unknown labels and incomplete bounds. No reward or score for caps, cleanup,
  failures or quarantined terminal mismatches. A verified clean cap may continue.
- Single fresh directory, one dispatch per slot, no retries, replacement or borrowing.
  3,744 slots reserved before collection. 21,600 s aggregate supervised jobs including
  per-job 30 s stop margin and 90 s report margin inside each collection. Development
  1,500 s, learning 2,400 s, checks/reporting 3,900 s, final 13,800 s. Code authoring
  and offline unit tests outside the campaign consume zero games. At most 16 GiB
  campaign output with 4 GiB free required. One live game at a time on 127.0.0.1, 300
  turns, 60 s/game and 600 s/cell. Stop on integrity, unexpected protocol, invalid
  choice, nonfinite state, cleanup, disk or budget failure. Keep original outputs.
  Each collection freezes its source and inputs, verifies decisions, identities, teams
  and labels, and checks shutdown. No new training or gameplay after the allocation.
