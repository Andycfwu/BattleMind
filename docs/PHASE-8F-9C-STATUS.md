# Can BattleMind learn when to overrule its search policy?

[Strategy review](STRATEGY-LEARNING.md) · [Frozen protocol](PHASE-8F-9C-PLAN.md) · [Audit and timing](PHASE-9A-REPRODUCIBILITY.md) · [Results](counterplay/summary.json) · [Pair totals](counterplay/blocks.json)

**8F passed. 9A completed all 192 games and stopped advancement on cost.** The pilot produced 173 verified randomized decisions. The average 24-game block took 43.21 seconds including its audit. The limit for starting 9B was 39.94 seconds. Both later reservations are locked. There is no trained 9B checkpoint, no 9C result and no change to the tactical default.

![Pilot differences with intervals and measured costs for eight audited blocks](counterplay/pilot.svg)

## ML · 60% | What the experiment teaches

### Why try an action the planner rejected?

[8E](PHASE-8E-STATUS.md) improved a forecast but changed just 63 of 6,232 replayed actions. Imitating the same player more closely cannot tell us whether one of its rejected moves would improve a game. This study gives a rejected action a known chance to be played. The rest of the game uses the original player. Only a verified natural finish supplies a result.

[8F](../diagnostics/counterplay/feasibility.py) checked the hashes, legal actions, labels and terminals for 480 earlier 7D games across 8B, 8C and 8E. Among 15,750 player decisions, 425 games (88.54%) offered an eligible disagreement, including 167 of 192 games in 8E. The median first opportunity came at turn six. There were 348 distinct first positions, 39 different challengers counting switch destinations by species, and 44 switch proposals. Each opponent had at least 87.5% coverage. The pooled first-proposal p95 was 1.88 ms. The separate outside-shortlist screen found 480 opportunities with 125 distinct positions and 304 switch proposals. Its median turn was one. That screen describes support, with **zero live outside trials**.

The [synthetic feasibility study](../diagnostics/counterplay/power.py) tested the estimator before starting a new game. We varied team-pair difficulty and injected a visible feature that sometimes determines which action is better. Randomized differences had absolute mean bias below .0012. The simulated forecast knows the underlying reference probability, an advantage over real play.

| Synthetic world | Full 9B gate advances in 512 trials |
|---|---:|
| No advantage | 1 |
| Always harmful by 10 points | 0 |
| Helpful or harmful by 10 points depending on context | 152 |
| Helpful or harmful by 20 points depending on context | 511 |

In a separate 1,024-repetition grid, the first tested effect with ≥80% chance of a positive lower interval was **4 points** for the pooled main comparison and **6 points** for one final comparison. At 5 points those probabilities were 98.1% and 74.4%. These are simulated detection rates under the stated assumptions. The full final gate also requires a practical margin and beating two controls. Even if runtime improves, moderate context-specific effects may go undetected.

### How one recorded decision works

1. [7D](../diagnostics/live_search.py) ranks the legal menu from the observer's immutable snapshot. On the first supported light or broad search where it keeps its tactical favorite, [the trial](../diagnostics/counterplay/contracts.py) looks for a positive search and action-value adjustment to another shortlisted option. No draw occurs on an unsupported decision.
2. The [experimental player](../diagnostics/counterplay/player.py) fixes the strongest challenger before a seeded coin assigns either choice. The challenger proposal probability here is 1. Each candidate then has probability .5. No unchosen option has a positive selection probability on that decision. Retain the original preference scores separately.
3. In `9a/panel/cell000`, match 3, turn 6, Venusaur faced Cloyster. Razor Leaf led at 1.505. Search boosted Sleep Powder by .362 to 1.351. The coin .317 fell below .5 and chose Sleep Powder. The client mapped it to `/choose move 1|17`. The [postgame audit](../diagnostics/counterplay/evidence.py) verified the commitment. A move announcement alone cannot verify a hit. BattleMind lost. We never observed the other outcome.
4. The proposed learner uses `Y = 2(2Z−1)(R−m)`. Here `Z` identifies the challenger, `R` is 1 for a win, .5 for a draw or 0 for a loss, and `m` is the frozen pre-action position forecast. The example gives `2 × (0−.197) ≈ −.395`. That one noisy number cannot label a move as optimal. With independent assignment and verified follow-up, averaging over both possible coin outcomes cancels the common forecast and estimates challenger minus keep. Games without a trigger contribute zero to this policy contrast. They supply no training target.

### What happened in the pilot?

| Assignment | Games | Wins | Losses | Draws | Points per game | Mean forecast before assignment |
|---|---:|---:|---:|---:|---:|---:|
| Keep 7D | 93 | 53 | 39 | 1 | 57.53% | 58.74% |
| Play the challenger | 80 | 51 | 29 | 0 | 63.75% | 50.91% |
| No opportunity | 19 | 15 | 4 | 0 | 78.95% | — |
| Entire pilot | 192 | 119 | 72 | 1 | 62.24% | — |

