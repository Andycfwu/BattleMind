# Phase 7A–B | Better switch predictions moved few decisions

[Roadmap](ML-SYSTEMS-ROADMAP.md) · [Frozen plan](PHASE-7-PLAN.md) · [How the model works](PHASE-7-METHOD.md) · [Commands, hashes and audits](PHASE-7-REPRODUCIBILITY.md)

**The new forecast passed the probability tests. The playing comparison is on hold.** Predicting switches separately reduced switch Brier error by **9.16%** relative to the Phase 6 blend on the same 9,361 eligible positions. Only **18 of 2,880** replayed decisions changed (0.625%). The advance criteria required at least 20 and at least 1% of all requests. At this sample size that means at least 29 changes. We kept the tactical player as the practical default. No Phase 7C games ran.

![Switch rates against each reference and differences in switch Brier score](phase7/switches.svg)

## ML · what improved?

We used the previous development partitions, froze the new models and collected 360 fresh games. The tactical policy supplied all positions. These are familiar teams and local opponents, so the experiment measures repeatability on this mixture. Phase 6's much lower 3.40% historical switch rate came from **different** opponents. We cannot infer that transfer was fixed.

| Forecast | Mean switch estimate | Switch Brier ↓ | Binary log loss ↓ | Eight-way log loss ↓ | Top reply family correct |
|---|---:|---:|---:|---:|---:|
| Frozen fit frequency | 7.38% | .057561 | .231325 | .901319 | 77.43% |
| Calibrated Phase 5 base | 6.84% | .046583 | .154628 | .596441 | 78.78% |
| Phase 6 adaptive blend | 6.83% | .044721 | .148003 | .551264 | 80.22% |
| Fixed switch rate with Phase 6 conditional rankings | 7.38% | .057561 | .231325 | .634585 | 80.30% |
| New binary head with extra inputs zeroed | 6.89% | .045450 | .155749 | .559010 | 80.29% |
| **New binary head with public context** | **6.36%** | **.040624** | **.138942** | **.542203** | **80.78%** |

The observed switch rate was **6.11%** with equal game weights. Counting all decisions equally gives 475/9,361 = 5.07%. A 150-turn battle supplies many more decisions than a 20-turn battle. The predeclared analysis gives both games the same total influence. A Brier score is the mean squared error between a probability and the observed 0 or 1. Lower is better.

- **Brier differences** were −.016937 versus frequency [−.019617, −.014390], −.004097 versus adaptive [−.005841, −.002431], and −.004826 versus the state control [−.006358, −.003371]. These are 95% paired percentile intervals from 5,000 draws of whole team/side blocks within each pack and opponent. Drawing the same team pairs across opponents gave [−.005650, −.002552] versus adaptive. There are 90 four-game blocks but only 18 distinct team pairs. No turns were treated as independent replicates.
- **The extra context mattered here.** Without it, a separate objective alone slightly trailed Phase 6. The full model beat the state control by 10.62% on Brier. The ablation covers all 24 features together. It cannot isolate the contribution of any single one.
- **Eight-way loss** improved by .009061 nats [−.014199, −.003954 for new minus old]. This agrees with binary log loss by construction. The ratios of attack, trade, recovery, status, setup and other probabilities *given a move* stay fixed. The result does not establish better move ranking.
- **Calibration** remains imperfect. Ten-bin switch calibration error was .01351 versus .01474 for Phase 6 and .01263 for frequency. The top bin contains only ten examples. See [supported bins and full slice tables](phase7/breakdown.json).

### Where the headline average hides errors

| Opponent | Switches / eligible decisions | Observed | Phase 6 estimate | Phase 7 estimate | Phase 6 → 7 Brier |
|---|---:|---:|---:|---:|---:|
| Tempo | 0 / 1,595 | 0.00% | 8.09% | 6.77% | .02402 → .01984 |
| Pivot | 73 / 2,621 | 3.53% | 6.22% | 5.67% | .03335 → .02448 |
| Gen 1 heuristic | 113 / 1,807 | 7.77% | 6.32% | 5.88% | .04718 → .04617 |
| V5 learned score | 104 / 1,733 | 6.85% | 7.31% | 6.92% | .04044 → .03492 |
| Moderate switch | 185 / 1,605 | 12.41% | 6.22% | 6.58% | .07861 → .07771 |

