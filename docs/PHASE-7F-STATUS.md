# Phase 7F | Does the ranker earn a live test?

[Frozen plan](PHASE-7F-PLAN.md) · [Portable results](phase7f/summary.json) · [Block totals](phase7f/blocks.json) · [Roadmap](ML-SYSTEMS-ROADMAP.md)

**Hold 7E.** It reduced main-sample regret 37.2% against original search and 23.5% against the half-strength correction. Against 7D, the ranker picked the same action 942 times out of 960. Its 18 changes cost slightly more on average. The uncertainty includes gains and losses. No live default changed.

![Regret differences for the main sample and close calls](phase7f/comparison.svg)

## ML · 60%

A higher-budget reference draws 48 possible worlds and replies per candidate after all four methods choose. Regret measures how much reference score a method gives up relative to the reference's top action. For example, choosing a move scored 0.7 when the best scores 0.9 costs 0.2. This reference shares the planners' beliefs, leaf model and one-turn approximation. It cannot tell us what would have won.

The [panel builder](../diagnostics/decision_panel.py) used the 960 audited Phase 4 final games, separate from the later learning partitions and 7B–E comparison games. All 960 supplied one hash-selected eligible decision, including 480 from each player side. The first close decision per game gave 535 cases across all twelve team pairs, up from 34 positions in [7E](PHASE-7E-STATUS.md). Of these, 89 also belong to the main sample. The other 446 have zero weight there. The two analyses overlap. Only one-turn routes where the methods can intervene are represented.

| Frozen method | Main matches | Main regret ↓ | Main pair accuracy | Close matches | Close regret ↓ | p95 across all inputs |
|---|---:|---:|---:|---:|---:|---:|
| Original sampled | 888/960 | .011771 | 92.85% | **455/535** | .015277 | 14.28 ms |
| Half correction | 884/960 | .009662 | 92.50% | 443/535 | .018298 | 14.42 ms |
| 7D action value | **893/960** | **.006710** | **93.44%** | 443/535 | .013400 | 15.14 ms |
| 7E ranking | 891/960 | .007394 | 93.19% | 447/535 | **.013164** | 15.19 ms |

| Ranker minus control | Main changes | Main regret difference and 95% interval | Close changes | Close difference and 95% interval |
|---|---:|---|---:|---|
| Original | 42 | −.004377 [−.007114, −.001735] | 64 | −.002113 [−.006112, +.001502] |
| Half | 49 | −.002268 [−.004401, −.000330] | 86 | −.005134 [−.010911, +.000061] |
| 7D | 18 | +.000684 [−.001190, +.002564] | 28 | −.000235 [−.001494, +.000704] |

5,000 paired bootstrap draws resampled unordered team pairs within each pack, keeping all sides, cycles, generating agents and opponents together. The pair-cycle sensitivity analysis agreed on the main comparisons. For close decisions against half, its upper limit was −.000271 while the primary interval included zero. The primary rule stands. Only six pairs per pack share four teams each. These descriptive intervals have limited resolution. The two reference halves agreed 930/960 times on main and 492/535 on close.

### Where the models actually differ

On the 18 main disagreements the reference favored 7D ten times and 7E eight times. Both reference halves agreed on all 18. On close disagreements 7E led 16 to 12, with the halves agreeing in 22 of 28. The largest main differences in each direction illustrate what gets averaged.

- Snorlax facing Cloyster on turn 18. 7E chose Rest while 7D switched to slot 2. The reference scored Rest .863 and switching .335. Local game prefix `3a0268`, request `m19:a:r47`.
- Alakazam facing Snorlax on turn 40. 7D chose Psychic while 7E chose Recover. The reference scored Psychic 1.111 and Recover .756. Local game prefix `13ad4b`, request `m4:a:r94`. Scores can exceed one because they combine heuristic and learned preferences.

Main regret also changed direction by team pack. On original teams 7D scored .006718 against 7E's .009346. On qualification teams 7D scored .006702 against .005442. Across 480 games per generator, ranking had lower regret on imitation-generated states and higher regret on belief-generated states. Against both opponent groups its mean regret was higher than 7D. These are descriptive breakdowns of familiar rosters and previously analyzed games. They do not establish performance on new teams or human play.

## Systems · 40%

Checked archive hashes, team assignments, roles, game identities and historical policies. Indexed 41,044 player A requests and selected 1,406 unique observations. While searching in hash order, skipped 371 duplicate encounters and 16,223 bypasses. Screening stops once both samples are filled, so those counts cannot estimate full-archive routing rates. The historical player decision is replayed independently before deriving the tactical input used by the four-way [7E implementation](../diagnostics/ranking_probe.py). No private engine state enters inference.

- One CPU thread, one detached worker, 401 light and 1,005 broad decisions. 8,558 transitions per method, identical planner traces. 184 additional request-ID checks consumed 1,104 transitions. The reference consumed 149,760. The worker exited cleanly. Preparation took 68.42 s, scoring and checks 226.26 s, full run 294.78 s. No new battles or updates.
- [Read-only replay](../diagnostics/review_decisions.py) reconstructed both neural outputs, all 5,624 legal choices, scores and aggregates from frozen observations and saved simulation utilities. It does not replay simulator randomness. [Portable checks](../diagnostics/decision_results.py) need only Python and NumPy. Blocks store the schedule key, main count and sums, then close count and sums. Row order follows the table and columns are regret, agreement and pair accuracy.
- Seven of nine criteria passed. The ranker missed main agreement and the regret interval against 7D. No comparison triggered a clear regression flag. The latency ratio was 1.064 against a limit of 1.20.
- 861 offline tests passed in 76.77 s, including six new tests. One original-source 4B check skipped. 14 integrations deselected. Existing Starlette/AnyIO deprecation warning. No changes to policies, model weights or prior evidence.

## Reproduction

The [released summary](phase7f/summary.json), blocks and chart use LF and separate integrity pins in [the release test](../tests/test_decision_release.py). Raw local inputs and decisions remain ignored. Full replay needs the retained histories and checkpoints. The original run command refuses to overwrite the consumed directory.

~~~powershell
. .\scripts\env.ps1
$env:PYTHONPATH=".local/event-deps;.local/value-api;.local/value-deps"
$env:PYTHONUTF8='1'
$env:OMP_NUM_THREADS='1'
$env:OPENBLAS_NUM_THREADS='1'
.\.venv\Scripts\python.exe -B -m diagnostics.decision_panel --output runs/validation-7f-1
.\.venv\Scripts\python.exe -B -m diagnostics.review_decisions
.\.venv\Scripts\python.exe -B -m diagnostics.decision_results
.\.venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider -m "not integration" --tb=short -rs
~~~

Local `runs/validation-7f-1/complete.json` SHA-256 `ecc24e833297f20151989dfacc4e7b92da68f3b93f574839ab41393b836905e4`. That inventory pins the source manifest, panel, requests, choices, raw totals and summary.

**Phase 8 decision.** Stop iterating on which network better copies the reference. A bounded live test of 7D against the cheap tactical player and half correction would answer a different question about actual outcomes. A frozen opt-in adapter with replay parity and fresh balanced evaluation are still needed. Choosing 7D as a candidate now is exploratory. This study does not establish its superiority or authorize promotion.
