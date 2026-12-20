# BattleMind ML and systems roadmap

**60% ML / 40% systems engineering** is a planning split for each phase. For every ten sessions, aim for six on models, experiments and error analysis, and four on data integrity, performance and tooling. The percentages describe priorities. Actual hours were not tracked.

BattleMind now has 60 distinct local Gen 1 OU rosters across the project. Twelve were reserved for Phase 5 and a different twelve for Phase 6. Each evaluation has its own teams and opponents. Compare players within a single schedule. The older cross-encounter **V6** acceptance and terminal-v2 lifecycle smoke remain incomplete and separate from these phases.

[Inspect a search decision](PHASE-6-WALKTHROUGH.md) · [Reproduce the results](PHASE-6-REPRODUCIBILITY.md) · [Original research plan](DEVELOPMENT_ROADMAP.md)

| Stage | ML focus · 60% | Systems focus · 40% | What the evidence supports |
|---|---|---|---|
| [1. Estimate position value](VALUE-NETWORK.md) | Compare a small neural network with logistic regression | Group whole games, validate inputs and reload frozen checkpoints | Retrospective test log loss .4847 vs .5739. A position forecast alone cannot rank unplayed actions. |
| [2. Test transfer and serve predictions](VALUE-PHASE2.md) | Ablate features and reserve a switching strategy | Build FastAPI inference and benchmark 1,200 timed requests | Reserved-strategy loss was .46020 neural vs .45977 linear. At batch 16 and concurrency four, throughput reached 4,460 positions/s with 22.09 ms p95 per request. |
| [3A–B. Learn legal choices](ACTION-NEURAL.md) | Fit linear and neural imitation policies | Validate decisions against legal menus, lock train/validation groups and test for leakage | 93.00% top-choice agreement on local validation vs 91.33% linear. This measures imitation. |
| [3C. Learn from public events](HUMAN-SCALE.md) | Compare a public history network with matchup counts | Pair and deduplicate replay perspectives, split by date and retain missing events | 7,760 games, 726,323 corroborated events. December event log loss 2.291 vs 2.472. Public events are imperfect choice proxies. |
| [3D–E. Play and compare](PHASE-3E-TO-4C-STATUS.md) | Test whether the public history prior transfers to local games | Qualify opponents, replay 12 live games and balance player sides and teams | The 288-game comparison left the benefit of the prior uncertain. |
| [4A–C. Add tactics, value and hidden-move beliefs](COMPETITIVE-FINAL-RESULTS.md) | Compare each addition with a fixed control | Build damage checks, audit decisions and publish schedule results | Fresh 960-game test on familiar teams. The integrated player gained 16.15 points over imitation. Tactics had the clearest individual benefit. |
| [5. Neural-guided search](PHASE-5-STATUS.md) | Learn outcome values and reply distributions, then simulate alternatives | Isolate hidden-state samples in the official engine and measure transfer | 2,304 final slots. Tree vs tactics +3.32 points [−1.34, +8.14]. Search cost 26.08 ms p95. |
| [6. Calibrated, adaptive search](PHASE-6-STATUS.md) | Predict eight replies using earlier public turns. Test calibration, uncertainty and downside costs | Vary simulation work per request, stream recorded explanations and audit a new 3,456-slot comparison | [Eight-way loss fell 16.0% and p95 fell 47.6%](phase6/comparisons.svg). Switch Brier trailed frequency. Battle gains remain inconclusive. |

## Phase 7 proposal | Can the player recognize when to switch?

**Pending review.** Phase 6 forecast 9.47% switches against two reserved local bots and observed 3.40% after game weighting. The aggressive reference made no eligible voluntary switches. The 1,398 switch examples came from a single opponent. Switch estimates beat the frequency control on that one opponent and lost to it on the pooled reserved panel. Treat this as a failure of transfer that deserves a focused test. The Phase 6 test set is now historical evidence.

| Step | ML · six sessions | Systems · four sessions | Decision to make |
|---|---|---|---|
| 7A. Isolate the error | 2. Measure move-versus-switch calibration by early turn, exposure and switch opportunity on development data | 1. Freeze a reference panel spanning several voluntary switching rates. Keep public evidence separate from private target eligibility | If only one style supplies switches, improve the test population before comparing models. |
| 7B. Test a separate probability | 2. Predict move vs switch separately, then rank the legal response families conditional on that event. Compare against fixed frequency, calibrated base and the Phase 6 blend | 1. Record and reproduce both probabilities and the resulting eight-way distribution on identical snapshots | Require lower switch Brier than frequency and the blend, retained eight-way quality and enough changed choices to justify a live comparison. |
| 7C. Test the playing effect | 2. Freeze the winning development forecast. Vary only the forecast in the same planner and compare with tactics on a new balanced schedule | 2. Use a single bounded ledger, keep all caps, and expose the forecast breakdown and latency in the replay | Require a positive paired lower limit for a strength claim and report p95, invalid actions and failure rates. Retain the simpler player if the gain is unclear. |

Separately preserve the turn-cap example as a regression case for future tactical work. It was gated out of search. Changing tactics during the forecast comparison would obscure what produced the result.

## What earns a change of default

Require a measurable benefit over a strong, cheap tactical player on new local teams. A forecast improvement is useful on its own. It becomes a playing improvement only if the bot makes different choices that score better in fresh matches. Keep the [historical experiments](PHASE-3E-TO-4C-STATUS.md) and their weaker results visible.

Keep the local, CPU-first path. Add a durable queue only if measured throughput or recovery needs justify one. Cloud hosting, public play and a new generation require separate decisions. None is needed for the recorded explanation or the score comparison.

## Original Phase 1 protocol

Use only retained V4 manifests. Keep both perspectives and every decision in their
original whole-battle partitions (108 fit, 36 validation, 288 retrospective test).
These battles have been analyzed previously. No unseen-team or human claim.
Use verified natural completions only. Predict an outright win from the observer's
pre-decision state, with draws counting as non-wins. Weight each battle equally,
each side equally within it, and each decision equally within a side.

Compare training prevalence, logistic regression and a 32/16 ReLU multilayer
perceptron on identical inputs. Full-batch AdamW on CPU, seed 42, learning rate
0.01, weight decay 0.01, maximum 120 epochs per model. Keep the earliest lowest
validation log loss. Save and reload both before reading test outcomes. Report
log loss (primary), Brier score, calibration, turns 1–10, 11–25 and 26+, and
1,000 paired whole-battle bootstrap draws for the neural minus linear difference.
Retain negative results. A position value describes play under the recorded
policy mixture. It cannot rank unplayed actions by itself.
