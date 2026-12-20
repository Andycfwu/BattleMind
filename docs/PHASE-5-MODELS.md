# Phase 5 | Model card and development evidence

[Campaign overview](PHASE-5-STATUS.md) · [Learning protocol](PHASE-5-LEARNING.md) · [Decision example](PHASE-5-WALKTHROUGH.md) · [Commands and provenance](PHASE-5-REPRODUCIBILITY.md)

## Intended use

Estimate game score and the distribution over eight intended response classes from an observer's Gen 1 OU position. The models assist a local research player using frozen weights. They have no person-specific features. Both predictors share the [61-coordinate representation](../src/battlemind/planning/models.py), including visible HP on its original scale before conversion into fractions, counts of unrevealed slots, active matchup and status, public boosts, estimated attack potential, known moves and recent switch indicators. An opponent's hidden information is unavailable at inference. Unseen exact moves and individual players are outside the target.

A position includes only the observation at the time of the request. The [offline join](../diagnostics/phase5_data.py) verifies both decision IDs and both snapshot hashes against adjacent reciprocal engine commitments. Genuine move-versus-switch choices produce reply targets. An unseen switch destination can supply an offline class without becoming a player feature. The outcome target requires an audited terminal and two living actives at that request. Neutral speed and damage estimates are approximations. Historical private logs never enter the detached worker or forecast models.

## Development data and fit

| Source | Fit games | Validation | Excluded | Reply rows before split |
|---|---:|---:|---:|---:|
| 3E | 260 | 28 | 0 | 18,068 |
| 4A | 336 | 48 | 0 | 22,140 |
| 4B including balance | 499 | 76 | 1 cap | 35,132 |
| 4C | 516 | 60 | 0 | 33,860 |
| New fit packs | 175 | 16 | 1 quarantine | 10,062 |
| Total | 1,786 | 228 | 2 | 119,262 |

137,070 value and 106,345 reply rows were used for training. Validation has 16,294 and 12,917 respectively. Weight a game equally, then divide its mass over represented observers and their eligible decisions. Keep both sides and all turns in the same four-game assignment block. The validation split shares teams and policies with the fit split. Final roster and strategy transfer use separately collected data.

The MLPs have 64 and 32 hidden units with SiLU. Value has one sigmoid output. Reply uses an eight-class softmax. The ensemble averages logits across seeds 51–53. These are separate training runs within each ensemble, with one frozen ensemble per task evaluated. Validation chose epochs 11, 9 and 12 for value and 12 for each reply network. Both neural temperatures are 1.0. The linear controls and material-only model each use one fit with the same optimizer budget, with temperatures .75 for the value controls and .875 for reply. All gradients were finite and below the configured norm threshold of 2. The [trainer](../diagnostics/phase5_fit.py) checked identical validation predictions after JSON reload, before search.

The two ensembles add 18,243 and 18,936 parameters to the previous actor. Their weight files together occupy 1,221,463 bytes in JSON. They use CPU execution. Search also depends on the original actor, the tactical logic, fit-only public move evidence, and the official engine. The 37,179 count covers just the two new ensembles.

## Validation

| Task | Model | Log loss ↓ | Brier ↓ | Top-1 ↑ |
|---|---|---:|---:|---:|
| Score | Constant | .69315 | .24890 | — |
| Score | Material, linear | .53451 | .17879 | — |
| Score | Full, linear | .50814 | .16919 | — |
| Score | Full, neural | .48484 | .16099 | — |
| Response | Class frequencies | .99103 | .44278 | 73.51% |
| Response | Full, linear | .63523 | .31875 | 78.35% |
| Response | Full, neural | .50790 | .26426 | 81.68% |

Neural minus full linear log loss was −.02330 [−.04017, −.00619] on score and −.12733 [−.14035, −.11473] on response. These are selection-set diagnostics from 2,000 paired block resamples. The ensemble uses three seeds against a single linear fit. The experiment cannot separate the ensemble advantage from the effect of nonlinear features. The weighted response-class frequency baseline was already strong. Switch prevalence was 7.46% and neural switch Brier was .04004 versus .06906 for frequencies. The residual “other” class had zero validation examples.

