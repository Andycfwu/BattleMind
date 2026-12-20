# Final | The integrated player improved on the frozen neural baseline

[Plan committed before launch](COMPETITIVE-FINAL-PLAN.md) · [Campaign](PHASE-3E-TO-4C-STATUS.md) · [Walk through a decision](PHASE-4-INTERVIEW-GUIDE.md)

**+16.15 percentage points in game score** with a paired 95% block-bootstrap interval **[+11.04,+21.25]**. Each player faced the same local Gen 1 OU reference panel for 480 fresh games. All 960 games completed and scored. The interval cleared the five-point practical threshold. The improvement is specific to eight familiar teams and two related opponents. This test gives no human rating, ladder comparison or unseen-team result.

| Player | W/L/D | Win rate [Wilson 95%] | Score | Turns, mean / max | p50 / p95 / p99 ms | Total policy s | Game points per policy s |
|---|---|---|---:|---|---|---:|---:|
| Frozen 3B | 189/283/8 | 39.38% [35.11,43.81] | 40.21% | 40.02 / 238 | 1.50 / 2.00 / 2.39 | 28.92 | 6.67 |
| Integrated 4C | 269/208/3 | 56.04% [51.57,60.42] | 56.35% | 37.25 / 290 | 2.45 / 3.29 / 3.96 | 43.86 | 6.17 |

Score awards half a point per draw. **Outright win rate rose 16.67 points** on unrounded counts. The primary comparison is score. Absolute game points were 193 and 270.5. Wilson intervals are descriptive per-arm win intervals. Inference time includes encoding and choosing an action inside the client, without transport, simulator, serving or audit. The extra reasoning increased p95 by 1.29 ms and reduced points per policy second despite better results per game.

## Where the improvement occurred

| Reference and pack | 3B W/L/D | Integrated W/L/D | 3B score | Integrated score | Δ points |
|---|---|---|---:|---:|---:|
| V2 original | 63/56/1 | 74/46/0 | 52.92% | 61.67% | +8.75 |
| V2 qualification | 41/77/2 | 69/51/0 | 35.00% | 57.50% | +22.50 |
| V5 original | 42/75/3 | 73/47/0 | 36.25% | 60.83% | +24.58 |
| V5 qualification | 43/75/2 | 53/64/3 | 36.67% | 45.42% | +8.75 |

The harder V5 qualification matchup still produced more losses than wins. Every stratum improved on its corresponding 3B control, with no flagged opponent regression. Each split below contains 240 games per player.

| Split | 3B W/L/D | Integrated W/L/D | Score change | Mean turns 3B → integrated | p95 ms 3B → integrated |
|---|---|---|---|---|---|
| V2 | 104/133/3 | 143/97/0 | 43.96 → 59.58% | 35.87 → 33.93 | 2.03 → 3.31 |
| V5 c1 | 85/150/5 | 126/111/3 | 36.46 → 53.12% | 44.17 → 40.57 | 1.98 → 3.28 |
| Original | 105/131/4 | 147/93/0 | 44.58 → 61.25% | 33.67 → 34.06 | 2.03 → 3.27 |
| Qualification | 84/152/4 | 122/115/3 | 35.83 → 51.46% | 46.38 → 40.44 | 1.98 → 3.31 |

## What changed on the same menus?

[Score replay](../src/battlemind/decision_audit.py) evaluated alternatives on the integrated player's 19,745 frozen snapshots, including 16,224 ordinary menus. These comparisons hold visible state and legality fixed. They describe how a ranking changes. Only one action was played.

| Intervention | Choices changed | Interpretation |
|---|---:|---|
| Tactical vs 3B | 5,373, including 4,466 ordinary | Largest intervention, also affects some disabled and replacement decisions |
| Value vs tactical | 755/16,224 | 73,895/104,675 alternatives had projected mass. 7,752 reached the adjustment limit |
| Conditional risk vs value | 83/16,224 | 12,424 supported menus, 3,800 abstentions, 31 backoffs within support |
| Conditional vs species risk | 10/12,424 | Same preceding value scores and legal options |
| Full vs tactical | 789/19,745 | Later adjustments can reverse each other |
| Full vs 3B | 5,272/19,745 | 26.70% of decisions changed, effects do not add |

