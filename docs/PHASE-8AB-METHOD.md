# Phase 8 | How to inspect a live learned decision

[Plan](PHASE-8AB-PLAN.md) · [Results](PHASE-8AB-STATUS.md) · [Roadmap](ML-SYSTEMS-ROADMAP.md)

## ML · 60%

[LiveSearch](../diagnostics/live_search.py) accepts a frozen Gen 1 observer snapshot. The frozen actor and tactics give each legal action a starting score. Bypassed requests, including forced and automatic actions, keep their original handling. Deep positions retain adaptive search. For light and broad positions the existing planner considers two or three leading actions and simulates two or three hypothetical worlds. The public Phase 7 switch head adjusts the reply distribution. The detached simulator has zero access to the actual opponent's requests.

For each candidate, sampled relative utility U measures its average advantage over the tactical favorite in the same worlds, penalizing downside. Half search adds 2U to the initial score. The 10,753-parameter 7D network also estimates the value of each candidate. Its live blend adds 2U + 2(Q(candidate) − Q(favorite)). Both corrections are clipped to ±0.60. Unsearched scores remain unchanged. The model saw synthetic one-turn targets during supervised training. It is frozen during play. See [7D](PHASE-7D-PLAN.md) for the training objective.

For example, suppose a move trails by .15 on tactics. If U is .04, half search closes .08 of the gap. If Q favors the move by .05, the blend closes .18 and the move overtakes the favorite. These illustrative scores are in preference units. A learned adjustment can magnify a mistaken value estimate. Fresh games measure the consequences.

In the private local decision records, `route` identifies the underlying adaptive search and `method` identifies the live variant. Inspect `budget`, `planning.tactical`, `sampled_choice`, `half_choice`, `action_values`, `scores` and `chosen_action`. The field `unpenalized` comes from the original planner. On 7D turns the half choice is a diagnostic on the exact same search. The model never sees the opponent's pending choice, engine end log or result. A different decision does not tell us the result of taking the alternative.

## Systems · 40%

Earlier experiment inventories pin the runner and all source modules. A scoped adapter registers two research names in the dedicated worker and restores the original factories on exit. The process-wide registration only supports one sequential experiment, with the tested player as A and Tempo or Pivot as B. It is unsuitable for a shared server. Production commands and viewer defaults remain unchanged. The generic CLI cannot audit these research names outside the registration context.

[Parity](../diagnostics/live_parity.py) replays one-turn choices, scores, outputs and budgets from 7F and protected choices and budgets from 7E. [Collection](../diagnostics/live_compare.py) uses the normal client and separate journals. After each cell, the original validators compare requests, engine records, both players' decisions and terminal outcomes. Frozen policies replay from snapshots with freshly loaded weights. [The supervisor](../diagnostics/live_budget.py) accounts for allocations and actual dispatches, limits time and storage and samples process-tree CPU and resident memory. A final [read-only review](../diagnostics/review_live.py) checks the inventory, accounting, roles, decisions, latency and outcomes.

### Reproduce the score comparison

The public schedule strips raw journals, engine evidence and identifiers. Each record carries the policy, pack, opponent, match slot, outcome and length. The [report](../diagnostics/live_results.py) needs Python and NumPy. It rejects missing, unexpected and repeated slots. The chart command writes SVG to stdout.

~~~powershell
.\.venv\Scripts\python.exe -B -m diagnostics.live_results
.\.venv\Scripts\python.exe -B -m diagnostics.plot_transfer
~~~

### Local verification

Retained evidence and pinned local dependencies are required for private audits. No games are requested by these checks.

~~~powershell
. .\scripts\env.ps1
$env:PYTHONPATH=".local/event-deps;.local/value-api;.local/value-deps"
$env:PYTHONUTF8='1'
$env:OMP_NUM_THREADS='1'
$env:OPENBLAS_NUM_THREADS='1'
.\.venv\Scripts\python.exe -B -m diagnostics.live_parity
.\.venv\Scripts\python.exe -B -m diagnostics.review_live
.\.venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider tests/test_live_search.py --tb=short
.\.venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider -m "not integration" --tb=short -rs
~~~

The consumed collection command was `.\.venv\Scripts\python.exe -B -m diagnostics.live_budget` after the environment setup above. It refuses an existing directory. A fresh clone lacks the retained models, prior archives and ledger. The private reports stay local. No game replay or training is needed for the portable score analysis.