The 19 games lacking a trigger never entered the coin flip. Adding them to the keep arm would confound assignment with which states arose. The two randomized groups also happened to start from different average forecasts. Their **raw difference was +6.22 percentage points**, with a descriptive 95% interval of **−8.93 to +22.60**. The predeclared contrast over all 192 starts was +11.87 [−1.89, +27.13] with the forecast and +4.17 [−8.85, +18.75] with a fixed .5. These estimates depend on centering in a finite sample. All three intervals include harm and benefit.

The roster breakdown shows why this matters. These are descriptive checks after the hold. Differences are challenger minus keep in percentage points.

| Pack | Keep / take | Raw among triggers | Pre-action forecast difference | Forecast-centered over 96 starts |
|---|---:|---:|---:|---:|
| dev2 | 53 / 36 | −6.66 | −12.52 | +4.31 |
| transfer | 40 / 44 | +17.73 | −3.80 | +19.44 |

In dev2 the forecast already rated the challenger group's positions much worse **before** the coin flip took effect. Its result even changes sign depending on the estimator. The fixed forecast could also be inaccurate on this panel. The two packs do not establish that one team style benefits more.

The [portable calculation](../diagnostics/reports/counterplay.py) resamples six unordered pairs within each of two packs, with all four opponents, both team assignments and both sides kept together. These 10,000 draws use seed 9151 for pilot description. Only 12 pair groups, shared teams, familiar opponents and unmatched simulator randomness limit the inference. The pilot cannot choose a threshold or establish a better policy.

**What kinds of strategies could this teach?** The 173 opportunities covered 150 distinct snapshots after removing request ID. Only nine positions appeared under both assignments. There were 147 move-versus-move, 11 move-versus-switch, 10 switch-versus-move and five switch-versus-switch decisions. Five of the 16 switch proposals were played. Of the 173, 131 came by turn 10. One candidate pair differed on setup. The [observed feature matrix](../diagnostics/reports/counterplay_support.py) had centered rank 23 of 28. Four columns were zero throughout, and the two missing damage/finish flags coincided. Ridge can handle redundancy, but it cannot manufacture evidence for actions that never varied. This is a limited way to learn a local exception under the same continuation strategy. It cannot establish a coordinated setup or sacrifice sequence.

## Systems · 40% | What stopped the run?

| Gate | Observation | Decision |
|---|---|---|
| Dispatch and verification | 192/192 finishes, 12,017 verified choices | Pass |
| Opportunity frequency | 173/192, 90.1% vs 70% required | Pass |
| Assignment balance | 80/173 challengers, 46.2% within 35–65% | Pass |
| Follow-up | 100% for each arm, gap 0 | Pass |
| Diversity | 157 move and 16 switch proposals | Pass |
| Policy latency | 42.97 ms p95, limit 50 ms | Pass |
| Cost with 20% headroom | 9B needs 13,274 s of 12,270 available, 9C needs 7,467 s of 7,170 | **Hold** |

9A finished in 374.60 of 900 seconds. The problem was extrapolating audited throughput to 400 more blocks. The [cost breakdown](PHASE-9A-REPRODUCIBILITY.md) shows shorter games but substantially slower execution than 8E. A separate replay isolated less than one second in the new assignment logic. Most of the cost is in existing play, simulation and independent verification. No live models, opponent rules, time limits or scientific settings changed to get past the gate.

## What is built and what is still unknown?

- **9B implemented and tested offline.** The [regularized linear model](../diagnostics/counterplay/model.py) would use 28 visible action differences and interactions. The [selection and evaluation code](../diagnostics/counterplay/analysis.py) separates 3,072 fit, 768 selection, 1,536 test and 768 outside-shortlist starts. It compares a conditional choice with keeping, always taking and a fixed correction threshold. Only synthetic tests exercised fitting, checkpoint reload and the gate. No pilot game trained or selected a model.
- **9C implemented and tested offline.** The [panel](../diagnostics/counterplay/panel.py) reserves 16 legal lineups, two familiar and two new synthetic rivals and 1,152 starts apiece for an eligible one-override rule, unchanged 7D and tactical. No 9C roster or new opponent has been tested in live competition. Validation of team files and replay of synthetic rules cannot establish generalization.
- **Next decision.** First demonstrate faster processing with exact trace parity on retained decisions. Target sustained time below 39.94 s per audited block, including the independent replay. Preserve legality checks and separate journals. A fresh live qualification would require a new authorization and ledger. Keep the original hold intact. There is no evidence here that a bigger model, additional training epochs or changing the prompt will solve the cost or sparse strategy coverage.
