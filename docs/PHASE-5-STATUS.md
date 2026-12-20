# Phase 5 | Neural search and competitive generalization

[Decision walkthrough](PHASE-5-WALKTHROUGH.md) · [Model card and calibration](PHASE-5-MODELS.md) · [Commands, resources and provenance](PHASE-5-REPRODUCIBILITY.md)

[Plan](PHASE-5-PLAN.md) · [Supervised learning](PHASE-5-LEARNING.md) · [Search and assumptions](PHASE-5-SEARCH.md) · [Secondary diagnostics](PHASE-5-ANALYSIS.md) · [Ledger specification](../configs/phase5.json)

**5A–5F complete. Keep the tactical player as the practical choice.** A shallow tree scored 62.43% on twelve held-out rosters against four local opponents. Its tactical control scored 59.11%. The adjusted difference was **+3.32 percentage points** with a paired 95% interval of **−1.34 to +8.14**. Search changed real decisions, cost about 11× as much at p95 and fell short of the predeclared evidence standard. No defaults changed.

The strongest ML result is better forecasting. Compared with linear controls on identical held-out positions, neural ensembles reduced log loss by **6.6% for game score and 9.4% for opponent reply**. The reply model overpredicted switching against the two new bots. See the [calibration breakdown](PHASE-5-MODELS.md#where-the-reply-model-breaks-down).

![The primary interval crosses zero. Tactics and the integrated player both outscore direct imitation.](phase5/scores.svg)

## Reproduce the result locally

From a checkout with BattleMind installed editable and NumPy, run this read-only command. No server, private journals, PyTorch models or new games are needed.

~~~powershell
.\.venv\Scripts\python.exe -B -m diagnostics.phase5_report --blocks docs/phase5/blocks.csv
~~~

The [900 aggregate blocks](phase5/blocks.csv) include all 3,600 scheduled results. W/L/D award 1/0/0.5, C is a turn cap and Q a quarantined terminal. The [reporter](../diagnostics/phase5_report.py) checks every slot against the schedule before computing scores and uncertainty. Add `--chart FRESH.svg` to render a new copy. The [regression test](../tests/test_phase5_report.py) verifies the CSV digest and reproduces the figure. This check starts with outcomes. Full policy and terminal audits require the original files.

## Fresh competitive results

Each player received the same 576 assignments, with both team directions and both player positions. Score divides wins plus half the draws by completed games. Win fractions count only outright wins. Both exclude caps. Wilson limits describe individual arms. The primary uncertainty comes from the paired schedule.

| Frozen player | W/L/D | Caps | Outright wins [Wilson 95%] | Score | p50 / p95 / p99 ms | Total decision seconds |
|---|---:|---:|---|---:|---:|---:|
| 3B imitation | 180/387/9 | 0 | 31.25% [27.60, 35.15] | 32.03% | 1.50 / 2.15 / 2.74 | 39.30 |
| Tactical | 338/233/5 | 0 | 58.68% [54.61, 62.63] | 59.11% | 1.70 / 2.41 / 3.04 | 40.92 |
| Integrated 4C | 314/260/1 | 1 | 54.61% [50.52, 58.63] | 54.70% | 2.44 / 3.49 / 4.43 | 58.89 |
| Two-turn tree | 356/213/6 | 1 | 61.91% [57.88, 65.79] | **62.43%** | 1.94 / 26.08 / 30.33 | 215.84 |

Decision times include the detached engine work inside the client, excluding live transport, server resolution and replay. The median is low because the planner defers to tactics on many requests. Tactical earned 8.32 game points per policy second, the tree 1.66. These ratios depend on game length and the particular machine.

| Reference | 3B score | Tactical W/L/D | Tactical score | Integrated score | Tree W/L/D | Tree score |
|---|---:|---:|---:|---:|---:|---:|
| V2 heuristic | 36.46% | 96/47/1 | 67.01% | 61.11% | 96/47/1 | 67.01% |
| V5 learned score | 32.64% | 78/63/3 | 55.21% | 52.78% | 79/62/3 | 55.90% |
| Tempo | 28.13% | 85/59/0 | 59.03% | 48.61% | 92/51/1 | 64.24% |
| Pivot | 30.90% | 79/64/1 | 55.21% | 56.29% | 89/53/1 | 62.59% |

144 games requested per player and reference. Both caps were against Pivot. The two reserved opponents use separately authored rules in a shared local implementation. Their styles and the familiar bots cover a small part of competitive play. Native Metamon bots still have incompatible imports in this stack. No public games or human ratings.

### How much evidence is there for search?

* **Primary.** Compute each mean within a pack and opponent, subtract tactics and weight the 12 differences equally. Resample 144 matched four-game blocks within those strata 10,000 times. Team and side assignments match across arms. Engine randomness does not. Scoring the missing slot at either extreme gives +3.21 to +3.39 points. Sampling uncertainty is larger. The interval crosses zero and the point estimate is below the five-point practical threshold.
* **Robustness.** Cycle one was +7.50 and cycle two −0.87 points. Leaving out any one pack gave +1.46 to +6.25 and leaving out any one pair gave +1.91 to +4.51. Grouping repeated pairs across cycles and opponents gave a sensitivity interval of −2.08 to +8.68. Only three packs limit extrapolation beyond this panel.
* **Descriptive contrasts.** Tree minus tactics was +0.35 [−6.94, +7.81] against V2/V5 and +6.28 [+0.34, +12.20] against Tempo/Pivot. The subgroup cannot rescue the primary test. Tree minus integrated was +7.76 [+3.12, +12.47]. Tactical minus imitation was +27.08 [+22.14, +32.03]. These multiple comparisons share games. The last contrast supports the tactical layer as a whole. It cannot assign credit to individual rules.
* **Scale.** The optional local log-odds display gives −130.4, +63.9, +32.7 and +88.1 in table order. It is a transformation of panel scores with no connection to a ladder rating.

### What did the tree do?

On 25,605 real requests the tree searched 8,323 (32.51%). It changed 1,550 tactical choices (18.62% of searched positions, 6.05% overall). Of these, 1,032 changed moves, 245 replaced a switch with a move, 188 replaced a move with a switch and 85 chose a different switch. Backing up a second step changed the highest-ranked action 764 times compared with the tree's own first step. This comparison holds its three sampled worlds fixed. The separate one-step player uses five.

The worker resolved **122,515 hypothetical joint turns**, including 47,707 second steps. It handled 30,284 hypothetical replacements and encountered 1,495 hypothetical terminals. Active search took 22.82 / 28.88 / 34.23 ms at p50 / p95 / p99. None of these simulated branches counted as real games. See [Jynx versus Gengar](PHASE-5-WALKTHROUGH.md) for the decision math.

The remaining requests retained the tactical decision. Reasons were displayed stages or volatile effects (5,216), clear tactical lead (3,260), disabled opponent (2,564), forced switch (1,984), singleton (1,689), possible lock (1,415), engine action (1,097), unsupported moves (35) and uncertainty (22). Hidden moves, PP and status counters are approximations in sampled worlds. More depth can amplify a bad assumption.

## What changed

The 60/40 split describes project priorities. The ML work covers observer features, two supervised targets, calibration, alternative response models, sampled search, a second turn and transfer. Systems work covers panel design, isolation of synthetic worlds, official engine checks, deterministic replay, resource limits and auditability.

| Stage | Evidence |
|---|---|
| 5A | All 48 local teams passed both checks. Four new training packs yielded 192 completed games against V2 and V5. 191 were scored. One Endless Battle Clause turn mismatch remains quarantined. The 144 weak-opponent checks on development pack 1 are separate. |
| 5B | 2,016 eligible-source games screened. 1,786 fit, 228 validation and two excluded (one older cap and the new quarantine). Three fixed seeds per neural predictor. Forecast inventory SHA-256 `6d792f2738bd38c181db83b107abb923b93f62c5b8be50ef395c94567cdcc416`. |
| 5C | 35,236 candidate move sets validated. 13 controlled transitions matched Showdown's separate stream path. These are conditional mechanic checks without any public ladder play. |
| 5D–E | Across the same 741 recorded positions, search applied at 419. Flat, learned and tree variants changed the tactical choice 98, 113 and 105 times. Respective p95 latencies were 21.33, 18.55 and 26.73 ms. 68 changed-request-ID checks reproduced per variant. |
| Selection | 576 scored games. Tree 70.83%, learned one-turn 67.01%, tactics 65.97%, flat one-turn 65.63%. Both learned variants cleared completion and latency checks. The [rule](PHASE-5-PLAN.md) selected the tree. |
| 5F | 384 scored familiar-team games. Tree 61.98% and tactics 61.46%. Separate held-out evaluation scored 2,302/2,304. All schedules and hashes audited. |

## Read the evidence correctly

The roster split holds out local combinations. Of 72 test set slots, 67 also appear in the fit teams. No two cross-partition teams share five sets. Articuno, Golduck, Moltres, Nidoking and Raichu are absent from the local fit rosters. Human aggregate priors may already contain them. The design cannot establish generalization to new species, generations, humans or the public ladder.

The frozen 3B actor has a narrower vocabulary than the new roster pool. On the tree's own trajectory, 9,243 menus contained a move outside that vocabulary and 4,398 positions had an unfamiliar active species. Its [encoder](../src/battlemind/action_policy.py) still supplies structural features. The tactical player can exploit mechanics even when the identity features are absent. Trajectories differ across players, so a raw imitation drop cannot be attributed to this factor alone.

**Phase 5 decision.** Retain the tree as the research variant. The most specific unresolved question is whether improving switch calibration against unfamiliar styles can change the ranking of actions usefully. Any future test needs fresh opponents and rosters. These test games have now been inspected. The [Phase 4 evidence](COMPETITIVE-FINAL-RESULTS.md) is unchanged. Both V6 attempts and the earlier eligibility lifecycle smoke remain incomplete.

Use `runs/planning-5-1/` locally. The ledger, cell freezes, supervised partition map, model files, request logs and replay evidence are ignored. The source tree alone cannot regenerate historical outcomes. Never resume this campaign or overwrite its records.
