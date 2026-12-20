# 4B | One-step value guidance

[Design](COMPETITIVE-4B-PLAN.md) · [Projection code](../src/battlemind/projection.py) · [Calibration](../diagnostics/value_transfer.py) · [Stop and repair](COMPETITIVE-4B-CLEANUP.md)

**No clear additional gain from value guidance.** Value minus tactical was +1.30 score points, 95% paired block interval [−7.29,+9.90], 48 matched blocks per arm. The four V2 original/qualification and V5 original/qualification contrasts were respectively +14.58, −4.17, +4.17, −9.38 points. On the qualification pack the value arm scored 50.00% vs 56.77% tactical. The earlier 4A gain was more durable. Tactical minus 3B was +15.68 [6.55,25.16], and value minus 3B +16.98 [9.90,24.27]. Counting the missing slot at either extreme bounds the latter estimate to [16.67,17.19]. Contrasts weight the four strata equally. The table pools supported outcomes.

| Player | W/L/D | Scored / requested | Score | Win % [Wilson 95%] | V2 | V5 | Original | Qualification | Turns | p50 / p95 / p99 ms |
|---|---|---:|---:|---|---|---|---|---|---:|---|
| 3B | 78/111/2 | 191/192 | 41.36% | 40.84 [34.11,47.92] | 44/51/1 | 34/60/1 | 46/48/1 | 32/63/1 | 38.28 | 1.51 / 2.04 / 2.46 |
| Tactical | 109/82/1 | 192/192 | 57.03% | 56.77 [49.70,63.58] | 53/43/0 | 56/39/1 | 55/41/0 | 54/41/1 | 39.25 | 1.70 / 2.32 / 2.74 |
| Value | 112/80/0 | 192/192 | 58.33% | 58.33 [51.26,65.08] | 58/38/0 | 54/42/0 | 64/32/0 | 48/48/0 | 40.01 | 2.32 / 3.08 / 3.70 |

## Why the extra model has limited leverage

The actor supplies legal preferences, the tactical component adds conditional utility, and the value ensemble estimates a bounded change from the current position. A frozen switch proxy discounts the gain if the opponent leaves. No projected destination, engine clone or hidden state is used. On value-arm menus this changed 232/6,837 ordinary decisions (3.39%). Of 42,652 alternatives, 29,844 had some projected mass and 3,292 hit the ±.24 limit. On those same games, tactical would pass 40/931 high-probability finishes, value passed 37, base would pass 231. Passing can be justified. Value passed through 659 singletons, 106 forced and 94 engine requests with no tactical candidate. Ordinary switches were 566/6,563 (3B), 325/6,774 (tactical) and 302/6,837 (value). Disabled stays with an alternative were 239/335, 7/150 and 11/149. Policy seconds were 11.39/13.02/17.58, giving 6.94/8.41/6.37 score points per policy second.

In `4b/0-original-gen1-heuristic-neural-value`, `m0:a:r4`, slot 4 led Recover .556 to .506. Value applied −.026 and +.095 respectively, making Recover the choice. The switch proxy was .055. This proves the intervention, without establishing how the alternative would have played out.

## Frozen position prediction

| Fresh source | Decisions, both sides | Full Brier / log loss | Material-only Brier / log loss |
|---|---:|---|---|
| 3E | 25,148 | .18935 / .56654 | .18411 / .54557 |
| 4A | 31,837 | .18358 / .54964 | .18569 / .54421 |
| 4B | 49,878 | .16924 / .50855 | .16939 / .50462 |

Constant .5 scores .25 / .69315. No overlap with 432 historical keys. Each game and each side has equal weight, draws count as nonwins. Full is useful but loses all three log-loss comparisons with material-only. Across the five equal-width probability bins for 4B, full predicted/observed were .075/.121 (12,171 rows), .302/.318 (7,991), .505/.478 (9,725), .697/.681 (7,921) and .917/.888 (12,070). On its own 8,425 decisions the value player predicted .550 against .583 realized, Brier .15363, log loss .47158. One model can predict a real position well and misrank actions. A projected KO retains stale type/menu information, response stress uses mean damage, and a slower attack can be discounted for a revealed threat even when its user is impaired. No projection has a ground-truth future label.

