# Phase 6 | Does a better forecast make search worth it?

[Roadmap](ML-SYSTEMS-ROADMAP.md) · [Plan](PHASE-6-PLAN.md) · [Training](PHASE-6-LEARNING.md) · [Method](PHASE-6-METHOD.md) · [Watch turn 7](PHASE-6-WALKTHROUGH.md) · [Commands and evidence](PHASE-6-REPRODUCIBILITY.md)

**Phase 6A–6F complete. Keep the tactical player as the practical choice.** Adaptive search scored **56.96%** against four local Gen 1 OU bots. The Phase 5 tree scored **55.56%** on the same schedule. Adaptive cut 95th-percentile decision time by **47.6%**. Its playing advantage remains uncertain. The tactical player scored 54.51% with p95 latency of just 2.46 ms.

![Lower log loss is better. The battle score interval for adaptive minus tree includes zero.](phase6/comparisons.svg)

## Forecasting on identical positions

The primary ML test used **45,834 eligible replies in 1,728 games** against the two new bots. All eight forecasts were recomputed from the same player-A snapshots across all six players. Each game gets equal weight, spread over its eligible decisions. The forecast describes the next intended action family before conditioning on any sampled opponent team. Actual live search masks responses in a hypothetical legal menu.

**Eight-way reply log loss fell 16.0%** from .88784 to .74541. Adaptive minus original was −.14244 nats [−.15019, −.13425] using 2,000 paired resamples of 432 whole blocks. The eight-class Brier difference was −.06034 [−.06369, −.05710]. Lower is better for both. The simple calibration step alone accounted for .09675 of the log-loss reduction. The additional gain over that step was .04569 [.04072, .05083]. All six generating players had lower loss under the blend than under the old forecast.

| Forecast | Log loss ↓ | Multiclass Brier ↓ | Top choice | Confidence ECE ↓ | Switch Brier ↓ |
|---|---:|---:|---:|---:|---:|
| Fit frequency | 1.07072 | .48373 | 70.35% | .00914 | **.03445** |
| Public counts | 1.06651 | .48071 | 71.74% | .10819 | .03842 |
| Phase 5 | .88784 | .44937 | 68.84% | .12969 | .05550 |
| Calibrated base | .79110 | .41320 | 70.05% | .03137 | .04512 |
| State residual | .75124 | .39047 | 72.45% | .04619 | .04707 |
| GRU with history erased | .77460 | .40455 | 70.94% | .03324 | .03973 |
| GRU | **.73021** | **.37724** | **73.57%** | .03741 | .04794 |
| Adaptive blend used in play | .74541 | .38903 | 72.34% | .03664 | .04503 |

**The history signal helped overall.** The sequence model reduced loss by .02103 [.01561, .02687] versus the smaller state control and by .04438 [.03543, .05389] versus its own blank-history variant. The unblended GRU beat the live mixture by .01520 [.01236, .01802] but had worse binary switch Brier. It remained an offline control. No new player was selected from these scores.

**The switch target missed.** The adaptive model predicted a 9.47% switch probability against a 3.40% game-weighted observed rate. There were 1,398 switches in the raw 45,834 examples. Switch Brier improved .01046 over Phase 5 but was **.01058 worse** than the fixed 7.38% training prior [+.00849, +.01275]. There was little difference versus calibration alone [−.00042, +.00022]. This is a different result from the broader eight-way test.

| Target | Eligible | Observed switch | Predicted switch | Adaptive / frequency switch Brier | Old / adaptive reply loss |
|---|---:|---:|---:|---:|---:|
| Pressure | 20,350 | 0.00% | 9.73% | .03283 / .00544 | .9333 / .7554 |
| Counter | 25,484 | 6.81% | 9.21% | .05724 / .06347 | .8424 / .7355 |
| V2 | 24,642 | 8.66% | 8.10% | .05580 / .07925 | .5581 / .5463 |
| V5 | 27,388 | 6.16% | 8.41% | .04395 / .05797 | .6189 / .5806 |

Pressure contributed **zero verified voluntary switches within this eligible subset**. Its [rules](../src/battlemind/planning/panel.py) strongly discourage ordinary pivots. Replacement, disabled and other unsupported requests can still involve switches. All 1,398 reserved switch targets came from Counter. Pooling the four opponents would obscure the reserved-panel failure. A model that reliably ranks attacks can still be too willing to anticipate a switch.

## When the forecast failed

| Reserved turn | Examples | Original loss | State loss | GRU loss | Adaptive loss | Predicted / actual switch |
|---|---:|---:|---:|---:|---:|---:|
| 1 | 1,728 | 1.5169 | 1.0581 | 1.0658 | 1.2647 | 16.84% / 0.00% |
| 2–10 | 14,385 | .9397 | .7861 | .7864 | .7825 | 14.07% / 5.41% |
| 11–25 | 16,912 | .7495 | .6556 | .6507 | .6587 | 5.76% / 2.79% |
| 26+ | 12,809 | .6924 | .6307 | .5227 | .5584 | 3.20% / .85% |

