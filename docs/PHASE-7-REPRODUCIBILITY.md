# Phase 7A–B | Reproduce the forecast comparison

[Results](PHASE-7-STATUS.md) · [Method](PHASE-7-METHOD.md) · [Frozen plan](PHASE-7-PLAN.md) · [Configuration](../configs/phase7.json)

## Start here

The portable path needs Python and NumPy. It reads 90 four-game blocks and a replay summary. It recomputes the forecast differences, both bootstrap variants and the advance criteria. The replay counts are recorded aggregates. This command does not recompute search from raw game states.

~~~powershell
.\.venv\Scripts\python.exe -B -m diagnostics.phase7_results
.\.venv\Scripts\python.exe -B -m diagnostics.phase7_results --json
~~~

[Block totals](phase7/blocks.csv) · [Replay summary](phase7/replay.json) · [Calibration and slices](phase7/breakdown.json) · [Post-hoc attribution](phase7/attribution.json) · [Chart](phase7/switches.svg)

Each CSV row identifies a roster pack, fixed opponent and unordered pair. It records verified terminals, represented games, raw eligible and switch counts, the sum of per-game switch rates, and sums of per-game means for the six variants. Divide metric sums by represented games. The original and resampled means use the same weights. The comparison and a byte-identical chart reproduced in a temporary directory with just the first two data files, `configs/phase7.json`, `diagnostics/phase7_results.py`, `diagnostics/switch_chart.py` and NumPy. The chart command below requires a fresh destination. Edge 159.0.4402.72 checked 45 labels and found no overlap or clipping in the final figure.

~~~powershell
.\.venv\Scripts\python.exe -B -m diagnostics.switch_chart --output docs/phase7/switches.svg
~~~

The portable CSV is byte-identical to the supervised export. The two exported JSON files use LF in Git and parse identically to the Windows originals. [Release tests](../tests/test_switch_release.py) pin the five public files. No per-decision observations, private journals, models or end logs are included in the release.

## Consumed campaign

