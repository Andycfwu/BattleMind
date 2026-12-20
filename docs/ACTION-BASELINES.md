# Phase 3A — learning to imitate a legal choice

[Plan](ACTION-BASELINES-PLAN.md) · [Roadmap](DEVELOPMENT_ROADMAP.md) · [Evidence protocol](BENCHMARKING_STRATEGY.md)

The CPU linear model matched **91.33%** of ordinary development-check choices
with equal weighting by battle, then side, then decision. This measures imitation
of a narrow group of related local bots. No new matches or external examples
were used. No live player, reward, eligibility rule, service or historical
experiment was changed.

## Model evaluation

Use the original V4 development assignment. All turns and both sides of a battle
share a single key formed from the run manifest SHA-256 and match index. All 108
fit and 36 check battles contributed both sides to ordinary evaluation. Check
selects the regularization strength and has been examined previously. These
numbers are validation results, with no independent final test.

| Ordinary menu baseline | Log loss, nats ↓ | Top-1 ↑ | Top-3 ↑ |
|---|---:|---:|---:|
| Uniform over legal options | 1.94019 | 45.19% | 73.97% |
| Smoothed frequency | 1.37575 | 50.09% | 86.24% |
| Conditional linear | **0.28278** | **91.33%** | **99.42%** |

All rankings use recorded menu order to break ties. **Uniform top-1 is a
first-option heuristic** because every probability ties. Actually sampling
uniformly would give 14.84% expected accuracy. Some menus have three or fewer
options. Prefer log loss over top-3. A separate replay of the original
deterministic generators matched all 9,599 actions. This reference knows which
bot generated a row and measures recording consistency only.

| L2 penalty | Fit loss | Check loss | L-BFGS iterations |
|---:|---:|---:|---:|
| 0.01 | .65265 | .67966 | 34 |
| 0.001 | .37237 | .39708 | 58 |
| 0.0001 | .24701 | .28278 | 101 |

The smallest tested penalty won at the boundary. No additional search was
performed. The linear-minus-frequency loss difference was −1.093 nats with a
descriptive 95% paired whole-game bootstrap interval of [−1.136, −1.046].
The interval conditions on this fit and selection. It excludes variation from
other training populations, new teams and opponent families.

The remaining weakness is switching. On 1,731 ordinary moves, exact action
agreement was 94.95%. On 235 switches, agreement including destination was
73.91%. These subgroups rebalance within the represented games and sides.
In raw counts the model picked a move for 68 actual switches and switched
instead of moving 27 times. The switch probability Brier score was .03938.
Top-1 ranged from 82.43% on switch-active to 93.34% on gen1-heuristic.
Calibration, split counts, turn slices and all baselines are in the report.

## How one action is learned

1. [action_data.py](../src/battlemind/action_data.py) pins the original
   development hash inventory, checks source files and both journals, and uses
   [audit_labels](../src/battlemind/labels.py) to reconstruct exact commitment
   sequences and observer joins. It checks submitted request IDs, command
   mappings, public history prefixes, revealed moves and normal outcomes.
   It uses the **chooser** snapshot and committed semantic ID for imitation.
   A request ID is local to a player. Never pair the two players by equal IDs.
   V4 lacks raw request-bound acceptance evidence. Verification establishes
   the retained menu and legacy command/commitment contract, without proving
   the completeness of each original private request independently.
2. [action_features.py](../src/battlemind/action_features.py) accepts only a
   frozen snapshot. A switch keeps its stable own slot for resolution but
   learns from its destination species, HP, status, recent switches and
   potential matchup. A move carries its identity, nominal power, accuracy,
   type and selected state interactions. Revealed moves provide approximate
   incoming pressure. Unknowns have explicit indicators. These are proxies,
   with no exact Gen 1 damage or effective-stat calculations. Against Alakazam,
   Starmie and Jynx openings shared Phase 2 value features. The new rows
   distinguish Surf from Lovely Kiss and the respective reserve options.
3. [action_baselines.py](../src/battlemind/action_baselines.py) counts how
   often a move or switch species was chosen when offered. It normalizes
   (chosen + 1) / (offered + 2) over the current menu. A previously unseen
   token starts at 0.5 before normalization. The linear alternative learns
   828 coefficients from fit-only feature names. Each candidate gets the dot
   product of its features and that shared coefficient vector. Softmax
   normalizes within the menu. Padding receives negative infinity and
   contributes zero probability. A state feature common to all candidates
   would cancel, so state information interacts with the candidate.
4. Minimize the weighted negative log probability of the demonstrated action
   plus half the L2 penalty times the squared parameter norm. Only the
   supervised loss updates coefficients. Generating scores, labels, identities,
   model provenance, battle outcomes and diagnostic fields never enter the
   feature matrix. No illegal predictions or probability mass occurred.
   Only legal rows are constructed, so there is no pre-mask global action
   vocabulary on which to measure illegal probability.

