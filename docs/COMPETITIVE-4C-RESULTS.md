# 4C | Revealed moves improve prediction, rarely change the action

[Plan](COMPETITIVE-4C-PLAN.md) · [Inference](../src/battlemind/move_belief.py) · [Same-menu replay](../diagnostics/belief_choices.py) · [Campaign](PHASE-3E-TO-4C-STATUS.md)

**Prediction improved. Competitive benefit remains unproven.** Conditional estimates beat species frequencies on controlled masks and actual public reveals. Yet the two risk models chose different actions on only 9 of 15,428 comparable menus (0.058%). The primary live difference was −7.55 score points, 95% paired block interval [−15.63,+0.52]. Both adverse effects and game noise remain plausible.

## Live ablation

Each arm played 192 games, all completed. W/L/D breakdowns use 96 games per opponent and per pack. Score awards half a point for a draw.

| Hidden risk | W/L/D | Score | Win % [Wilson 95%] | V2 | V5 | Original | Qualification | Mean turns | p50 / p95 / p99 ms |
|---|---|---:|---|---|---|---|---|---:|---|
| Disabled (value) | 103/89/0 | 53.65% | 53.65 [46.59,60.56] | 54/42/0 | 49/47/0 | 53/43/0 | 50/46/0 | 38.15 | 2.34 / 3.14 / 3.67 |
| Species frequency | 119/72/1 | 62.24% | 61.98 [54.94,68.55] | 62/34/0 | 57/38/1 | 54/42/0 | 65/30/1 | 37.29 | 2.44 / 3.32 / 3.93 |
| Conditional | 105/87/0 | 54.69% | 54.69 [47.62,61.57] | 55/41/0 | 50/46/0 | 57/39/0 | 48/48/0 | 37.76 | 2.45 / 3.25 / 3.83 |

In the V2 original/qualification and V5 original/qualification strata, conditional minus frequency was +6.25, −20.83, 0 and −15.63 points. Conditional minus disabled was +1.04 [−7.29,+9.38]. Frequency minus disabled was +8.59 [+1.30,+16.15]. The latter is exploratory among multiple comparisons. There were only 48 matched schedule blocks per arm and unmatched simulator draws. The final player remains conditional as predeclared.

**Decision sensitivity.** A secondary replay diagnostic toggled only the risk estimates on the same post-value scores. It included the disabled arm as a shadow check. All decisions reproduced.

| Generating arm | Ordinary | Risk supported | Reveals > 0 | Different relative scores | Different choices | Conditional vs disabled changes |
|---|---:|---:|---:|---:|---:|---:|
| Disabled | 6,656 | 5,103 | 3,937 | 3,567 | 3 | 35 |
| Frequency | 6,577 | 5,135 | 3,979 | 3,679 | 1 | 31 |
| Conditional | 6,640 | 5,190 | 4,047 | 3,706 | 5 | 32 |

The two risk estimates agree by design with zero reveals. Even after restricting the comparison to decisions with a reveal, only 9/11,963 (0.075%) top actions differed. All nine changes involved a switch. The risk term covers 22 attacks. Unsupported attacks, status, recovery and unknown mass incur no modeled cost. Many stay actions share a recipient and incur exactly the same cost. Even different relative costs rarely exceeded the margin of the previous best action.

Conditional risk abstained on 1,450 ordinary menus and backed off on 18 supported menus. The full player passed up 37/1,042 [modeled finishing opportunities](COMPETITIVE-4A-PLAN.md) vs 227 for the base on those states. This comparison also includes tactics and value guidance. No alternative match outcome is inferred.

Example from `4c/0-original-learned-score-neural-belief`, `m2:a:r13`, turn 6. Starmie had shown Surf. The conditional marginal gave Recover and Thunder Wave .333 each, Thunderbolt .247 and unknown .013. Alakazam's Recover received a −.02956 penalty versus −.01707 for switching to slot 4. Recover still narrowly led. Species frequency alone would have switched. Neither statement predicts Starmie's actual next choice.

Ordinary switches numbered 365/6,656, 353/6,577 and 336/6,640. Policy compute took 17.21, 17.68 and 17.83 seconds respectively, scoring 5.98, 6.76 and 5.89 game points per inference second. The frozen position model on 48,289 observations scored .16985 Brier / .51391 log loss vs .17485 / .52236 for material alone. This measures outright wins from observed states, weighting each game and side equally. Draws count as nonwins for both sides in that task.

## Predicting a uniformly drawn hidden move slot

This is an exact-name prediction target, conditional on four distinct equipped moves. [Controlled masks](../diagnostics/belief_evaluation.py) hide at least one move and give every reveal count equal weight. Each top-k figure is the fraction of hidden names in the first k predictions, averaged over observations. The top predicted class can never have more than one slot's share. Lower loss is better.