On these same menus 3B would pass up 612 of 2,462 modeled finishing opportunities, tactical 115 and integrated 103. These assume a staying target, supported non-sacrifice attack, full reliability and at least .85 lower KO estimate. They favor the tactical assumptions. The live results are independent evidence of a gain for the whole system. Some proxy indicators worsened with later layers. Tactics alone flagged 564 choices of blocked or uncertain status and 58 presently ineffective heals. Integrated chose 697 and 61 respectively. A heal can become useful if the opponent attacks first.

Across the two different live trajectories, 3B stayed asleep or frozen with an awake legal alternative on 640/864 requests vs 26/373 for integrated. Ordinary switches were 1,454/17,161 vs 846/16,224. In endgames with at most two own survivors the player passed a nominal attack into ≤20% displayed HP on 142/464 vs 33/286 opportunities. These rates depend on what states each player reached. The integrated player passed through 1,297 singletons and retained the V2 route for 311 multi-option forced and 106 engine menus. No random fallback occurred.

The [4A intervention](COMPETITIVE-4A-RESULTS.md) improved play in development and its direction held in [4B](COMPETITIVE-4B-RESULTS.md). The extra value and [conditional belief](COMPETITIVE-4C-RESULTS.md) comparisons were inconclusive. This final cannot tell us whether tactical alone would score as well. No development score was reused in the final.

## Prediction quality on actual positions

[Position values](../diagnostics/value_transfer.py) give each game and each perspective equal weight. The historical target is outright victory. Draws are nonwins here. Both perspectives of each game remain together and contribute one game of total weight. We recomputed these predictions offline from frozen pre-decision snapshots. Results entered only as scoring labels.

| Positions | N | Full Brier / log loss | Material-only Brier / log loss | Full predicted vs observed wins |
|---|---:|---|---|---|
| All, both sides | 82,141 | .17295 / .51753 | .17326 / .51382 | .499 / .494 |
| 3B player | 21,299 | .18508 / .54666 | .18224 / .53841 | .461 / .394 |
| Integrated player | 19,745 | .15875 / .48179 | .16198 / .48332 | .538 / .560 |
| Neural side on original | 18,231 | .17328 / .51608 | .17844 / .52562 | .512 / .525 |
| Neural side on qualification | 22,813 | .17054 / .51237 | .16577 / .49611 | .487 / .429 |

Both models beat .25 / .69315 for constant .5. The full model had slightly better Brier and worse log loss overall. Predicted / observed in five equal-width bins were .076/.124 (19,179), .303/.324 (13,616), .504/.480 (16,390), .696/.656 (13,547), .917/.883 (19,409). The extremes were overconfident. The groups occupy different states. No projected successor was scored as if it actually occurred.

[Hidden moves](../diagnostics/belief_evaluation.py) target one uniformly drawn unrevealed slot. All three estimates were scored offline on exactly the same eligible windows. Given 41,044 neural-side decisions, skip 22,329 repeats, 511 with no active opponent and 5,209 with all slots revealed. All remaining 12,995 windows were covered. Each records the first active appearance at that reveal count for a species in that battle. No hidden target name was outside that species' fit vocabulary. Truth comes from an isolated post-match join. All reveals had to match the public history prefix.

| Slot model | Log loss | Brier | Top 1 / 3 / 5 % |
|---|---:|---:|---|
| Global | 2.79549 | .93156 | 16.43 / 33.72 / 50.66 |
| Species frequency | 1.71212 | .76258 | 32.17 / 74.82 / 90.28 |
| Conditional | 1.63707 | .74294 | 33.16 / 77.23 / 91.28 |

| Public window group | N | Species → conditional log loss | Species → conditional Brier |
|---|---:|---|---|
| Control games | 6,694 | 1.68469 → 1.60169 | .75476 → .73277 |
| Integrated games | 6,301 | 1.74125 → 1.67466 | .77088 → .75374 |
| Facing V2 | 6,238 | 1.72210 → 1.64738 | .76480 → .74665 |
| Facing V5 | 6,757 | 1.70290 → 1.62756 | .76052 → .73951 |
| Original | 6,549 | 1.71046 → 1.67063 | .76254 → .75197 |
| Qualification | 6,446 | 1.71380 → 1.60298 | .76261 → .73375 |
| No reveals | 5,369 | 1.87966 → 1.87966 | .81524 → .81524 |
| One reveal | 4,822 | 1.70798 → 1.64251 | .76690 → .75901 |
| Two reveals | 2,204 | 1.46360 → 1.30347 | .68675 → .65440 |
| Three reveals | 600 | 1.15903 → .64806 | .53508 → .29193 |