## Live development checks

Three frozen earlier players each faced Random and Max Base Power for 24 games apiece. 3B and tactical each went 45/3/0, and integrated went 46/2/0. All three swept Random. This is a weak-opponent sanity check. Seven Random games had unknown suffixes covering 162 intentions. None supplied training targets.

For search selection, every variant played the same 144 assignments against V2 and V5. The distributions of simulated replies differ across methods. Shared seeds govern policy choices and synthetic draws only. Real Showdown trajectories differ.

| Variant | W/L/D | Score | vs V2 | vs V5 | p95 all requests |
|---|---:|---:|---:|---:|---:|
| Tactical | 94/48/2 | 65.97% | 65.28% | 66.67% | 2.29 ms |
| One turn, flat classes | 93/48/3 | 65.63% | 63.19% | 68.06% | 16.89 ms |
| One turn, predicted classes | 96/47/1 | 67.01% | 64.58% | 69.44% | 16.97 ms |
| Two-turn tree | 102/42/0 | 70.83% | 76.39% | 65.28% | 25.52 ms |

Both learned candidates passed the latency and scored-game gates. The predeclared rule locked the tree. Its estimated margin over the one-turn learned version was +3.82 points [−5.90, +12.85]. One-turn learned minus one-turn flat was +1.39 [−5.90, +9.03]. These results leave the incremental value of learning a response distribution uncertain. The tree and one-turn search allocate different numbers of hypotheses per action. Selection does not isolate the effect of depth.

## Familiar-team transfer

With selection frozen, each candidate played 96 games on the original four teams. The four opponents were V2, V5, Tempo and Pivot. Results in that order were

| Player | W/L/D | Score | V2 | V5 | Tempo | Pivot |
|---|---:|---:|---:|---:|---:|---:|
| 3B | 51/45/0 | 53.13% | 62.50% | 41.67% | 54.17% | 54.17% |
| Tactical | 59/37/0 | 61.46% | 75.00% | 50.00% | 45.83% | 75.00% |
| Integrated | 53/43/0 | 55.21% | 62.50% | 58.33% | 37.50% | 62.50% |
| Tree | 59/36/1 | 61.98% | 62.50% | 64.58% | 66.67% | 54.17% |

Tree minus tactical was **+0.52 percentage points [−9.90, +11.46]**. One draw supplied the difference. The 24 games per opponent and player are too few to rank individual matchups reliably. No transfer game was pooled with the sealed result or used for further tuning.

Sources under `runs/planning-5-1/` include `learn/freeze.json`, `learn/partitions.json`, `learn/trace.json`, `learn/validation.json`, `anchors/metrics.json`, `selection/metrics.json`, `choice.json` and `transfer/metrics.json`.

## Held-out forecast quality

[Training traces](phase5/training.json) · [Validation](phase5/validation.json) · [Held-out metrics](phase5/heldout.json) · [Evaluation code](../diagnostics/phase5_quality.py)

Both perspectives of the same 2,302 scored games contributed 194,332 value positions and 146,575 verified reply labels. The [scorer](../diagnostics/phase5_scores.py) weights games equally. For the reply task Brier is the sum of squared errors across all eight classes. Value uses a single squared error with a soft target of .5 for a draw. Log loss uses natural logs. Losses can be compared **within** a task on the same positions. No search candidate was chosen using these results.

| Task | Model | Log loss ↓ | Brier ↓ | Top-1 ↑ |
|---|---|---:|---:|---:|
| Score | Constant | .69315 | .24772 | — |
| Score | Material, linear | .51601 | .17063 | — |
| Score | Full, linear | .48837 | .16010 | — |
| Score | Full, neural | **.45629** | **.14956** | — |
| Reply | Class frequencies | 1.03637 | .47047 | 71.42% |
| Reply | Full, linear | .72476 | .36584 | 74.59% |
| Reply | Full, neural | **.65691** | **.33472** | **76.68%** |

