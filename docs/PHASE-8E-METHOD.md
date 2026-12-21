# Phase 8E | How a position forecast changes a decision

[Plan](PHASE-8E-PLAN.md) · [Results](PHASE-8E-STATUS.md) · [Code](../diagnostics/endgame_model.py)

## ML · 60%

**Prediction target.** A score of .70 means a predicted average of .70 points per game under the recorded policy mix. A win pays one point, a draw half and a loss zero. For supervised learning, give each game equal total weight and divide it evenly over its eligible player-A decisions. Use only move requests with two living actives. A forced replacement stays outside the value dataset. A terminal score can supervise an observed position even when an intended-action label is uncertain. No unknown label is upgraded. This task does not train a policy gradient or a switch predictor.

**Three forecasts for the same snapshot.** The [original ensemble](PHASE-5-MODELS.md) maps the observer's 61-coordinate position to a probability p. Clamp p to [10⁻⁶, 1−10⁻⁶] for the logit z = log(p / (1−p)). The scalar model fits a bias and a slope change. The team-aware candidate uses those two terms and 16 further terms. Both return

```text
corrected score = sigmoid(z + x · β)
objective       = mean over games of within-game mean binary cross entropy
                  + 0.005 × sum of squared coefficients
```

Starting β at zero reproduces the clipped original. Torch LBFGS fits the small convex problem on CPU. The two-control design tests how much we gain from rescaling confidence alone. A fitted intercept can capture the strength of the recorded side against its panel. It is unlikely to transfer unchanged to arbitrary opponents.

**What counts as usable HP?** Take each survivor's displayed HP fraction, sum over the team, then subtract the fractions belonging to sleeping or frozen members. The opponent sum uses revealed members only. This quantity measures current availability, with no assumptions about the next wake-up, thaw or exact opposing HP. Treat unknown bench slots separately, count them toward surviving headcount, and retain the original fractions and public precision. A wounded member has less than 25% HP. The impaired-lead flag requires a lead of at least two and at least one wounded, asleep or frozen member. The complementary lead bucket may include paralysis, which also has its own overlapping slice. A late position has at most two survivors on either side.

[The feature builder](../diagnostics/endgame_model.py) uses signed team differences in counts, HP, available HP, active HP, freeze, sleep-or-freeze, paralysis, wounds and neutral knockout exposure, plus unknown bench count. Exposure is opposing knockout potential minus our own. Four interactions allow late positions to change the original logit slope and the importance of lead, available HP and exposure. Two indicators identify impaired leads on our side or the opponent's revealed side. These correlated coefficients describe a joint adjustment. Their individual signs do not measure the causal cost of a status.

### Worked example from development

In [8D's four-versus-one example](PHASE-8CD-STATUS.md), transfer versus Tempo, 7D match 8 turn 18, sleeping Starmie had 323/323 HP and frozen Gengar had 201/323. Paralyzed Zapdos had 10/383 and Kangaskhan had 61/413. The opponent showed one healthy Jolteon at 100/100. The raw numerical lead was +3. The observed HP lead was about +.80 full health bars. The awake, unfrozen HP difference was about −.83.

The frozen ensemble estimated **.5305**. The fitted scalar model estimated **.6074**. The team-aware correction estimated **.4970**. One cannot infer a better policy from this example. It was part of development, and even the original model already saw danger.

### How it reaches the player

1. [Player](../diagnostics/endgame_policy.py) receives a frozen decision snapshot. The legal menu and tactical scores remain unchanged. Forced and unsupported decisions take the same routes as 7D.
2. [Search](../src/battlemind/planning/adaptive.py) samples hypothetical hidden rosters and replies from the original observer evidence and runs the same detached engine budget. Its decision about which deep branch to expand may change as forecasts change.
3. [Leaf evaluation](../src/battlemind/planning/search.py) uses the exact simulator result on hypothetical terminals. Otherwise it projects the simulated observer channel into a snapshot. Only here does the candidate substitute the calibrated prediction.
4. The [action-value network](../diagnostics/qvalue_probe.py) still receives the **original** current-state value and identical reply probabilities. Both variants retain the original scoring, downside penalty and clipping. A changed final choice can result from the changed simulated values. The unchanged default tactical bot does no simulation.
5. On each control request, replay the challenger offline after play. Compare small-search budgets, sampled root reply histograms, tactical scores, Q values and legality. A hypothetical alternative has no observed terminal reward. The live comparison uses separate games against fixed bots.

**Switch cost.** [The retrospective join](../diagnostics/endgame_data.py) separates a verified, observed voluntary switch from a mere selection. At the decision, estimate the worst expected damage fraction among attacks already revealed by the opponent. Only later, measure the entrant's net change in exact HP fraction by the next request within one turn. Count a faint as zero remaining HP. Missing next request or no known attack stays missing. Status effects, healing, missed attacks and opposing switches can all create a gap. The exposure proxy describes a hazard, not the expectation across all replies. Neither the future HP nor the commitment label enters a forecast.

## Systems · 40%

- The [supervisor](../diagnostics/endgame_budget.py) owns the single-use directory, manifest, reservations, worker timeout and cleanup. [The worker](../diagnostics/endgame_run.py) checks original inventory hashes and disjoint battle identities, cross-fits by team pack, freezes the gate and reloads the JSON checkpoint before starting Showdown. Both players are replayed after each cell. The run retains warnings and ambiguous suffixes separately from outcome validity.
- A battle identity combines run-manifest SHA-256 and match index. Engine-log identities are also checked. Development and fresh games can share exact openings. We report a second score excluding repeated observer content from the three correction-development panels, ignoring request ID. No claim covers every earlier model's training set.
- [The portable analysis](../diagnostics/endgame_results.py) pairs models on identical fresh control observations. Per-slice means weight games equally, including games with only one qualifying decision. The first-occurrence view measures the first qualifying request per game. Bin support counts overlapping games, so adding bin game counts can overcount. Twelve paired team clusters share eight rosters. The two packs, four bots and estimates are specific to this experiment.
- The original checkpoints, hidden commitments, accounts and game journals stay outside the portable export. A source-only checkout can reproduce the paired statistics and chart. Full replay requires the retained inputs and exact environment.
