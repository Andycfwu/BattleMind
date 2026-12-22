# BattleMind ML and systems roadmap

**9B.1** · [Startup readiness](PHASE-9B1-STATUS.md). All 48 local starts, 96 WebSocket checks and teardowns passed without battles. The [fresh study](PHASE-9B1-EXPERIMENT.md) passed preparation only. The learning question is still open.

**9B** · [Strategy experiment stopped](PHASE-9B-STATUS.md). A server readiness timeout blocked the 33rd cell after 768 audited games. The partial sample yielded 709 usable interventions. No model was fit and the learning gate remains unevaluated. Keep 9C reserved.

**9A.2** · [Detached simulation throughput](PHASE-9A2-STATUS.md). The new qualification passed all seven gates. The paired simulation benchmark took 28.31% less time with identical outputs. All 192 fresh games audited at 20.86 s per block. A separate 9B study can now test whether learning when to override search improves play. No training ran.

**9A.1** · [Throughput qualification](PHASE-9A1-STATUS.md). All 192 fresh games passed replay. Mean audited time was 41.28 s per 24 games against 39.94 s required. The new qualification is consumed. 9B and 9C remain on hold.

**After 9A** · [Strategy learning review](STRATEGY-LEARNING.md) · [Pilot results](PHASE-8F-9C-STATUS.md) · [Timing investigation](PHASE-9A-REPRODUCIBILITY.md). The 192-game pilot completed. Its cost gate held 9B and 9C. No learned override or promotion.

**60% ML / 40% systems engineering** is a planning split for each phase. For every ten sessions, aim for six on models, experiments and error analysis, and four on data integrity, performance and tooling. The percentages describe priorities. Actual hours were not tracked.

BattleMind has 64 earlier local Gen 1 OU rosters plus 16 validated lineups reserved for 9C. Twelve were reserved for Phase 5 and a different twelve for Phase 6. Four new rosters debuted in Phase 8C. Each evaluation has its own teams and opponents. Compare players within a single schedule. The older cross-encounter **V6** acceptance and terminal-v2 lifecycle smoke remain incomplete and separate from these phases.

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

## Phase 7 | Can the player recognize when its opponent will switch?

**[7A and 7B complete](PHASE-7-STATUS.md). [7C offline comparison complete](PHASE-7C-STATUS.md). [7D offline result](PHASE-7D-STATUS.md). [7E ranking comparison](PHASE-7E-STATUS.md). Live evaluation remains on hold.** Phase 6 forecast 9.47% switches against two reserved bots and observed 3.40%. All 1,398 switch examples came from one opponent. Phase 7 measures a different mixture of familiar opponents. Its five-reference panel had a 6.11% switch rate. Keep the earlier result as historical evidence of a transfer problem.

| Step | ML · six sessions | Systems · four sessions | Evidence and decision |
|---|---|---|---|
| 7A. Isolate the error | 2. Compare timing, exposed attacks and public bench opportunities | 1. Verify 360 fresh games, preserve exclusions and check five fixed references | Four styles supplied 475 switches. The model still overpredicts Tempo and underpredicts Moderate. |
| 7B. Estimate switch probability | 2. Fit a binary network and compare with state-only, frequency, calibrated base and Phase 6 | 1. Reproduce joint forecasts and compare legal choices on frozen snapshots | Brier fell 9.16% versus the blend, but only 0.625% of replay choices changed. The [predeclared criteria](PHASE-7-PLAN.md) held back 7C. |
| [7C. Probability-weighted search](PHASE-7C-STATUS.md) | 2. Compare branch weighting against 48 independent samples per candidate | 2. Enforce identical per-request transitions, audit legal replay and publish paired block statistics | Weighting increased utility MSE 68.7%. Keep the original sampler. A playing comparison remains on hold. |
| [7D. Action-value network](PHASE-7D-STATUS.md) | Distill simulated action values and compare a 50/50 blend with a simpler half-strength search adjustment | Replay identical planner outputs, freeze JSON weights and audit game and snapshot separation | Utility MSE fell 31.7%. Decision improvement remains inconclusive. Keep the original sampler. |
| [7E. Learning to rank](PHASE-7E-STATUS.md) | Learn pairwise preferences over the 7D targets | Compare four methods with identical simulations, audit frozen outputs and report paired uncertainty | Regret fell versus original search. The difference from half search and 7D is inconclusive. |
| [7F. Independent validation](PHASE-7F-STATUS.md) | Test four frozen methods on 960 separate games and 535 close decisions | Freeze both samples, audit 5,624 choices and resample shared matchups | 7E beat original and half on regret. Its advantage over 7D remains unproven. |

[Post-hoc diagnosis](phase7/attribution.json) found that 53% of the Brier gain came from bypassed requests. On 1,205 searched requests in the replay sample, 190 reply histograms and 151 action score vectors changed, producing 18 changed choices. 7C found that covering every rare switch sacrifices accuracy elsewhere. 7D preserved all move samples. 7E changed only 13 one-turn choices versus 7D. The close-decision subset contained just 34 positions. 7F increased that to 535. The two models still picked the same action on 507 of them. Keep the original Phase 6 turn cap as a [separate tactical regression](../tests/test_phase7_switching.py).

## Phase 8 | Live transfer

[8A and 8B complete](PHASE-8AB-STATUS.md). 7D reproduced the archived decisions and influenced 54 of its 96 fresh games. It had the highest observed score. The paired intervals against half search and tactical play both include zero. Keep tactical as default. Phase 7E remains offline.

| Phase | ML objective | Systems objective | Decision |
|---|---|---|---|
| 8A | Preserve 7D one-turn scoring and protected routes | Opt-in live adapter, paired traces and frozen replay | 4,606 parity checks passed |
| 8B | Measure gains against two controls | Balanced schedule, replay audits and portable statistics | 288/288 scored. Superiority inconclusive |
| [8C](PHASE-8CD-STATUS.md) | Cross familiar and unfamiliar teams and bots | 384 scored games with balanced roles and team assignments | Both won 28/48 on new teams against new bots |
| [8D](PHASE-8CD-STATUS.md#8d--why-thunder-wave) | Trace extra status choices and losses | Observer replay, event windows and 48 hypothetical replies per candidate | No evidence for a blanket Thunder Wave penalty |
| [8E](PHASE-8E-STATUS.md) | Calibrate forecasts against a scalar control with held-out packs | Frozen 384-game panel with same-position interventions | Endgame log loss down 5.1% vs original. No demonstrated battle gain |
| [8F](PHASE-8F-9C-STATUS.md) | Measure support and simulated sensitivity | Audit 480 archived games and legal menus | 425 opportunities, passed |
| [9A](PHASE-9A-REPRODUCIBILITY.md) | Randomize one disagreement per eligible game | Audit 192 games, 12,017 choices and costs | 173 usable assignments. Timing held advancement |
| [9B](PHASE-8F-9C-PLAN.md) | Learn a conditional override from outcomes | Separate fit, threshold selection, test and exploration | Offline code and synthetic tests only. Zero real fits |
| [9C](PHASE-8F-9C-PLAN.md) | Compare a frozen rule to 7D and tactical | Reserve held-out lineups and two new opponents | Offline code only. Zero games |

Keep tactical as the default. The next engineering target is reducing mean time per fully audited 24-game block from 43.21 s to below 39.94 s. Require exact decisions and replay parity on retained data before a separately authorized live qualification. The hold is permanent for this campaign. Pilot outcomes cannot supply training or selection examples.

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