On turn 1 the blend has no history and uses the calibrated base. Just 526 games contributed eligible examples past turn 25. The apparent late advantage is conditional on getting there. In 575 examples with predicted switch probability between .5 and .6, the mean prediction was 54.45% and observed frequency 19.41%. Only 27 examples fell in .8–.9 and none in .9–1. See [all supported bins, arm breakdowns and visit counts](phase6/quality.json). Expected calibration error (ECE) weights each nonempty bin's absolute prediction gap by its mass. The low frequency-control ECE illustrates how a nearly constant forecast can have good average calibration and little discrimination.

The lowest and highest thirds of seed disagreement had 15,278 examples each. Adaptive loss rose from .3313 to 1.1337 and accuracy fell from 90.98% to 52.77%. Entropy showed a similar gradient. This identifies difficult positions, without establishing that spending more computation there will help. The frozen outcome model had log loss .46938, Brier .15410 and ECE .00938 on 252,878 ordinary move-request positions from both sides of 3,455 completed games. It forecasts recorded game scores. That test cannot establish how well it values unplayed alternatives.

**Coverage.** Of 281,926 final decisions, 607 came from the capped game and 28,441 were outside move requests with both actives. For the reply target, 25,671 engine actions, 19,028 move choices and 5,822 switches lacked a genuine choice. Another 1,804 observations were unverified or unpaired. This leaves 200,553 paired targets across both views, including 97,864 for player A. An uncertain label can affect its counterpart's target as well. Missingness can depend on the actions taken.

The [forecast replay](../diagnostics/phase6_quality.py) checked all 25,485 searched requests before hypothetical menu masking, including those without labels. Largest absolute probability difference was 5.37 × 10⁻⁷ or less, within the 10⁻⁵ bound. Of 8,737 adaptive searches, 7,896 had eligible targets. On the 3,924 eligible reserved-opponent searches made by adaptive, its loss was .71988 versus .85580 for the old forecast on those same positions. This subset follows the chosen policy and gate, so the main test includes all eligible requests.

## Competitive test

Each player received 576 assignments, 144 per opponent. The twelve reserved teams form three packs of four. Both team assignments and both physical sides appear for each pair in each cycle. Policy seeds do not control the engine's random draws. Local score is wins plus half the draws divided by scored games. The outright percentages have descriptive Wilson limits. Timing begins after snapshot construction and includes the synchronous simulation calls. It excludes transport, command resolution and disk logging. All decision timings include capped games.

| Frozen player | W / L / D | Scored | Outright wins [95%] | Score | p50 / p95 / p99 ms |
|---|---:|---:|---:|---:|---:|
| 3B imitation | 167 / 403 / 6 | 576 | 28.99% [25.44, 32.83] | 29.51% | 1.53 / 2.18 / 2.67 |
| 4A tactical | 312 / 260 / 4 | 576 | 54.17% [50.08, 58.19] | 54.51% | 1.73 / 2.46 / 3.04 |
| 4C integrated | 292 / 275 / 9 | 576 | 50.69% [46.62, 54.76] | 51.48% | 2.58 / 3.68 / 4.38 |
| Phase 5 tree | 319 / 255 / 2 | 576 | 55.38% [51.30, 59.39] | 55.56% | 2.09 / 26.56 / 29.94 |
| Calibrated tree | 327 / 244 / 5 | 576 | 56.77% [52.69, 60.76] | 57.20% | 2.10 / 28.49 / 32.16 |
| Adaptive search | 323 / 243 / 9 | 575 | 56.17% [52.09, 60.18] | 56.96% | 2.09 / 13.91 / 26.15 |

The [predeclared comparison](PHASE-6-PLAN.md) averages differences equally across 12 pack × opponent groups. One cap makes the estimate slightly different from subtracting raw percentages. Resampling paired four-game blocks gives the following 95% intervals in percentage points. Pairing balances assignments and leaves engine randomness unmatched. These are separate games against common opponents, not direct head-to-head victories.

| Contrast | Estimate | 95% interval |
|---|---:|---:|
| **Adaptive minus Phase 5 tree, primary** | **+1.43** | **−3.25 to +6.12** |
| Adaptive minus tactics | +2.47 | −2.17 to +7.20 |
| Adaptive minus calibrated tree | −0.22 | −5.21 to +4.77 |
| Calibration alone minus tree | +1.65 | −3.12 to +6.25 |
| Adaptive minus integrated | +5.51 | +0.30 to +10.75 |
| Adaptive minus imitation | +27.47 | +22.14 to +32.64 |