The commands below ran once, in this order, on the workstation. **Do not rerun the four budget commands.** The ledger rejects a reused directory or completed phase. The prior runtime and source pins are [documented in Phase 6](PHASE-6-REPRODUCIBILITY.md). The run used Python 3.14.3, CPU PyTorch 2.10.0, NumPy 2.5.2, poke-env 0.16.1, Node 24.19.0 and [Showdown 2f5b273](https://github.com/smogon/pokemon-showdown/tree/2f5b273925862ac242b419086c1e7a8868b51da1). No new dependencies, external data or paid services. The search replay still uses prior [Metamon fit aggregates and attribution](PHASE-5-REPRODUCIBILITY.md) for hypothetical menus.

~~~powershell
. .\scripts\env.ps1
$env:PYTHONPATH=".local/event-deps;.local/value-api;.local/value-deps"
$env:PYTHONUTF8='1'
$env:OMP_NUM_THREADS='1'
$env:OPENBLAS_NUM_THREADS='1'
.\.venv\Scripts\python.exe -B -m diagnostics.phase7_budget init
.\.venv\Scripts\python.exe -B -m diagnostics.phase7_budget learn
.\.venv\Scripts\python.exe -B -m diagnostics.phase7_budget panel
.\.venv\Scripts\python.exe -B -m diagnostics.phase7_budget review
~~~

| Supervised job | Game slots | Time used / allocated | Sampled CPU s | Peak process tree |
|---|---:|---:|---:|---:|
| Verify splits and fit | 0 | 76.83 / 600 s | 75.31 | 773 MiB |
| Fresh local panel and audits | 360 | 269.81 / 1,200 s | 238.86 | 1,073 MiB |
| Forecast reconstruction and search replay | 0 | 66.36 / 900 s | 67.58 | 826 MiB |
| Total | 360 | 413.00 / 2,700 s | 381.75 | 1.05 GiB peak |

All three jobs closed successfully. No overrun, replacement, resume, or borrowed allocation. Size on disk after the last ledger write was 769,132,754 bytes. The supervisor sampled processes every half-second. Shared pages may be counted more than once and short-lived processes can be missed. The clocks exclude authoring, tests, post-hoc analysis and documentation.

### What trained?

The 62,228 original verified examples reproduced exactly across the four development archives. There were 45,749 fit (2,845 switches), 7,781 validation (580) and 8,698 calibration (560). No Phase 5 transfer/final or Phase 6 final examples entered learning. Both new variants used 9,891 parameters each across three seeds, 3,297 per network. Each ran 1,440 optimizer steps per seed. All 8,640 supervised updates were confined to the new networks. No gradient hit the norm limit of 1. The saved joint artifact for both ensembles is 737,761 bytes.

| Variant | Chosen epochs for seeds 71 / 72 / 73 | Validation losses at chosen epochs | Temperature / offset | Calibration loss |
|---|---|---|---|---:|
| Extra features zeroed | 16 / 16 / 15 | .19291 / .19374 / .19496 | 1 / 0 | .19431 |
| Public context | 16 / 16 / 15 | .17599 / .17581 / .17795 | 1.125 / −.25 | .17672 |

Four of six heads selected the final allowed epoch. Convergence is unknown. Calibration adjusted the full model's loss only slightly from .17685. Both probability vectors reproduced exactly after checkpoint reload on the calibration split. The reviewed panel uses the predeclared public variant regardless of reference results.

### What played?

The tactical observer went **216–144–0** on 360/360 games. Against Tempo, Pivot, Gen 1 heuristic, V5 and Moderate respectively the tallies were 39–33, 34–38, 51–21, 41–31 and 51–21. These results describe the data source. The new model controlled zero live games.

All 15 cells passed the original competition and reference audits with balanced team assignments, 180 roles per side and no overlaps with the 10,128 indexed prior campaign games. Each game ran on 127.0.0.1, concurrency one. Across 28,960 decisions, the recorder preserved 38 known Clamp annotation warnings, zero unexpected warnings and 51 unknown intended labels. There were no invalid actions, timeouts, crashes, cancellations, caps, quarantined terminals or missing games. The local server closed after each cell. The detached replay process exited successfully. No Showdown listener or associated planning worker remained at verification.

Of 14,383 tactical observer requests, 9,361 qualified. Exclusions were 1,404 forced or missing living pair, 1,814 move and 241 switch intentions without a genuine choice, 1,512 engine actions without a genuine choice and 51 unverified or unpaired. These statuses describe the request or the paired target as applicable. The replay selection ignored label eligibility. The [joint prediction audit](../diagnostics/phase7_quality.py) reloaded the weights, matched all 9,361 probability records and verified both conditional distributions and snapshot identities. The action probe replayed 2,880 requests with no additional game dispatches.

## Local evidence and checks

Paths below are relative to `runs/switch-7-1/` except where noted. The 228-input freeze includes the unrelated local `configs/eligibility-preparation-inputs.json` as part of the workspace-wide inventory. A clean source clone cannot reproduce the local training run without retained artifacts and the original source bytes. The [prior inventory pins](../configs/phase7.json) include the post-repair Phase 6 freeze. Only the development population is used for learning. Historical final game indices support disjointness, and a separate test reads the retained cap.

| Evidence | SHA-256 |
|---|---|
| `phase7.json` | `967f92c48283c1ec6881059aee9b7f7b8091c909ef71e6bdc7cc6ff66f2bf6ef` |
| `PHASE-7-PLAN.md` | `a873b9b17fe38e284318ae6b38b6cdfdaebf81d91e98b4f98e09341a5b945159` |
| `ledger.json` | `da5881e38c8a5cafebf8496bb2cb3546eeaccf5bdede4f796ae8cbe03d153fd5` |
| `learn/hashes.json` | `4d59121824f22c4003ae96de6a55d2ff749dcb86d6ee7b84917041547ff7db88` |
| `learn/partitions.json` | `d80721e9f67917e14369d4b26f9b0890e54024d242f34b14ffcc6292cf0c18bd` |
| `learn/switch.json` | `b1562f25619d95a5c8ffa5f472703e192ecf8eb27c9f0836c930720eaa73d0e8` |
| `panel/hashes.json` | `3c23318f5ca91bef034a5d54a2b296347db28d64959fab6482e00d3a11a9c250` |
| `review/hashes.json` | `3778c6a61ba2dfd5a2b99f9b98eaf1d0dbfa017b65cad188c0011409b70c8ed5` |
| `review/forecasts.jsonl` | `cc3ae7ce7cc5f50cae0cb15b1b6cf36c4844666b90ee74d7ca155f5b7888523f` |
| `review/actions.jsonl` | `3caa860f3ccbb7401a28045c6dd3d84896953c07596c2f4bc7688f3742e3fd47` |
| `review/blocks.csv` | `f8a18d870177655725fab95ddaf5624c50f51a0412f370f00490523e1fad89c4` |

The [post-hoc command](../diagnostics/switch_review.py) verifies the ledger, three job logs, all three inventories, previous game disjointness, the original requests and the direct/search split. It reuses the recorded tactical scores to reconstruct gating. It does not rerun the simulations or train anything. The supervised jobs finished before this diagnostic was written. It cannot affect the eligibility decision. Use the environment above for these checks.

~~~powershell
.\.venv\Scripts\python.exe -B -m diagnostics.switch_review
.\.venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider -m "not integration" --tb=short tests/test_phase7_switching.py tests/test_phase7_panel.py tests/test_phase7_results.py tests/test_switch_release.py -rs
.\.venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider -m "not integration" --tb=short -rs
~~~

29 focused tests passed. The offline suite passed 817 tests in 77.75 s with one historical 4B pre-dispatch test skipped, 14 integrations deselected and one Starlette/AnyIO deprecation warning. A preparation replay with arbitrary test weights on 192 earlier development requests reached 87 searches. It checked plumbing only. Zero test games. The consumed live panel is the only new battle data. The historical V6 adaptation attempts remain incomplete.