## Evidence and leakage checks

| Retained class | Fit | Check | Training treatment |
|---|---:|---:|---|
| Ordinary multi-option | 5,694 | 1,966 | Fit only on the first column |
| Forced multiple replacements | 792 | 257 | Keep separately |
| Engine action plus alternatives | 206 | 64 | Keep separately |
| Single legal choice | 491 | 129 | No decision skill |
| Total | 7,183 | 2,416 | 9,599 verified rows |

The [independent replay](../diagnostics/action_replay.py) checks hashes,
one-to-one menu/target joins, split disjointness, fit vocabulary and counts.
Using sparse Python arithmetic it reproduced losses and top-1 for all three
controls to within 1e−10. Among check menus, 211 repeated the exact learned
feature set of a fit menu after ignoring order and slot. Top-1 on the other
1,755 was 91.50%, versus 91.60% on repeats, independently reweighted.
Even distinct menus may differ only in HP. Familiar teams and shared
heuristic logic limit generalization. Exact repeats are not shared battle IDs.

[Tests](../tests/test_action_data.py) inject future history, unannounced moves,
altered provenance, stale commands, mismatched labels, duplicate keys and
held-out vocabulary. They check masks, illegal options, menu and slot
permutations, immutable snapshots, missing data, checkpoint rejection and
unchanged per-penalty coefficients after changing validation labels.
Validation can affect which penalty is chosen.

### What a spectator would miss

The extractor reads only side, turn, faint and move/switch announcements
from one recorded history. It drops private HP and slots, identifies a
replacement after a same-side faint in the same turn, and abstains on
ambiguous or missing announcements. Offline scoring uses the true request
stage to select a predicted event. This is an aligned diagnostic on these
local histories, not a raw spectator replay parser. It cannot certify a
complete legal menu, execution success or human intent.

- Recovered the announced ID for 5,979 of 6,806 moves, all 947 voluntary
  switches and all 1,221 forced replacements. No wrong non-abstaining matches.
  Abstained on 827 moves and all 625 engine choices.
- Among 7,002 genuine move-or-switch opportunities, 585 move selections went
  unannounced and 159 were marked prevented or waiting. Keeping only observed
  choices inflates switch share from 854/7,002 (12.20%) to 854/6,258 (13.65%).
- Missingness is selective. In that subset, 164/441 (37.19%) decisions with
  paralysis were missed versus 580/6,561 (8.84%) healthy. At HP ≤ one third,
  323/1,622 (19.91%) were missed versus 421/5,380 (7.83%) otherwise.
  Keep the verified local labels even when the action never appears publicly.

## Reproduction

Use the existing project environment and [CPU Torch dependencies](VALUE-NETWORK.md).
The following commands were run in PowerShell. The output path is consumed.
Choose a new path for a separately requested refit. Replay is read-only.

~~~powershell
$env:PYTHONPATH=".local/value-api;.local/value-deps"
.\.venv\Scripts\python.exe -B -m battlemind.action_baselines --output runs/action-phase3a-1
.\.venv\Scripts\python.exe -B diagnostics/action_replay.py --run runs/action-phase3a-1
.\.venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider tests/test_action_data.py tests/test_adapter.py tests/test_labels.py tests/test_player_boundary.py tests/test_value_network.py tests/test_value_phase2.py tests/test_policies.py tests/test_terminal_evidence.py tests/test_trajectory_contract_math.py
~~~

112 focused tests passed with one existing Starlette/AnyIO deprecation warning.
The retained export test skips when ignored files are unavailable. This was
a focused offline suite. No integration suite or simulator was started.

[Report](../runs/action-phase3a-1/report.json) · [Model](../runs/action-phase3a-1/model.json) · [Hashes](../runs/action-phase3a-1/hashes.json) · [Input inventory](../runs/action-phase3a-1/inputs.json)

The ignored directory also contains menus.jsonl and targets.jsonl linked by
battle plus decision ID. The 614 input digests include the trusted inventory.
Model SHA-256 is 5fd6e57e1eba4e4d0f9db9786a2707731466f1d2d921d22b46eb2349604890fb.
The CPU pipeline took 23.72 s before report writing, including 13.49 s verifying
and encoding and 9.03 s fitting and selecting. Sampled RSS was 883 MiB,
not a peak measurement. The three models together took 13.25 ms to score
the already packed validation data once. This excludes feature generation
and is not a live request benchmark. Output size was about 22.6 MB.

**Next decision.** A neural candidate should have to beat this linear model
on the same data and show where it helps, especially on switching. Before
making a strength claim, evaluate fresh matches against strong independent
opponents on disjoint teams. No such claim follows from imitation accuracy.
