# Phase 7C | The cost of always simulating a switch

[Offline plan](PHASE-7C-PLAN.md) · [Implementation](../diagnostics/weighted_search.py) · [Aggregate results](phase7c/summary.json) · [Roadmap](ML-SYSTEMS-ROADMAP.md)

**Keep the original sampler.** The weighted variant considered switches whenever possible and used exactly the same number of transitions. Its estimates of the advantage of alternative actions had **68.7% higher mean squared error** versus the larger reference. The accuracy requirements for advancing failed. Both methods stayed within budget. No live comparison, training or change to the default player.

## ML · what went wrong?

[7B](PHASE-7-STATUS.md) improved the switch forecast. This time both methods received that same forecast. The experiment changed how search spends two or three simulations on opponent replies. If the opponent has a 1% chance to switch, the original sampler usually simulates only moves. The new sampler always includes a switch when possible, gives that sample 1% weight and divides 99% among the remaining move samples. With a two-sample budget, a single hypothetical move now carries nearly the entire estimate.

The following metrics cover 526 one-turn decisions in 292 games, representing 89 of the 90 team blocks. Every represented game has equal weight. Each reference uses 48 independent samples per candidate drawn **after** both proposals. Utility measures a candidate's value relative to the tactical leader, including the penalty for doing worse in the same hypothetical situation. Regret measures how far the chosen action trails the best reference score.

| Measure | Original sampler | Weighted | Weighted − original, paired 95% interval |
|---|---:|---:|---:|
| Utility MSE ↓ | .003186 | .005374 | +.002188 [+.001206, +.003220] |
| Mean signed error | +.002024 | +.003120 | +.001096 [−.003651, +.005972] |
| Top choice agreement ↑ | 92.04% | 90.90% | −1.14 pp [−3.36, +1.21] |
| Score regret ↓ | .01334 | .02137 | +.00803 [+.00078, +.01629] |

Five thousand paired draws resampled four-game blocks within each pack and opponent. Grouping common pairs across opponents also gave a positive MSE interval [+.001117, +.003373]. Only 18 roster pairs underlie this panel. Directional bias and agreement differences remain uncertain. The two 24-sample halves of the reference picked the same action on 510/526 requests. The reference shares the same imperfect world model, value network and tactical scores. Agreement does not establish the optimal move.

### Where the tradeoff appears

These slices count requests equally. The switch probability is the average **after** restricting the forecast to each hypothetical menu. Those menus come from public evidence and sampled sets.

| Switch mass | Requests | Switch simulated, original → weighted | MSE, original → weighted | Changed choices |
|---|---:|---:|---:|---:|
| Zero | 67 | 0 → 0 | .00377 → .00377 | 0 |
| Positive and below 10% | 394 | 24 → 394 | .00334 → .00674 | 36 |
| At least 10% | 65 | 41 → 65 | .00268 → .00239 | 6 |

The two-sample route had 224 rare cases out of 263, with overall MSE .00384 → .00787. The three-sample route had 170 of 263, with .00279 → .00378. The larger errors are consistent with sacrificing too much move coverage. The experiment also changes the specific conditional draws, so it cannot isolate that mechanism completely. The small higher-probability slice is exploratory. Its apparent gain does not establish a threshold for switching algorithms.

### Walk through the first changed choice

Gengar faced Exeggutor on turn 3 of dev1 vs Gen 1 heuristic, match 10, request `m10:a:r7`. Both methods considered three actions against three responses each. Our tactical leader was Hypnosis. The forecast assigned the opponent a 0.418% switch chance, falling to 0.400% after hypothetical masking.

| | Original | Weighted | Larger reference |
|---|---:|---:|---:|
| Opponent samples | 3 Psychic | 2 Psychic, 1 switch | 48 independent draws |
| Estimated utility of switching our own active to slot 3 | −.0470 | +.1037 | −.0746 |
| Hypnosis score | .7889 | .7889 | .7889 |
| Our slot 3 score | .4855 | 1.0883 | .3754 |
| Selected | Hypnosis | Switch to slot 3 | Hypnosis |