| Population and model | NLL | Multiclass Brier | Top 1 / 3 / 5 % |
|---|---:|---:|---|
| Local global | 2.65267 | .91582 | 17.45 / 38.67 / 57.20 |
| Local species | 1.45775 | .65666 | 44.92 / 80.90 / 92.58 |
| Local conditional | 1.34471 | .61651 | 46.96 / 83.25 / 93.58 |
| Human complete global | 2.53563 | .90993 | 12.15 / 35.45 / 53.25 |
| Human complete species | 1.65355 | .70902 | 41.95 / 77.15 / 91.04 |
| Human complete conditional | 1.54940 | .65894 | 43.50 / 79.63 / 91.57 |

Local conditional minus species log loss was −.11304 with descriptive eight-team bootstrap [−.17576,−.06110], Brier −.04015 [−.06056,−.02176]. Only eight correlated clusters with overlapping sets. The 180 qualification masks from 12 slots absent in the original pack improved 1.74927 → 1.57375. The 180 repeated-set masks improved 1.19009 → 1.08211. All local target names appeared for their species in fit. No remaining held-out team claim.

| Visible moves | Local masks | Local species → conditional NLL | Human masks | Human species → conditional NLL |
|---:|---:|---:|---:|---:|
| 0 | 48 | 1.88883 → 1.88883 | 1,316 | 2.02840 → 2.02840 |
| 1 | 192 | 1.66560 → 1.61346 | 5,264 | 1.82618 → 1.80722 |
| 2 | 288 | 1.36593 → 1.24245 | 7,896 | 1.56589 → 1.46767 |
| 3 | 192 | .91064 → .63409 | 5,264 | 1.19372 → .89433 |

With three reveals only one slot remains. Top-1 was 85.94% versus 78.13% on local sets and 74.87% versus 69.43% on supported human sets. The change in difficulty across reveal counts matters. Compare variants at a fixed count. Across all local masks conditional unknown mass averaged 1.34%, zero support .87%. The human equivalents were 1.10% and 2.88%, with .53% of target mass from species–move names absent in fit. Highest-name calibration (prediction/observed fractional hit, n) in the four populated local bins starting at .2 was .294/.293 (290), .492/.528 (297), .705/.909 (33), .921/.950 (100). Human bins starting at zero gave .181/.223 (51), .292/.281 (8,425), .488/.485 (7,608), .689/.676 (846), .932/.922 (2,810). Counts describe masks, not independent events.

## Training evidence and bias