The last unrevealed name was predicted correctly 82% of the time vs 65% for frequency. Those 600 windows favor active, surviving opponents. Across all windows the mean conditional unknown mass was 1.45%, absent direct support .054%. Highest-name calibration, predicted / actual fractional hit in ascending occupied bins, was .289/.283 (10,601), .492/.472 (2,031), .654/1 (60), .924/.974 (303). These are correlated observations of a restricted pool. The best-supported result concerns names of moves. It gives no private knowledge of the opponent's next action.

The [same-menu replay](../diagnostics/belief_choices.py) on integrated games found 9,589 supported menus with a reveal and 8,880 with different relative scores under the two risk rules. Only ten changed the top choice, including five switches to moves, three moves to switches and two moves to different moves. Better hidden-slot prediction had limited influence on decisions.

## Integrity and limitations

* Before collection, 1,824 distinct development slots were checked, as were the earlier indexes covering 444 distinct historical engine records (overlapping historical indexes counted once). The [frozen plan](COMPETITIVE-FINAL-PLAN.md) and SHA-256 inputs matched the 4C player. No update steps, retries or selection on final results. Each arm occupied each actual engine seat 240 times. The two policies' first-seat records were 97/139/4 (base) and 137/101/2 (integrated). Second seat was 92/144/4 and 132/107/1.
* The 40 final cells passed, with 4,445 hashed inventory entries and 41,044 neural decisions reproduced from their pre-decision observations. Of 82,141 exact commitment labels across both players, there were 61,775 move choices, 7,961 forced replacements, 7,144 engine actions and 5,261 voluntary switches. Public evidence separately recorded 52,725 move announcements, 13,222 observed switches, 10,483 preventions or waits and 5,711 with no matching announcement. Missing announcement is no proof of a hit or of a reason. There were 57,924 eligible simultaneous observer targets with 4,255 voluntary switches. No training eligibility was changed.
* Zero unknown commitments, client warnings, quarantines, invalid actions, caps, timeouts, crashes, cancellations, missing games or incomplete final outcomes. This new comparison used the original engine and legacy terminal audit. Previous incomplete V6 and terminal-v2 attempts remain incomplete.
* Both opponents build on related heuristics. Both packs were used in development, and some sets are shared. Even the new qualification combinations repeat across cycles. Treat the interval as conditional on this schedule. No causal claim about an individual module, the simulator's randomness or human performance.

## Uncertainty and audit trail

The [predeclared analysis](COMPETITIVE-FINAL-PLAN.md) compared scores within the four reference × pack strata and averaged the contrasts equally. Both the point estimate and the lower bound exceeded +5 points. The minimum completion rate was 100%, so even the worst-case missing-outcome difference was +16.15 points. Dropping each of 12 pack-specific pairings across both opponents and all cycles kept the difference between +13.81 and +18.21 points. The five cycles gave +17.19, +15.62, +8.33, +19.79 and +19.79 points. These are sensitivity checks, with only five repetitions. Showdown randomness was unmatched.

[Reconciliation](../diagnostics/campaign_audit.py) verified all 2,784 distinct requests and all frozen inventories. No development game or prior indexed engine record entered final. Policy sources and model digests matched 4C. The server was closed after each cell. No Showdown process or port 8000 listener remained. The final live command took 758.79 s including per-cell checks, 677.70 sampled CPU s, peak process-tree RSS 1,173 MiB. Game files used 2,234 MiB. Full final allocation used 950.17 of 6,000 s including separate checks, 846.61 sampled CPU s, zero GPU training. Offline suite 732 passed, one pre-dispatch-only 4B check skipped after it had passed at the repair stage, 14 unrelated integrations deselected and one existing Starlette/AnyIO deprecation.

Local artifacts under `runs/competitive-3e-4c-1/`. Only source and aggregate documentation are published. Replaying policies requires the compatible private inputs. The [source inventory](../src/battlemind/environment.py) covers the package, scripts, pinned dependencies and configs, including an unrelated untracked preparation config already in this workspace. The [phase freeze](../src/battlemind/comparison.py) also covers selected diagnostics and plans. A checkout without that config and the ignored model files cannot reproduce the entire freeze. The preserved hashes remain strict.