## Integrity and cost

The failed job's 432 requests and the six unstarted cells' 144 new requests are disjoint. Of 576, 575 completed, one double freeze reached the cap and earned no credit. The original halt and subsequent one-off review are [documented](COMPETITIVE-4B-CLEANUP.md). The pre-repair socket race appears only on the excluded cleanup. All 50,486 recorded choices matched commitments, 25,178 neural traces replayed. Four recognized Wrap messages from two turns, no unrecognized client warning, invalid action, timeout, crash, quarantine, cancellation or missing battle. No Showdown processes or port 8000 listener remained. The live jobs including re-audits took 333.35 and 227.70 seconds, 508.23 sampled CPU seconds combined, peak tree RSS 1,068 MiB. Phase total 885.43 s, game directories 1,407.3 MiB. No GPU.

In `runs/competitive-3e-4c-1/` the 2,000 original inventory entries and 689 new entries rehashed. Original freeze `cc135764e375c7904afae94729af6984c51e5d21b03c75fe9f9ab0fdaebe20c2`. Combined freeze `4b-balance/freeze.json` SHA-256 `b40f10b1fd0851da10a9b947acab322920fcab2af75681be7cab3776d49d12af`, metrics `b97ece591e17bd7b3557dc6fa8699458429724a89f3e7d7582e50dfa304a506b`, inventory `6b7520e99fcb42276c3698664b6469f58e2c6e14b1b98f72327d4e410706f332`. Calibration `value-transfer-4b.json` SHA-256 `26705442611541feda2ae7570e4a37c83be5068015057b5b584a2e10a3de46d9`.

## Recorded commands

After the [shared environment](COMPETITIVE-RESEARCH.md), these are the arguments to `.\.venv\Scripts\python.exe -B diagnostics/competitive_budget.py`. Job IDs are consumed. The original 54 focused and 699 offline tests passed. An initial accounting test lacked its temporary directory (1 failed, 36 passed). Fixed it and ran 38 focused including full prefix replay, then 723 offline passed, that expensive check skipped and 14 integrations deselected. One Starlette deprecation. The later full suite included synthetic 4C extraction and evaluation tests already in this workspace.

~~~text
4b transfer-3e 300 diagnostics/value_transfer.py --phase 3e --output runs/competitive-3e-4c-1/value-transfer-3e.json
4b transfer-4a 300 diagnostics/value_transfer.py --phase 4a --output runs/competitive-3e-4c-1/value-transfer-4a.json
4b focused 300 -m pytest -q -p no:cacheprovider -m "not integration" --tb=short tests/test_projection.py tests/test_tactics.py tests/test_value_transfer.py tests/test_competitive.py tests/test_comparison.py
4b offline 360 -m pytest -q -p no:cacheprovider -m "not integration" --tb=short
4b collect 2700
4b repair 240 -m pytest -q -p no:cacheprovider -m "not integration" --tb=short tests/test_balance_4b.py tests/test_comparison.py tests/test_player_boundary.py tests/test_value_transfer.py
4b recheck 400 -m pytest -q -p no:cacheprovider -m "not integration" --tb=short tests/test_balance_4b.py tests/test_comparison.py tests/test_player_boundary.py tests/test_value_transfer.py
4b repair-offline 360 -m pytest -q -p no:cacheprovider -m "not integration" --tb=short
4b balance 1200
4b report 200 diagnostics/competition_summary.py 4b
4b transfer-4b 300 diagnostics/value_transfer.py --phase 4b --output runs/competitive-3e-4c-1/value-transfer-4b.json
~~~
