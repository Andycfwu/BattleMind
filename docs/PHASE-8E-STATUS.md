# Phase 8E | Better endgame forecasts, little movement in play

[Predeclared plan](PHASE-8E-PLAN.md) · [Worked example and implementation](PHASE-8E-METHOD.md) · [Evidence](phase8e/summary.json) · [Paired blocks](phase8e/blocks.json)

**Keep tactical as the default.** The new forecast cut endgame log loss by 5.1% against the original ensemble. The advantage over a two-parameter recalibration remains uncertain. Replaying the new search on the original player's decisions changed only 63 of 6,232. In fresh battles the new player scored 1.56 percentage points lower, with a wide interval. Neither predeclared success criterion passed. This phase compared two search players. Tactical was outside the panel.

## ML · 60%

### Did the model learn anything about damaged teams?

The original value network already sees HP and status. We asked whether it weighs them well when several survivors have little practical fighting capacity. We froze that ensemble and fit two adjustments to its log odds. One can only change the baseline and confidence. The other also uses 16 terms describing the visible teams and threats. Both learn from terminal scores. Neither sees the opponent's private information.

We used 360 Phase 7, 288 Phase 8B and 384 Phase 8C games. Of 36,949 player-A decisions, 4,152 were forced replacements or lacked two living actives. The remaining 32,797 positions included 14,787 endgames. Each game gets equal weight within each slice. We held out one complete team pack at a time for development, with zero identical positions across folds after dropping request IDs. This split applies to the adjustments. The original network has its own training history.

| Development metric, lower is better | Original | Scalar | Team-aware |
|---|---:|---:|---:|
| Endgame log loss | .2922 | .2904 | .2887 |
| Endgame Brier | .0886 | .0880 | .0877 |
| All-position log loss | .4868 | .4795 | .4779 |
| Impaired-lead log loss, 445 games | .3324 | .3419 | .3473 |

The predeclared development gate passed on aggregate, despite worse impaired-lead results and worse endgame log loss on the transfer fold. Both adjustments were refit once on all development games and frozen before collection.

### Fresh forecasts on the same positions

All three models scored the same original 7D observations. Each game contributes its average loss across qualifying positions. An endgame begins when either side has at most two surviving members, counting unrevealed slots as alive.

| Log loss | Games | Positions | Original | Scalar | Team-aware |
|---|---:|---:|---:|---:|---:|
| **Endgame, primary** | 192 | 2,426 | .2947 | .2862 | **.2798** |
| All | 192 | 5,493 | .4780 | .4570 | .4484 |
| All excluding development repeats | 192 | 5,184 | .4578 | .4377 | .4292 |
| Impaired lead | 94 | 686 | .3026 | .3042 | .2875 |
| First impaired lead | 94 | 94 | .3367 | .3319 | .3109 |
| Threatened endgame | 135 | 420 | .3358 | .3146 | .3184 |
| Switch | 179 | 428 | .5762 | .5559 | .5388 |
| Endgame switch | 51 | 64 | .2975 | .3138 | .3006 |

None of the 309 repeated positions were endgames. Endgame Brier scores were .0903, .0879 and .0865. The team-aware endgame log loss difference was **−.01489** versus original (paired 95% interval −.02226 to −.00783) and **−.00641** versus scalar (−.01331 to +.00114). We required both upper limits below zero. The secondary all-position difference versus scalar was −.00852 (−.01407 to −.00181).

![Calibration by forecast bin on fresh control games](phase8e/calibration.svg)

**Impaired leads.** A lead of at least two survivors qualifies if someone on our team is frozen, asleep or below 25% HP. In the 94 qualifying games, the original averaged 86.25% predicted score against 87.23% observed. Its bias was −0.98 points (−6.46 to +4.05). The adjusted model averaged 89.98%, a bias of +2.75 points (−2.00 to +7.35). The direction changed across development and fresh data for the original. We found no consistent evidence that the original overvalues these leads. Average bias and individual forecast quality can move in opposite directions.

**Switch cost.** Of 428 verified switches, 240 had an already revealed opposing attack and an observable follow-up. The worst expected hit among known attacks averaged 23.53% of the entrant's health. Net HP loss through the next request averaged 16.85%. The other 188 lacked a known attack. Opponents can use status moves, switch or miss. This gap cannot justify a fixed switch discount.

### What reached the player?

The adjustment only changes forecasts at simulated nonterminal positions. On the 6,232 control requests, 3,722 took the direct route and never consulted it. On the remaining 2,510 searches, both versions used 16,010 simulated transitions. Changes occurred in 30 broad, 16 light and 17 deep searches, **2.51% of searches or 1.01% overall**. Of the 63 changes, 46 chose another move, seven switched instead of moving, five chose another switch target and five moved instead of switching.

