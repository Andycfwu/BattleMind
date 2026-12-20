# 3E | Frozen neural benchmark

[Protocol](COMPETITIVE-RESEARCH.md) · [Budget](../configs/competitive-research.json) · [Analysis](../src/battlemind/battle_patterns.py)

**The history model is promising but inconclusive.** In 24 matched schedule blocks the change in mean score versus 3B was +7.29 percentage points (95% paired block interval −0.52 to +15.10). Count versus 3B was 0.00 [−10.94, +10.94]. History versus count was +7.29 [−3.12, +17.71]. Simulator randomness is independent. Only the first contrast was primary. The qualification pack exposed a weakness across arms. Opponent, lead and set changes are confounded.

| Arm | W/L/D of 96 | Score | Win % [Wilson 95%] | V2 | V5 | Original | Qualification | Mean turns |
|---|---|---:|---|---|---|---|---|---:|
| 3B | 37/58/1 | 39.06% | 38.54 [29.43,48.54] | 20/28/0 | 17/30/1 | 23/24/1 | 14/34/0 | 41.15 |
| Count | 37/58/1 | 39.06% | 38.54 [29.43,48.54] | 22/26/0 | 15/32/1 | 20/27/1 | 17/31/0 | 42.85 |
| History | 44/51/1 | 46.35% | 45.83 [36.22,55.77] | 25/22/1 | 19/29/0 | 26/21/1 | 18/30/0 | 34.28 |

Each split contains 48 games. Score includes half a point per draw, win rate includes draws in the denominator. Across all 288 games the neural side went 118/167/3. Zero incomplete, invalid, capped, timed-out, cancelled, quarantined or failed games. All 25,148 attempts on both sides had exact commitment labels. All 12,617 neural choices reproduced, all terminals passed, and every seat and assignment was present. Only submitted and terminal client events occurred. No warnings or retries. No Showdown process or port 8000 listener remained.

| Arm | Ordinary move / switch | Changed from base | Disagree with V2 | V2 fallback / only | p50 / p95 / p99 ms | Score points per policy second |
|---|---:|---:|---:|---:|---:|---:|
| 3B | 3,327 / 275 | 0 | 1,045 | 534 / 243 | 1.53 / 2.15 / 2.57 | 5.99 |
| Count | 3,450 / 296 | 189 | 912 | 536 / 258 | 1.58 / 2.15 / 2.60 | 5.65 |
| History | 2,710 / 253 | 121 | 620 | 519 / 216 | 1.96 / 2.64 / 3.11 | 6.83 |

The priors changed 5.05% and 4.08% of ordinary choices on each arm's own snapshots. Fewer turns can increase points per policy second independently of speed. The three arms used 6.26, 6.64 and 6.51 seconds inside policy calls. All ordinary menus were supported by the corresponding route. Across all requests the neural side had 1,262 forced replacements, 952 other switches, 876 engine choices and 9,527 moves. Each cell's JSON includes the individual move distribution. Announcement remains separate from commitment.

## What warrants investigation

* In 330/457 disabled situations with an awake, unfrozen legal switch, the agent stayed. This happened at least once in 76/167 losses and 35/118 wins. There were 1,212 verified status-prevention events including paralysis. A change to the ordinary neural reranker alone cannot fix engine-menu decisions.
* Disagreement with V2 on ordinary requests rose from 256/2,710 on turns 1–10 to 682/3,620 on 11–25 and 1,639/3,981 on 26+. With ≤2 own survivors the policy passed 186/361 opportunities to attack a target displaying ≤20% HP, versus 323/987 overall. Damage and speed matter. This does not prove a possible KO. 667 ordinary decisions had top mass below .5.
* Healing was passed at ≤35% HP on 556/1,064 opportunities. There were 68 full-HP heal choices spread across just nine games and five Gen 1 failure-condition choices. Opponents can act first. Staying preceded a faint with a legal awake alternative in 995/7,693 eligible windows, including 113 wins. No evidence the reserve was safe. Four repeated no-damage flags and zero observed consecutive voluntary switches give little reason to prioritize loop detection here.
* 2,500 menus contained a move without its own learned indicator, selected 700 times. Unfamiliar active species appeared in 591 decisions across 50 losses and 22 wins. Lapras and specific qualification moves are outside the actor identity vocabulary. Their other descriptors still work. Repeated turns on the same team are correlated.

For replay, start at `runs/competitive-3e-4c-1/3e/` and locate the indicated decision in the cell's `decisions.jsonl`. In `0-original-gen1-heuristic-neural-3b`, frozen Exeggutor chose fight against Chansey on turn 5 (`m3:a:r11`) and was prevented. In the same cell Alakazam announced Thunder Wave against a 2/100 Exeggutor on turn 20 (`m2:a:r55`). In `0-original-gen1-heuristic-neural-count`, the prior changed Explosion to Psychic (`m3:a:r53`), committed but never announced. These are review cues. No alternative winner is inferred.

## Reproducibility

The [commands](COMPETITIVE-RESEARCH.md) and `diagnostics/competitive_budget.py 3e report 200 diagnostics/competition_summary.py 3e` ran in the declared environment. 25 focused and 658 offline tests passed, 14 integration tests deselected, one Starlette deprecation. The complete comparison took 240.28 s including the worker imports, audits and cleanup. Sampled process-tree CPU 216.61 s, peak RSS 1,151 MiB, 639.7 MiB of evidence. With checks and reporting the ledger charged 315.72 s. No GPU training. All 1,337 inventory entries were rehashed and metrics reproduced from game records.

| Local file under `runs/competitive-3e-4c-1/3e/` | SHA-256 |
|---|---|
| freeze.json | `425a916b8f2ce6bc4d94f3c90c8f29a044703de0c877a94332626cd853acdd10` |
| metrics.json | `f4c07229a9628b6b217a51b4849a1f689422ccc992d08e6b2dabfd06c7eeb2ae` |
| hashes.json | `2196a3d48e4f76d17d12cf58553b7569407bfa86289503750d8d5636c91ab1c9` |

Prioritize finishing attacks, disabled menus and switch safety over further human-event imitation. Preserve the predeclared 3B control.