| File | SHA-256 |
|---|---|
| `competitive-research.json` | `c094b8d432d49a6069238d896407a47bc3472159c41fc4c1f11452ba7b27d2eb` |
| `development-audit.json` | `bce99623171404cc31f2d93c779f364a2dec1b41795391b893df3b8156d804be` |
| `final/freeze.json` | `a674fcb85b5f4ed49baeea1577bed4f7366d23ae710ad54c18e24d65ec2f082f` |
| `final/metrics.json` | `21e78b986234e67372881e2ef514ee7e3afeee95c2c0b0e76fb70ebb26437b08` |
| `final/hashes.json` | `67616136e0c5424af140e6234b1da989c1840601a93803ecc39cb3cb7cc3948a` |
| `value-transfer-final.json` | `694a929999d8c7d86832e200e3ab2250a8ce1aa27299fdad7753878afbbdccec` |
| `belief-final-observed.json` | `fe40c6ec492371bcb8a70e468d47a7842e2cbcd9ee456d3c419dec402fa57781` |
| `choices-final.json` | `00141883456123cddf503779bc287583c7808fd24e49c5c49435136d0502a4a6` |
| `campaign-audit.json` | `31a90356a2bb2d57b3fba847e2ba05d8946f55a1bd11e498217093e29988846c` |
| `ledger.json` | `95fdc3c9bcb9b014377e399efd74b6149cf2b8021720224ee4c179f6093471fa` |

### Recorded commands

Arguments to `.\.venv\Scripts\python.exe -B diagnostics/competitive_budget.py` after the [shared environment setup](COMPETITIVE-RESEARCH.md). This plan is consumed. Do not run collection again.

~~~text
final preflight 400 diagnostics/campaign_audit.py --output runs/competitive-3e-4c-1/development-audit.json
final collect 5000
final report 200 diagnostics/competition_summary.py final
final transfer-final 300 diagnostics/value_transfer.py --phase final --output runs/competitive-3e-4c-1/value-transfer-final.json
final final-observed 400 diagnostics/belief_evaluation.py --phase final --output runs/competitive-3e-4c-1/belief-final-observed.json
final choice-audit 360 diagnostics/belief_choices.py --phase final --output runs/competitive-3e-4c-1/choices-final.json
final offline 360 -m pytest -q -p no:cacheprovider -m "not integration" --tb=short
final crosscheck 400 diagnostics/campaign_audit.py --final --output runs/competitive-3e-4c-1/campaign-audit.json
~~~

## Check the headline without any checkpoints

These are the actual aggregate results of the 120 matched schedule blocks per arm. For each stratum the first row is integrated and the second is 3B. Spaces separate five cycles. Each group contains six unordered team pairs in [scheduler order](../src/battlemind/runner.py). Each digit is twice the points from four games. For example, 5 means two wins, a draw and a loss, or one win and three draws. All blocks have four supported outcomes.

This NumPy check starts from aggregate game scores. It reproduces the paired interval without any model files, raw records, services or new battles. The operating assumptions and historical inputs are still needed to audit how those outcomes were obtained.

~~~python
import numpy as np

# V2 original, V2 qualification, V5 original, V5 qualification
rows = [
    "426444 468644 644464 448646 648446",  # integrated
    "044666 464246 466246 528266 640422",  # 3B
    "446244 844468 484024 286244 646646",  # integrated
    "204244 404446 042122 424044 214280",  # 3B
    "628666 268466 464602 448246 464628",  # integrated
    "302822 242444 346222 222004 760224",  # 3B
    "434364 044224 224444 366246 224464",  # integrated
    "004280 022246 024264 136404 422464",  # 3B
]
a = np.array([[int(x) for x in r.replace(" ", "")] for r in rows])
points = a.reshape(4, 2, 30) / 2
n = np.full(points.shape, 4)
scores = points.sum(axis=2) / n.sum(axis=2)
print("points of improvement", 100 * (scores[:, 0] - scores[:, 1]).mean())
rng = np.random.default_rng(20261220)
samples = []
for p, count in zip(points, n):
    idx = rng.integers(30, size=(10000, 30))
    rates = p[:, idx].sum(axis=2) / count[:, idx].sum(axis=2)
    samples.append(rates[0] - rates[1])
print("95% interval", 100 * np.percentile(np.mean(samples, axis=0), [2.5, 97.5]))
~~~