The switch simulation got only 0.4% weight. Each remaining Psychic sample got 49.8% instead of 33.3%. Different worlds and hypothetical random outcomes can make even the same move behave very differently. Across all 42 disagreements, the reference chose the original action 24 times and the weighted one 18 times. These represent 35 move changes, six moves changed to switches and one switch destination change. No counterfactual game results are available.

## Systems · matching cost and auditing inputs

- Four requests per game from 360 prior tactical games. Zero overlapping game/request keys with 7B's 2,880 action probes. These are familiar development games. Identical states recur across games. A [post-hoc check](../diagnostics/weighted_review.py) found 37 requests with snapshot hashes also seen in 7B, including 31 one-turn requests. Excluding those hashes and keeping the first occurrence of each remaining snapshot left 491 one-turn positions from 280 games. The MSE difference stayed positive at +.002294 [+.001210, +.003504].
- Direct (848) and deep (66) decisions matched exactly. Light (263) and broad (263) spent 2,762 transitions per method in total. Deep spent another 860 each. Across all 1,440 requests, **3,622 transitions per arm**, with equal counts at every request. Nine weighted requests reused a world because reply support differed. Excluding those requests gave +.002152 MSE difference [+.001174, +.003189].
- Distinct costs outside decision timing were 52,608 reference transitions and 122 for 94 repeat calls with altered request IDs. All repeats matched. A separate plumbing check on earlier 7B examples exercised the four routes before the comparison. No server, battle or optimizer call was required.
- Median / p95 / p99 milliseconds on one-turn requests were 10.27 / 13.59 / 16.03 original and 10.32 / 13.60 / 15.65 weighted. Across all requests they were 1.79 / 14.65 / 26.14 and 1.79 / 14.82 / 29.64. This includes the tactical call on CPU with a local detached engine. The weighted deep path repeats routing work. Timings are specific to this machine.
- Probe elapsed **79.56 seconds** from entry through hashing, within 600 seconds. The detached worker exited cleanly. Before/after inputs matched. No invalid actions, replay mismatches, deadline failures or new live games. No historical results or exclusions changed.

## Reproduce the analysis

From the repository root, Python and NumPy suffice for the paired table. The [90 block records](phase7c/blocks.json) contain counts and sums of game means in sampled/weighted order, each with MSE, bias, agreement and regret. Released JSON uses LF. The local Windows run uses CRLF.

~~~powershell
.\.venv\Scripts\python.exe -B -m diagnostics.weighted_results
~~~

Full replay needs the retained Phase 5–7 inputs, pinned Node build and optional local packages. The following commands were used. The recorded output directory is consumed. A new reproduction requires a fresh path. The review command reads the original retained run only.

~~~powershell
. .\scripts\env.ps1
$env:PYTHONPATH=".local/event-deps;.local/value-api;.local/value-deps"
$env:PYTHONUTF8='1'
$env:OMP_NUM_THREADS='1'
$env:OPENBLAS_NUM_THREADS='1'
.\.venv\Scripts\python.exe -B -m diagnostics.weighted_probe --output runs/weighted-7c-1
.\.venv\Scripts\python.exe -B -m diagnostics.weighted_review
.\.venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider -m "not integration" --tb=short -rs
~~~

The [comparison harness](../diagnostics/weighted_probe.py) pins the [plan](PHASE-7C-PLAN.md), code and model inventory in `runs/weighted-7c-1/freeze.json`. `complete.json` records hashes of that freeze, `decisions.jsonl`, `blocks.json` and `summary.json`. Local decisions SHA-256 `8ed10cfa79c731daae0d4b3774b382606c8537c0563b43dab65b266e5d61ce46`. The recorded decisions reproduced the aggregates. [Release checks](../tests/test_weighted_release.py) pin both portable files.

43 focused checks passed before the comparison. The offline suite including the release check passed 832 tests in 76.58s. One historical 4B check skipped, 14 integrations deselected, one existing Starlette/AnyIO deprecation warning.

**Next decision.** Keep tactical play as default and retain the sampled planner as the research control. If pursuing weighting further, first test a cheap way to estimate switch consequences without consuming a full move simulation. Freeze and evaluate any proposal on separate positions before considering new games.
