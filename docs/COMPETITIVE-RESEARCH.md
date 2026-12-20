# Protocol | Phase 3E through the integrated comparison

[Budget and frozen reference hashes](../configs/competitive-research.json) · [Driver](../src/battlemind/comparison.py) · [Statistics](../src/battlemind/comparison_stats.py) · [Diagnostics](../src/battlemind/battle_patterns.py)

## Questions fixed before collection

3E asks whether the frozen history prior improves score over the unadjusted three-seed Phase 3B player. The fit-count prior is a secondary control. The planned 4A ablation adds public tactical estimates to 3B. 4B compares value guidance to those estimates, with 3B as an anchor. 4C compares conditional hidden-move evidence to a frequency baseline and disabled belief. The independent final devotes all five cycles to the integrated conditional agent and 3B, 480 games each. This protects power for the primary question. Development already includes stepwise ablations. Qualification teams will be used in development, so only *games* are fresh. The two opponents are related. No claim about unseen people, teams or other formats.

Each cycle crosses original and qualification packs with frozen V2 and V5 c1. Every arm plays 24 games within each cell. Each of six pairs has opposite team assignments in both challenger positions. Check actual engine seats. Use the plan's root seed plus cycle, common across arms, alternating arm order each cycle. Legal ties use request order. Showdown draws its own randomness. No paired trajectories or counterfactual outcomes. The plan allocates 288/384/576/576/960 games. No independent live tests or repairs are planned. No historical acceptance reruns, updates from evaluation, or game retries.

## Evidence and stopping

Before any request hash the sources and plans, load pinned artifacts through their strict loaders, validate all teams and freeze every cell. Store the freeze locally with the cell manifests. Launch the reviewed original engine on 127.0.0.1 port 8000 with concurrency one and a fresh managed server per cell. Limits remain 300 turns, 60 seconds per game, 600 per cell. Charge a slot immediately before dispatch to battle_against. Never resume a consumed directory. Cross-check engine record hashes and run-manifest SHA-256 plus match index. Replay both neural decisions and V5 predictions. Require exact observation hashes, submissions, journals and agreement of summaries with terminal records. Check engine identities, legacy terminal results and roles separately from intended-choice labels. Preserve mismatch suffixes. A verified terminal can have unknown intended choices. No training eligibility is conferred.

A clean turn cap earns no score and remains in the denominator for incompleteness. Quarantine an otherwise recorded draw with the precise no-progress clause notice, single tie, correct room and public/internal +1 turn discrepancy as unsupported by the legacy terminal audit. Count zero competitive credit for it and disclose it as unresolved. Never change historical audit defaults. Unexpected warnings, invalid choices, timeout, crash, cancellation, leakage, evidence mismatch or cleanup failure block acceptance. Stop collection on detection. Keep all partial evidence. No budget transfers. The supervisor guards the process tree with a monotonic deadline including imports, collection, verification and reporting. Its last 30 seconds are for shutdown. The worker additionally reserves 90 seconds for reporting, requires 150 seconds remaining before a cell and 75 before dispatch, and cannot borrow from the final. Guard generated storage with 256 MiB headroom. Peak RSS and CPU are sampled and may miss short-lived processes. Time spent developing software is separate from the experiment commands.

## Statistics

Use the mean of four opponent × pack scores over completed supported games, win 1, draw 0.5, loss 0. Each 24-game cell and each arm also has W/L/D, win fraction including draws and a descriptive Wilson 95% interval. Report mean completed turns. Bootstrap 10,000 times with seed 20261220, sampling matched four-game blocks with replacement within each stratum, retaining the full block in both arms and recomputing denominators. Use percentile 95% intervals on differences. Never bootstrap decisions as games. Also bound each score by assigning unresolved slots 0 or 1 and subtract opposite endpoints. Only the final contrast is confirmatory. Require a complete audited schedule, ≥99% scored per arm, positive worst-case difference and lower interval above zero for a positive claim. Report whether the estimate reaches +5 points and separately whether the interval clears that margin. Flag opponent regressions of at least 10 points. Secondary analyses are descriptive. Do not optimize on final results.

Inspect choices, model routes, verified commitments, announcements, unknowns, switch shares, score per inference second and policy-call p50/p95/p99. Identify low confidence (maximum ordinary choice weight below .5), V2 disagreement, changes from base, unfamiliar identities, consecutive switches or attacks with no observed damage, status prevention, disabled stays, healing opportunities at ≤35% and nominal attack opportunities at ≤20% displayed opposing HP. Split turns 1–10, 11–25, 26+ and overlapping endgames with ≤2 own survivors. Fainting with a switch available cannot prove a switch would save the active. Skip absent next-request windows. Store first examples per game without usernames. No post-match information feeds the policies.

## Reproduction

Use the locked Python and optional local model environment from [qualification](COMPETITIVE-QUALIFICATION.md). Original weights and right-to-use local data are necessary. A clean source checkout lacks the retained checkpoints. Generated logs are private ignored files.

~~~powershell
. .\scripts\env.ps1
$env:PYTHONPATH=".local/event-deps;.local/value-api;.local/value-deps"
$env:PYTHONUTF8='1'
$env:OMP_NUM_THREADS='1'
$env:OPENBLAS_NUM_THREADS='1'
.\.venv\Scripts\python.exe -B diagnostics/competitive_budget.py init
.\.venv\Scripts\python.exe -B diagnostics/competitive_budget.py 3e focused 300 -m pytest -q -p no:cacheprovider -m "not integration" --tb=short tests/test_battle_patterns.py tests/test_comparison.py tests/test_competitive.py tests/test_player_boundary.py
.\.venv\Scripts\python.exe -B diagnostics/competitive_budget.py 3e offline 360 -m pytest -q -p no:cacheprovider -m "not integration" --tb=short
.\.venv\Scripts\python.exe -B diagnostics/competitive_budget.py 3e collect 1900
~~~

The final command authorizes only the already reserved 3E comparison in this campaign. Inspect `ledger.json`, `jobs/`, each phase's `freeze.json`, `requests.jsonl`, per-cell audits, `games.json`, `metrics.json`, `closure.json` and `hashes.json`. A different experiment needs a new plan, ledger and authorization.
