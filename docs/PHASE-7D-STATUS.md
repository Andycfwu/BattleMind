# Phase 7D | Can better action estimates change the right decisions?

[Plan frozen before fitting](PHASE-7D-PLAN.md) · [Roadmap](ML-SYSTEMS-ROADMAP.md) · [Checkpoint selection](phase7d/training.json) · [Results](phase7d/summary.json)

**Keep the original sampler for research and tactical play as the default.** The hybrid estimated relative action values more accurately at exactly the same simulation count. Its decisions did not meet the advance criteria. This offline experiment measured agreement with a larger version of our own planner. No new matches, win rates or changes to the live player.

## ML · 60%

A state value estimates how promising a position is. The [action-value network](../diagnostics/qvalue_model.py) asks what the player might gain by choosing a particular legal action. A historical result can only describe the path taken. To teach the network about alternatives, the [data pipeline](../diagnostics/qvalue_data.py) sampled 12 hypothetical worlds and replies per position. Within each world, the detached official engine tried every shortlisted action against the same response and synthetic seed. No actual opponent menu, private state, command or winner was supplied.

The training target is the mean projected next-state value minus the existing downside penalty relative to the tactical leader in that same world. Synthetic terminal states use the simulated score. Other states use the frozen observer-only value network. This is supervised distillation of one-turn search. A Q estimate is a risk-adjusted model score, with no guarantee it lies in [0,1]. We make no claim about long-run optimal play.

The shared model reads 134 numbers per action. They describe the visible state, the frozen reply distribution, state value, entropy, the candidate and tactical leader, and whether they coincide. Features include conditional damage estimates, healing, switch-in health and revealed threats with missing-data flags. Displayed HP precision is retained in source observations. Conditional estimates use the existing Gen 1 assumptions. A shared 64/32 SiLU network predicts a correction to the state value. Subtracting the leader's Q yields a relative utility. We average that with the original sampled utility before clipping and adding the tactical preference. The network never adds an illegal action or expands the shortlist.

| Whole-game split | Games | One-turn positions | Candidate targets | Teacher transitions |
|---|---:|---:|---:|---:|
| Fit | 863 | 1,722 | 3,617 | 43,404 |
| Validation | 168 | 334 | 696 | 8,352 |

AdamW took 648 steps over 24 epochs with one fixed seed. The 10,753-parameter network moved 6.89 in L2 distance from initialization. Epoch 21 had the lowest validation loss, .003789 versus .004980 at epoch 1 and .003989 at epoch 24. The loss combines relative and absolute value error. The checkpoint reloaded and independently reproduced the validation loss before reporting.

### Decision test

The separate panel yielded 1,437 requests from 360 games after exclusions, with 508 one-turn decisions from 287 games across all 90 blocks. Each played position was evaluated against a separate 48-sample reference after both decisions were fixed. The primary measure, **regret**, is the gap between the reference's top score and its score for the selected action. Smaller gaps mean less costly choices under this model.

| Scoring rule on the same shortlist | Utility MSE ↓ | Reference agreement ↑ | Regret ↓ |
|---|---:|---:|---:|
| Tactical alone | .005801 | 87.31% | .02330 |
| Network adjustment alone | .003303 | 89.75% | .01345 |
| Original search | .002154 | 92.48% | .01175 |
| Half the search adjustment | .002151 | 92.19% | .00945 |
| **Half search, half network** | **.001470** | 92.33% | **.00897** |

- **Estimation improved.** Hybrid minus original MSE was −.000684 [−.001152, −.000148], a 31.7% reduction. The difference versus simply halving search was −.000681 [−.001075, −.000346].
- **Decision improvement is inconclusive.** Regret fell 23.7% in the point estimate versus the original. The paired difference was −.002779 [−.007215, +.001437]. Against half search it was only −.000486 [−.004344, +.003130]. Neither met the negative upper limit required by the plan. Agreement fell 0.15 percentage points [−2.61, +2.27].
- **Why the simpler control matters.** Half search dampens noisy values without training anything. The hybrid differed from this control 33 times. The reference favored each 16 times and chose a different action once. Against original search the split was 18/18/1 across 37 changes. All three matched 467/508 decisions raw. The table averages within games first, so matching the same count can produce different percentages.
- Intervals use 5,000 paired draws of whole four-game team blocks within pack and opponent. Synchronized team-pair draws across opponents also left the original regret difference uncertain [−.005849, +.000441]. Reference halves agreed on 488/508 top choices. Shared leaf models, repeated rosters, one seed and previously studied opponents constrain interpretation.