A forecast can shift every candidate by a similar amount and leave the ranking intact. Observed positions also differ from hypothetical branches. No replay tells us which alternative would have won. In its own live games 8E encountered 6,203 requests and used 17,257 transitions under the same per-decision limits.

| Fresh comparison | 7D W/L/D | 8E W/L/D |
|---|---:|---:|
| Tempo | 28/20/0 | 31/16/1 |
| Pivot | 36/12/0 | 31/17/0 |
| Finisher | 34/14/0 | 35/13/0 |
| Relay | 27/21/0 | 24/23/1 |
| **All** | **125/67/0** | **121/69/2** |
| Same games grouped by dev2 | 57/39/0 | 58/38/0 |
| Same games grouped by transfer | 68/28/0 | 63/31/2 |

7D won 65.10% and 8E won 63.02% of 192 games each. Counting a draw as half a point gives **65.10% vs 63.54%**. The paired score difference was **−1.56 points** (−8.59 to +4.69). All slots were scored. The +5 point advancement threshold and positive lower bound were missed. The players earned 93/106 and 91/104 points in games reaching a two-member lead, including 82/94 and 76/88 in games reaching an impaired lead. Those subsets depend on how each player played.

Both panels used familiar teams and opponents, balanced team assignments and player sides. Intervals use 10,000 paired bootstrap draws, seed 8501, resampling six team pairs within each pack while keeping opponents, roles and arms together. The 12 clusters share teams. These descriptive intervals cannot capture all uncertainty. Policy seeds do not match simulator randomness.

## Systems · 40%

- The single-use run `runs/endgame-8e-1` planned, reserved, requested, completed and audited 384 games. All 25,125 attempts across both players had known labels. Zero invalid actions, warnings, exclusions, missing games, caps, quarantines, timeouts, crashes or cancellations. Cleanup passed. One worker on `127.0.0.1` with Python 3.14.3, Node 24.19.0, poke-env 0.16.1 and Showdown `2f5b273925862ac242b419086c1e7a8868b51da1`.
- The run took 582.70 of 1,500 seconds including closure. Offline work took 43.11 s, collection and cell audits 471.75 s, reporting before final hashing 64.50 s. Sampled CPU time was 530.13 s, peak process-tree RSS 1.56 GiB and storage 523.3 MiB before ledger close. Decision latency p50/p95/p99 in ms was 2.23/22.15/33.20 for 7D and 2.34/23.76/33.84 for 8E.
- An archived zero-adjustment check reproduced 121 original decisions across the search routes. The release audit checked current sources, frozen inputs, panel integrity and portable statistics. The offline suite passed 891 tests with one skip requiring original 4B sources, 14 integration tests deselected and one Starlette deprecation warning. Release verification and tests are separate from collection.
- Local evidence includes `ledger.json`, `gate.json`, `learn/development.json`, `learn/calibration.json` and `panel/{freeze,blocks,metrics,hashes,closure}.json` under the run. The [public hashes](phase8e/hashes.json) cover the summary and blocks. The summary includes source hashes. Journals and checkpoints stay local.

| Artifact | SHA-256 |
|---|---|
| Frozen plan | `0b6b71c04b433c69ffe2ca85cd7578d41e3d4f4f251816497d032ca4fd242a08` |
| Calibration checkpoint | `0b71949eca41814354b026cc43c57f1b8b13e94db1aa11983d7dddf50ff30077` |
| Closed ledger | `5ef50e0e53803c15ebd35f15b8c8ae423186b0c22941f83c4ce95620b9c91eb5` |

### Reproduction

The original one-time commands were `python -B -m diagnostics.endgame_budget`, `python -B -m diagnostics.reports.endgame --export docs/phase8e` and `python -B -m diagnostics.reports.plot_endgame docs/phase8e/calibration.svg` in the environment below. The allocation is consumed. For read-only checks use the following commands. The first analysis needs only NumPy and the portable evidence. The second needs retained local artifacts.

```powershell
. .\scripts\env.ps1
$env:PYTHONPATH=".local/event-deps;.local/value-api;.local/value-deps"
$env:PYTHONUTF8='1'
$env:OMP_NUM_THREADS='1'
$env:OPENBLAS_NUM_THREADS='1'
.\.venv\Scripts\python.exe -B -m diagnostics.endgame_results
.\.venv\Scripts\python.exe -B -m diagnostics.reports.endgame
.\.venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider -m "not integration" --tb=short -rs
```

**Next decision.** Use archived requests to identify where search spends time, how close the top two actions are and when a value change can reverse the ranking. Establish that before funding another live comparison.
