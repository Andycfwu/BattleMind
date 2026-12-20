# Phase 3B — a neural model of legal decisions

[Predeclared comparison](ACTION-NEURAL-PLAN.md) · [Phase 3A control](ACTION-BASELINES.md)

## Walk through one decision

In the first ordinary validation switch in sorted development run and recorded
decision order, v2-vs-gen1-heuristic match 2, player a, request 3, Alakazam
faces Starmie. The menu has four moves and five switches. The recorded choice
was switch:4, Chansey. The Phase 3A linear model placed 82.06% on that option.
The three full networks averaged 96.28%. Thunder Wave received 2.94% from
the ensemble. These probabilities describe which choice the historical bot
would make. Winning after the switch is a different question.

1. [The encoder](../src/battlemind/action_policy.py) receives a frozen snapshot.
   Each known Pokémon contributes species, known moves, status, HP fraction
   and precision, displayed stages, move completeness and active/faint flags.
   Fit-only one-hot IDs encode names. Unseen IDs have no learned indicator.
   Unseen opposing Pokémon contribute an unknown count, never an invented set.
2. A shared 32-unit layer processes every Pokémon. The active vectors stay
   separate. Own reserves and revealed opposing reserves are summed separately
   and divided by six. Padding contributes nothing. The same Chansey keeps
   the same representation when its team slot changes.
3. Each option uses the same [Phase 3A descriptors](../src/battlemind/action_features.py)
   and an 80-unit layer. A switch also gets the target's learned vector. A
   shared 160/32-unit scorer combines this with team context, the turn,
   trapping, unseen counts and two prior turns of public event counts.
   Each score is one logit. Softmax divides each exponential by the sum over
   legal alternatives only. Reordering the menu reorders probabilities.
4. [The trainer](../src/battlemind/action_fit.py) minimizes negative log
   probability of the recorded action. A 96.28% prediction costs about .038
   nats when correct. Putting that much confidence on a wrong option can be
   very costly. This is why log loss matters alongside top-choice accuracy.
   AdamW updates weights from supervised examples only. Neither outcomes nor
   policy identity, future turns or the other journal enter the network.

Only ordinary multi-option menus train and score the neural model. A singleton
gets probability one. The offline distribution helper explicitly reports a V2
route for multi-option forced, mixed engine and uncertain menus. No live
agent registration, API or viewer change was made.

## Decision and results

Advance the full ensemble as an offline candidate under the declared rule.
Keep the frozen linear model for comparison. The three full seeds chose
epochs 11, 9 and 10 with check losses .27171, .27309 and .27267. Each beat
the linear reference on this split. The ensemble improved switch agreement
and cleared the 20 ms target. Its paired whole-game 95% bootstrap interval
for loss minus linear was **−.04824 to +.00346** over 1,000 draws. It includes
zero. Selection used the same 36 games and both arms saw the same narrow
policy families and teams. No established generalization or play improvement.

| Validation model | Log loss | Top-1 | Exact switch | Switch Brier |
|---|---:|---:|---:|---:|
| Phase 3A linear | .28278 | 91.33% | 73.91% | .03938 |
| Full ensemble | .25982 | 93.00% | 74.84% | .03444 |
| No explicit identities | .46192 | 84.67% | 42.79% | .03984 |
| No recent history | .31815 | 91.00% | 68.34% | .05076 |

5,694 ordinary decisions from 108 fit battles and 1,966 from 36 validation
battles, weighted by game then side then decision. Exact switch scores
rebalance within 235 demonstrated switches and include destination. The
identity ablation keeps type and power proxies. The history ablation drops
recent event counts and switch cooldown, retaining revealed moves and
current state. The generating bots have explicit cooldown logic. This
evidence does not show that deeper memory or human profiling would help.

Full top-1 early/middle/late was 92.42/93.59/94.14%, vs 91.03/91.83/90.13%.
Exact move agreement was 96.55%. Top-3 slipped from 99.42 to 99.15%.
Weighted ten-bin top-choice calibration error fell from .04145 to .02282.
The ensemble missed 65 switch opportunities and predicted 22 switches
instead of recorded moves. No illegal mass. All nine JSON reloads matched
batched probabilities exactly. Single-decision replay agreed within 1e−5.

Each network has 114,673 parameters. All nine fits and checks took 127.44 s
before report writing. One-thread CPU ensemble p50/p95/p99 was
1.06/1.52/1.81 ms including encoding after 20 warmups across the validation
requests. No HTTP or simulator time is included. Verified all 19 source
entries and 10 output digests in the [manifest](../runs/action-phase3b-1/hashes.json).
See [full metrics and epoch curves](../runs/action-phase3b-1/report.json).

## Reproduction

Requires the retained V4 development records, original Phase 3A exports
and the existing optional CPU Torch installation. The run directory is
single-use. Use a fresh name for any separately requested reproduction.

~~~powershell
$env:PYTHONPATH=".local/value-api;.local/value-deps"
.\.venv\Scripts\python.exe -B -m battlemind.action_fit --output runs/action-phase3b-1
.\.venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider tests/test_action_policy.py tests/test_action_data.py tests/test_adapter.py tests/test_labels.py tests/test_player_boundary.py tests/test_value_network.py tests/test_value_phase2.py tests/test_policies.py tests/test_terminal_evidence.py tests/test_trajectory_contract_math.py
~~~

[Tests](../tests/test_action_policy.py) cover legal masking, menu and team
permutation, metadata invariance, hidden information and future-event rejection,
feature ablations, explicit routing and frozen checkpoint loading. 116 focused
offline tests passed with one existing Starlette/AnyIO deprecation warning.