### Walk through the first changed choice

On turn 9, Snorlax faced Cloyster (dev1 vs Gen 1 heuristic, match index 12, `m12:a:r26`). The tactical player preferred switching to slot 4, score .628, over Body Slam, .329. Both planners simulated those two candidates against two hypothetical Blizzards. Four transitions each.

| Estimate for Body Slam relative to switching | Utility | Adjusted Body Slam score | Pick |
|---|---:|---:|---|
| Sampled | +.1000 | .728 | Body Slam |
| Half search | +.0500 | .528 | Switch |
| Network | −.0668 | .061 | Switch |
| Hybrid | +.0166 | .395 | Switch |
| Larger reference | +.0360 | .473 | Switch |

The hybrid corrected this decision. Halving the search adjustment did too. This example alone cannot establish a benefit unique to the network, or tell us which action would win.

## Systems · 40%

- The [probe](../diagnostics/qvalue_probe.py) verified the archived 7B assignment and the 7C code and decision digests. Fit and validation use Phase 5/6 development records only. The new model never trained on the 360-game panel. The 4,320 prior probe identities and their content were removed from eligibility. The audit found no shared games or repeated snapshot content across the three 7D partitions when ignoring request ID. Similar states and previously studied games still exist. Up to four distinct requests per panel game yielded three fewer than the 1,440 maximum.
- Direct (867) and deep (62) choices were protected. Light (239) and broad (269) kept the same legal candidate lists, sampled replies, risk signals, leaf values and node counts before blending. **3,550 transitions per planner** including deep search. No illegal selections or replay failures. The 94 identity-change repeat calls consumed 244 additional transitions, and evaluation references consumed 51,456. A separate preflight checked all four routes on earlier 7C examples using arbitrary untrained weights. No new games or server.
- CPU median / p95 / p99 on one-turn decisions were 10.54 / 13.95 / 15.68 ms sampled and 11.21 / 14.81 / 16.64 ms hybrid. **Equal simulation budgets still incurred 6.1% higher one-turn p95** for neural inference and feature work, within 20%. Across all routes p95 was 15.33 vs 16.20 ms. Preparation including teacher generation took 98.69 s, fit and freeze 1.19 s, evaluation and checks 82.36 s. Total 182.28 s including reporting, inside 900 s. The detached worker closed cleanly.
- `runs/qvalue-7d-1/complete.json` holds all output hashes. The ignored JSON checkpoint `q.json` is 335,964 bytes, SHA-256 `3c5c28c91c606de9bb3f7f27f088a298fccd88185a64629277f5a1fd98bc1679`. The local `freeze.json` SHA-256 is `b5ef6c4ce72abc2fc7030c8eb24fa9f8cd93534110cbd52512c3d52454fef6ac`. The release uses LF. Raw observations, labels, weights and individual decisions stay local.

27 focused checks passed. The offline suite passed 844 tests in 75.58 seconds, with one historical Phase 4B check skipped, 14 integrations deselected and one existing Starlette/AnyIO deprecation warning.

## Reproduce the results

Python and NumPy suffice to recompute the paired estimates from [block sums](phase7d/blocks.json). Each comparison stores per-block sums of per-game means for the named control and hybrid, in MSE, bias, agreement, regret order. The recorded timings require the original machine for context.

~~~powershell
.\.venv\Scripts\python.exe -B -m diagnostics.qvalue_results
~~~

The [read-only audit](../diagnostics/review_qvalue.py) requires the retained local inputs and pinned dependencies. The probe command below records the original run and refuses to overwrite the consumed path.

~~~powershell
. .\scripts\env.ps1
$env:PYTHONPATH=".local/event-deps;.local/value-api;.local/value-deps"
$env:PYTHONUTF8='1'
$env:OMP_NUM_THREADS='1'
$env:OPENBLAS_NUM_THREADS='1'
.\.venv\Scripts\python.exe -B -m diagnostics.qvalue_probe --output runs/qvalue-7d-1
.\.venv\Scripts\python.exe -B -m diagnostics.review_qvalue
.\.venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider -m "not integration" --tb=short -rs
~~~

**Recommended next test.** Learn which of two close legal actions ranks higher, and compare against half search on separate positions. A squared-error objective can reward precision on easy decisions even when the winning action is unchanged. No new experiment has been run.