[Metamon parsed replays](https://huggingface.co/datasets/jakegrigsby/metamon-parsed-replays/tree/7d82b873647dee35a62e7b63cd253e5d273cbe87) by Grigsby et al., [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/). Only local aggregate counts were fitted. No downloads or release of data, weights or personal fields. The [extractor](../diagnostics/prepare_move_beliefs.py) reconstructed the original byte-for-byte 7,760 paired game stream from the retained 192 MiB slice, keeping 5,973 fit games separate from 701 validation and 1,086 later check games.

Of 68,865 fit actor records, 5,562 lacked a corroborated move, 838 came from unsupported games, 13 had copy risk. This left **62,452 records** across 119 species in 5,896 games. Sizes 1/2/3/4 occurred 17,045/20,431/15,422/9,554 times. The public single-move validator accepted all retained fit combinations individually. Its catalog has 3,419 entries over 148 species. An unseen move on a partial set contributes no negative example. Commonly announced attacks can be overrepresented.

Of 11,897 check actors, 10,505 had admitted records, 9,188 partial. Exclude one complete record outside legal support. The remaining 1,316 sets × 15 masks yield 19,740 examples, all scored. They disproportionately represent long-lived, frequently active Pokémon that revealed four distinct moves. This does not establish accuracy on all private human sets. Static masking also omits the way actual players choose when to reveal a move. We use the actual public histories and withheld reference sets for a separate local evaluation.

## Actual public reveal windows

Of 24,009 neural snapshots, we skipped 13,387 repeated windows, 416 with no active opponent and 2,557 fully revealed sets. All 7,649 eligible windows scored. The offline evaluator verified the opponent's original equipped set against the assigned fixture after play. The online table took only species and public reveals. No names in the local labels were unseen in fit.

| Predictor | Log loss | Brier | Top 1 / 3 / 5 % |
|---|---:|---:|---|
| Global | 2.82759 | .93532 | 16.35 / 32.81 / 49.19 |
| Species | 1.75089 | .77319 | 31.32 / 73.70 / 89.66 |
| Conditional | 1.68489 | .75636 | 32.30 / 76.01 / 90.64 |

For 0/1/2/3 public reveals there were 3,270/2,871/1,191/317 windows. Conditional log loss reductions were 0/.063/.135/.517. Original and qualification reductions were .027/.106. Among the 317 last-slot windows, top-1 increased from 56.47% to 75.71%. Mean conditional unknown mass was 1.44%, zero direct support .092%. Calibration in populated bins was .289/.282 (6,378), .492/.465 (1,110), .664/1 (40), .927/.942 (121). Reveals depend on the matchup, survival and chosen actions. Thousands of windows still come from eight related teams.

## Integrity and provenance

In `runs/competitive-3e-4c-1/`, all 2,669 phase inventory entries rehashed. All 48,289 submissions were linked and 24,009 neural traces replayed. No invalid actions, unknown labels, warnings, caps, timeouts, crashes, cancellations, quarantines or missing games. Port 8000 cleared after the last cell. Detached official checks matched 2,016 neutral attack profiles including 1,184 beyond 4A. No setup battles. Fitting took 50.62 s. Live collection plus cell audits took 476.41 s, sampled CPU 428.66 s, sampled peak process-tree RSS 1,130 MiB, game directories 1,370.8 MiB. Phase total including checks 723.18 s. No GPU training.

| Local file | SHA-256 |
|---|---|
| `moves-fit.json` | `06927aee455836920e2b41528da47baa6becc714bc34f0fdb3d63fb47d1ffdd8` |
| `moves-check.json` | `c172b799ef555d68da8695ee787209d7338cf634d48428776685efc432f6a58a` |
| `move-support.json` | `1e160523578f15d13168a63a3652fc57ef4c2ea2cbe43078a4a98ce56b0f2949` |
| `oracle-hidden.json` | `77716047796a327850d16ca507111d03ee1a6789963f825056c353be6508e9a7` |
| `belief-masks.json` | `c3eec2b67bb6b9fd5bc2f7454216c3e2dba517520d25549f84e55f0b4bd43320` |
| `belief-observed.json` | `6cab90efd4a70006edd9e6f4f350f39340bf9fff856a90dddbe10defc6f5a86f` |
| `choices-4c.json` | `d23aa37f4c959a29e906072865db6f4a3ce50f5eda60ee66f8ab8b3f558f986f` |
| `value-transfer-4c.json` | `26fa6e8b1a5c028ac4f281f23148f435933a442944f81c79a15e649406e6816d` |
| `4c/freeze.json` | `1f659536b6d07251394a3c54a6126e10ff107f13b1c4db76f21c0a1f6ff1350c` |
| `4c/metrics.json` | `679664495f63fa4b4c24b7ef51d1ee510684feb7914f8d6a2d93a403fde48c4a` |
| `4c/hashes.json` | `152a4e0482a5b3ba0557267f32ccdf6441ef6e388328168c1b22efa49a0ab7d0` |

## Commands and tests

Arguments to `.\.venv\Scripts\python.exe -B diagnostics/competitive_budget.py` in the [campaign environment](COMPETITIVE-RESEARCH.md). All IDs consumed. The 4A dry join re-read existing games. Focused suites passed 68 then 69 tests. Offline 729 passed, 1 expensive retained replay skipped, 14 integrations deselected, one Starlette deprecation. After collection, 23 targeted checks passed including same-menu reconstruction, label isolation and dispatch ordering.

~~~text
4c catalog 180 diagnostics/build_move_support.py --output runs/competitive-3e-4c-1/move-support.json
4c fit 420 diagnostics/prepare_move_beliefs.py --output runs/competitive-3e-4c-1/moves-fit.json --check-output runs/competitive-3e-4c-1/moves-check.json
4c expanded-oracle 240 diagnostics/check_hidden_tactics.py --catalog runs/competitive-3e-4c-1/move-support.json --output runs/competitive-3e-4c-1/oracle-hidden.json
4c focused 300 -m pytest -q -p no:cacheprovider -m "not integration" --tb=short tests/test_move_belief.py tests/test_belief_evaluation.py tests/test_prepare_move_beliefs.py tests/test_comparison.py tests/test_projection.py tests/test_competitive.py tests/test_player_boundary.py
4c dry-join 400 diagnostics/belief_evaluation.py --phase 4a --output runs/competitive-3e-4c-1/belief-dry-join.json
4c masks 400 diagnostics/belief_evaluation.py --phase masks --output runs/competitive-3e-4c-1/belief-masks.json
4c preflight 280 -m pytest -q -p no:cacheprovider -m "not integration" --tb=short tests/test_move_belief.py tests/test_belief_evaluation.py tests/test_prepare_move_beliefs.py tests/test_comparison.py tests/test_projection.py tests/test_competitive.py tests/test_player_boundary.py
4c offline 360 -m pytest -q -p no:cacheprovider -m "not integration" --tb=short
4c collect 2400
4c report 200 diagnostics/competition_summary.py 4c
4c observed 400 diagnostics/belief_evaluation.py --phase 4c --output runs/competitive-3e-4c-1/belief-observed.json
4c diagnostics 240 -m pytest -q -p no:cacheprovider -m "not integration" --tb=short tests/test_campaign_audit.py tests/test_belief_evaluation.py tests/test_move_belief.py
4c choice-audit 300 diagnostics/belief_choices.py --phase 4c --output runs/competitive-3e-4c-1/choices-4c.json
4c transfer-4c 300 diagnostics/value_transfer.py --phase 4c --output runs/competitive-3e-4c-1/value-transfer-4c.json
~~~