All other comparisons are descriptive. Resampling the 18 distinct pairs across opponents and cycles together gives −1.17 to +4.20 for adaptive minus tree. Cycle estimates were +2.88 and 0.00. Omitting one pack gives +0.65 to +2.80. Worst and best treatment of the one missing result give +1.30 to +1.48 before sampling uncertainty. The main estimate excludes that game.

**Default decision.** Completion, legality, the missing-game sensitivity and the all-request p95 target passed. Both lower interval limits versus tree and tactics fell below zero. The gain over tactics missed five points. No player reached the 65–70% overall stretch goal. The calibrated tree had the highest observed score and was slowest at p95. The comparison cannot establish its superiority.

## Where the score changed

| Player score | Familiar V2 | Familiar V5 | New Pressure | New Counter |
|---|---:|---:|---:|---:|
| Imitation | 35.76% | 32.29% | 22.22% | 27.78% |
| Tactics | 61.46% | 57.29% | 51.04% | 48.26% |
| Integrated | 63.89% | 54.51% | 45.83% | 41.67% |
| Tree | 67.71% | 52.78% | 47.57% | 54.17% |
| Calibrated | 65.97% | 59.72% | 52.78% | 50.35% |
| Adaptive | 68.53% | 62.15% | 50.35% | 46.88% |

The adaptive player scored **65.33% against familiar references** and **48.61% against the two new ones**. Its adjusted edge over the tree was +5.12 points [−1.47, +11.69] on familiar opponents and −2.26 [−9.03, +4.51] on reserved opponents. Counter is the most concerning row. This split has just two opponents per group, so there is no reliable conclusion about a population of unseen players.

All 60 rosters passed the official validator. The final twelve have no more than four species or four exact sets in common with any of the earlier 48. All 22 species and all 45 distinct sets on those twelve rosters already occurred somewhere among the 48. This tests new combinations. It cannot establish transfer to unfamiliar species, new movesets, human opponents, the ladder or another generation. The new references were authored locally and share mechanics helpers. No Metamon policies played. The Phase 5 score of 62.43% came from a different panel and does not measure a regression here.

## Search cost and decisions

| Route | Choices | Searched | Simulated transitions | Changed vs tactical leader | p95 when searching | Decisions per policy second |
|---|---:|---:|---:|---:|---:|---:|
| Tree | 23,633 | 8,410 | 123,699 | 1,380 | 28.70 ms | 108.4 |
| Calibrated | 22,923 | 8,338 | 122,625 | 1,390 | 30.73 ms | 99.1 |
| Adaptive | 24,247 | 8,737 | 55,584 | 1,409 | 24.27 ms | 189.9 |

Adaptive searched 36.0% of requests. It used 3,148 light, 4,643 broad and 946 deep searches. Its 15,510 direct decisions took 2.53 ms at p95. The 20 ms target applies across all requests. Deep work still makes the slow tail important. Transitions per searched request fell from 14.71 to 6.36 on different trajectories. The more controlled [same-position comparison](PHASE-6-LEARNING.md) saved 54.5% of transitions.

Search changed 5.81% of all adaptive decisions and 16.13% of those searched. There were 870 move-to-move changes, 354 switches replaced with moves, 123 moves replaced with switches and 62 changes of switch destination. History contributed nonzero weight in 8,106 searches. The downside cost was positive for at least one candidate in 5,659, yet changed the chosen action in only **41 of 8,737** searches. This is an arithmetic comparison with the cost removed on identical sampled positions. It provides no separate estimate of wins caused by the penalty.

## Failure accounting

All 3,456 final slots were used once. There were 3,455 scored completions, including 35 draws, and **one 300-turn cap**. Zero invalid actions, crashes, timeouts, cancellations, missing games, quarantined outcomes or failed cleanups. The [postgame reporting interruption](PHASE-6-REPORT-REPAIR.md) after 120 games is retained separately. All five affected cells were checked from the original evidence. The remaining 3,336 assignments were previously unused.

The cap was `0-reserve3-gen1-heuristic-plan-adaptive` match 11. In the last 60 player-A decisions the direct policy chose Reflect 20 times, Thunder Wave 19 times, Recover once and a switch 20 times. V2 repeatedly selected Agility or Thunder Wave. A displayed boost or volatile condition blocked search throughout that stretch. Additional search depth would not reach these decisions under the present gate. The cap is excluded from outcome and forecast scores. Cleanup receives no credit.

Across 281,926 final decisions, 280,732 intended choices were verified. The other 1,194 in 21 games remain unknown after engine choice or sequence mismatch. Their labels cannot become targets. Terminal outcomes are independently verified. All 594 final wrapper warnings matched the existing Gen 1 annotation rule. No unexpected warnings. The 288 development games had 19,783 decisions, 14 unknown intentions in one game and 16 recognized warnings. The earlier historical V6 acceptance, REINFORCE and terminal smoke conclusions are unchanged.