Neural minus full linear log loss was −.03209 [−.03707, −.02727] on score and −.06786 [−.07372, −.06221] on reply. The intervals use 2,000 paired resamples of whole four-game blocks within the evaluation set, keeping each game's two perspectives together. There were 576 blocks. Opponent and team repeats limit generalization. The reply model lost ground from validation (.50790) to the held-out panel (.65691). The mix of policies, situations and teams changed at the same time.

The final record has 214,977 decisions. Removing 1,215 from capped games and 19,430 forced or missing-active positions leaves the value rows. Reply evaluation additionally excludes 22,630 moves and 3,295 switches without a genuine choice, 20,948 engine actions and 884 unverified or unpaired positions. The last category includes both sides of unsupported joins. It can exceed the number of unknown commitment labels. These restrictions can change the state distribution being scored. Observed reply labels included 1,216 switches to known reserves, 5,169 to new reserves, 93,227 attacks, 3,176 trades, 19,307 heals, 20,567 status actions, 3,913 setups and zero examples of “other”. Performance on that residual class is unknown.

### Are the forecasts calibrated?

Each row is a fifth of the probability range. Entries are unweighted support followed by game-weighted average forecast → observation. Response confidence refers to the top class. All class and switch bins, including those of each baseline, are available in [heldout.json](phase5/heldout.json).

| Range | Value → mean game score | Reply confidence → accuracy |
|---|---|---|
| 0–20% | 44,135 · .0832 → .0778 | no support |
| 20–40% | 33,612 · .2986 → .3262 | 4,439 · .3636 → .3332 |
| 40–60% | 38,201 · .5018 → .4988 | 27,206 · .5137 → .4905 |
| 60–80% | 33,702 · .6979 → .6907 | 35,684 · .7051 → .6115 |
| 80–100% | 44,682 · .9149 → .9253 | 79,246 · .9415 → .8972 |

### Where the reply model breaks down

For these two rows, use **only the evaluated player's observation** to forecast a fixed reference's response. Sum the two switch probabilities before filtering by any synthetic menu. In the full table above, observer B is also forecasting the candidate's behavior. These scopes answer different questions.

| Opposing panel | Games | Value rows | Value log loss, neural / linear | Reply rows | Reply log loss, neural / linear | Mean switch forecast / actual | Switch Brier, neural / frequency |
|---|---:|---:|---:|---:|---:|---:|---:|
| V2 and V5 | 1,152 | 52,643 | .45300 / .48709 | 35,287 | .54515 / .62652 | 6.29% / 6.03% | **.04100** / .05696 |
| Tempo and Pivot | 1,150 | 44,523 | .45649 / .48513 | 35,456 | .66068 / .67845 | 7.55% / 1.90% | .03736 / **.02211** |

![Switch calibration against familiar and reserved opponents](phase5/calibration.svg)

Against the reserved opponents, the model's most confident switch bin averaged **87.5% forecast and 23.0% observed** over 267 eligible decisions after weighting. Even top-class accuracy fell below the frequency baseline (76.07% vs 77.29%) on this panel. Multiclass log loss still improved. The model can assign useful probability to attacks, recovery and other alternatives while anticipating too many switches. It saw a different distribution of opponent behavior during development. These subgroup observations do not establish why a specific battle was won or lost.

### What happens on requests that actually used the tree?

Of 8,323 search requests, 70 came from the capped game. For 8,253 supported positions across 575 scored games, the value forecast after backing up the chosen action had log loss .49479 vs .50889 before looking ahead. The paired change was −.01410 [−.02059, −.00731]. Brier moved from .16971 to .16428. This is a check against the outcome actually observed after choosing that action. An unplayed action has no observed target. The comparison cannot prove improved move ranking.

953 opposing moves lacked a genuine choice and 13 responses were unpaired or unverified, leaving 7,287 reply targets. Neural reply log loss was .56797 vs .61823 linear and .85998 frequency. Neural switch Brier .03448 trailed frequency .03113 even here. Recomputing the logged reply forecasts in batches differed by at most 4.77 × 10⁻⁷ in any probability, within the 10⁻⁵ float32 tolerance. Per-cell action replay also passed. The frozen [primary battle test](PHASE-5-STATUS.md#how-much-evidence-is-there-for-search) remains inconclusive.