Brier improved on all five references versus Phase 6. Against Tempo the constant forecast of 7.38% still beat the new model (.00544 versus .01984 Brier). Varying the estimate too confidently in some positions caused larger squared errors. The two most different styles, Tempo and Moderate, received almost the same average forecast. The model still struggles to separate opponents' overall tendencies.

On **turn one** the estimate fell to 13.73% against 17.78% observed and Brier worsened from .14120 to .14225. Turns 2–10 improved from .05550 to .04806. Turns 11–25 improved from .03322 to .02964. Later turns were almost unchanged (.01012 to .01016). Only 13 switches occurred on turns 26+.

When our active had already shown an attack estimated to remove at least a quarter of the opposing active's assumed maximum HP, Brier fell from .05579 to .04598. With a known, apparently available reserve under less pressure it fell from .08311 to .06269. With an earlier switch proxy in the twelve-turn window, Brier fell from .03649 to .03225. Without one it rose slightly from .11865 to .11919. These descriptive slices reweight games within each slice, so their rates need not average to the full-panel rate. A seemingly safer bench does not establish actual availability.

## Systems · where the forecast stopped affecting play

| Step | Observed count | Meaning |
|---|---:|---|
| Selected requests | 2,880 | Eight per scored game, independent of label and search eligibility |
| Reached search | 1,205 | 1,675 followed the direct legal choice in both variants |
| Different raw forecast | 1,205 | Only the switch versus move mass changed |
| Different sampled reply counts | 190 | Includes different moves or switch destinations within a branch |
| Different count of switch samples | 93 | A subset of those 190 requests |
| Different action scores | 151 | Many changes still left the same action on top |
| **Different selected action** | **18** | 14 move-to-move, three move-to-switch and one switch-to-move, across 17 games |

The two searches used the same budget rule, risk penalty inputs and 7,350 detached transitions each. For 1,049 searched requests with eligible labels the single-request distributions matched the batch predictions within 1e−5. All 186 repeated decisions survived a changed request ID. Replay p95 was **15.12 ms** for Phase 6 and **15.89 ms** for Phase 7. These timings cover policy calls on recorded inputs. They do not include HTTP or a live network. [Replay counts and timings](phase7/replay.json)

**Follow-up diagnosis after the freeze.** Reapplying the unchanged search gate to every eligible snapshot yielded 4,419 direct and 4,942 searchable positions. With the original weights, the former account for 53.25% of the Brier gain and the latter 46.75%. Within the searchable subset, reweighting each represented game equally, Brier fell from .04203 to .03841. So the model improved in places where it can matter. The small number of chance samples and the existing tactical preferences limit how often probability changes reach the final action. The replay cannot determine how often a changed choice would have won. [Attribution](phase7/attribution.json) · [Read-only analysis](../diagnostics/switch_review.py)

### Walk through the first changed choice

On turn 1, **Exeggutor faced Gengar**. The opposing moves were still unknown. The tactical player chose Psychic in the recorded game. The first changed example in replay order was `0-dev1-tempo-neural-tactical`, match index 9, request 2.

| Same input, two hypothetical searches | Phase 6 | Phase 7 |
|---|---:|---:|
| Switch probability before hypothetical masking | 31.80% | 17.25% |
| Simulated responses | One switch, Hypnosis, Night Shade | One switch, Hypnosis, Thunderbolt |
| Psychic score | 1.4784 | 1.4784 |
| Sleep Powder score | 1.1104 | 1.5454 |
| Chosen action | Psychic | Sleep Powder |

The same three underlying worlds receive different samples when the probability boundaries move. Even though both searches drew one switch, they sampled different hypothetical destinations and one different move. Both spent six transitions. Scores are preferences, not win probabilities. The forecast never saw the actual opposing menu. This illustrates why a decision can flip without establishing that a change helped.

## Decision

Hold 7C and keep the original benchmark untouched. The highest-value next test is a **fixed-compute offline comparison of response weighting**. Investigate whether representing stay and switch explicitly, weighting their simulated returns by the forecast when supported, reduces sampling noise at the same transition limit. Measure against a larger offline reference on independent development positions. Check legal menus, rare-branch bias, ranking stability and latency before proposing more battles. More changed decisions alone should never be the objective.
