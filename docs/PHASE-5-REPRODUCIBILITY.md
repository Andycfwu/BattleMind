# Phase 5 | Experiment record

[Findings](PHASE-5-STATUS.md) · [Decision walkthrough](PHASE-5-WALKTHROUGH.md) · [Plan](PHASE-5-PLAN.md) · [Additional diagnostics](PHASE-5-ANALYSIS.md)

## Inputs and scope

All games use local `gen1ou`, concurrency one. The reviewed checkout is [Showdown 2f5b273](https://github.com/smogon/pokemon-showdown/tree/2f5b273925862ac242b419086c1e7a8868b51da1), Node v24.19.0, Python 3.14.3, poke-env 0.16.1, PyTorch 2.10.0+cpu, one inference thread and NumPy 2.5.2. No dependency upgrades. The [descriptive comparison](../diagnostics/phase5_collect.py) uses the existing 300-turn and 60-second game limits. Only the local server listens on 127.0.0.1. The synthetic engine worker has a JSON pipe and no battle-server connection.

The two new [reserved reference strategies](../src/battlemind/planning/references.py) first appear on the locked evaluations. Tempo gives more weight to status and trades. Pivot can heal and switch away from high revealed pressure. They are locally authored and lack external ratings. The pinned Metamon GymLeader import expects `poke_env.environment.Battle`, and EmeraldKaizo expects `poke_env.environment.battle`. Both probes still failed. Gymnasium 1.3.0 also exceeds its 0.29.1 ceiling. Neither policy is in the panel. See [compatibility notes](COMPETITIVE-QUALIFICATION.md).

BattleMind reuses public fit aggregates from the [4C catalog](COMPETITIVE-4C-PLAN.md). Source attribution goes to Jake Grigsby et al., [Metamon parsed replays](https://huggingface.co/datasets/jakegrigsby/metamon-parsed-replays/tree/7d82b873647dee35a62e7b63cd253e5d273cbe87), [paper](https://arxiv.org/abs/2504.04395), [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/). Noncommercial local research. No new download or redistribution of their data. Every new evaluation team was authored locally. The public results export contains only aggregate local schedule results.

## Frozen inputs

| Object | Local path | SHA-256 |
|---|---|---|
| Protocol | `configs/phase5.json` | `d3aace96d6ca1006301d136f8fdefe668a6329727cdc25e6a841842af9d21bf2` |
| Prior neural actor inventory | `runs/action-phase3b-1/hashes.json` | `eb46e75ca3f57ed03dc04d8e989883d29a7351fe68e6804f851493add7f19b4c` |
| V4 predictor | `models/v4-supervised.json` | `44a403e1771cf15f31987a08d31c7856900f04d3fc2eca2c957a23704f04a252` |
| V5 checkpoint | `runs/v5-acceptance/selected.json` | `35c2071bf94364bd8812a196091ab06c0d7c1fa994a6e0a4003c23d2ac8bcd6e` |
| Public move-set fit counts | `runs/competitive-3e-4c-1/moves-fit.json` | `06927aee455836920e2b41528da47baa6becc714bc34f0fdb3d63fb47d1ffdd8` |
| Public single-move support | `runs/competitive-3e-4c-1/move-support.json` | `1e160523578f15d13168a63a3652fc57ef4c2ea2cbe43078a4a98ce56b0f2949` |
| Value ensemble | `learn/value.json` | `ed6d3be4d132ac3ecfe8d6a83bd534f88f72168fabedaf0249e377fde8b9e4df` |
| Response ensemble | `learn/reply.json` | `346001d9d42a18595c35982c1b3e7c953380fa2c3c81cccc06962fc1deb34f41` |
| Supervised forecast inventory | `learn/hashes.json` | `6d792f2738bd38c181db83b107abb923b93f62c5b8be50ef395c94567cdcc416` |
| Detached bridge | `scripts/planning-sim.cjs` | `baedf57d7fbf06ec75c3a2242b689f3a2f935775112ff3b95bfd39d182dae269` |
| Transition and replay qualification | `checks-qualification.json` | `3b8439a3356bc9af9489c848d65f8ac4be6adde5f99d15d8073f2caefc9e0518` |
| Frozen selection | `choice.json` | `12f56806a6e1150247138748fd9615a104b7f6db4d54e97a42c61745f7a11643` |

Unless rooted at a repository directory, paths are relative to `runs/planning-5-1/`. Each collection has its own `freeze.json`, `requests.jsonl`, named cell folders and audit reports, `games.json`, `metrics.json`, `closure.json` and `hashes.json`. The ledger records jobs, CPU and memory samples and unused reservations. The budget measures supervised command time and excludes implementation, human review and documentation. SHA-256 is over actual bytes. Git newline conversion may change local hashes. Preserve the exact retained inputs for forensic replay.

The initial collection and supervised fit precede implementation of the search entry points. Their earlier freezes retain the original source digests. The runner, competitive dispatch and collection worker subsequently gained planning support. Their pre-search bytes cannot be recovered from hashes alone. The [qualification check](../diagnostics/phase5_collect.py) distinguishes two changed dispatch files in the fit manifest from the frozen training code. The final qualification, selection and both evaluation phases pin the same complete live source. Code and artifacts from the historical campaigns remain subject to their original compatibility checks. Earlier development data were checked against their retained inventories and joined on the run manifest digest and match index.

The [runner](../src/battlemind/runner.py) accepts `plan-flat`, `plan-expect` and `plan-tree`. The [model loader](../src/battlemind/competitive.py) requires the three original 3B actor files, the public 4C aggregates, the new forecast inventory, matching pinned sources, and the reviewed engine/runtime. Native training and historical weights remain outside Git. A source-only checkout can reproduce the score comparison and inspect the aggregate forecasts. It cannot run this frozen player by itself.

## Commands used

Historical record only. Do not repeat consumed jobs. In PowerShell the environment for each invocation was

~~~powershell
. .\scripts\env.ps1
$env:PYTHONPATH=".local/event-deps;.local/value-api;.local/value-deps"
$env:PYTHONUTF8='1'
$env:OMP_NUM_THREADS='1'
$env:OPENBLAS_NUM_THREADS='1'
~~~

Each line below lists the arguments to `.\.venv\Scripts\python.exe -B diagnostics/phase5_budget.py`. The [supervisor](../diagnostics/phase5_budget.py) rejects duplicate job names, a changed plan, unavailable phase seconds and occupied or consumed live outputs. It signs no external claims. Local process samples can miss short-lived work.

~~~text
init
checks panel 120 -m pytest -q -p no:cacheprovider -m "not integration" --tb=short tests/test_phase5_panel.py tests/test_comparison.py tests/test_competitive.py tests/test_player_boundary.py
fit collect 1200
anchors collect 900
checks models 120 -m pytest -q -p no:cacheprovider -m "not integration" --tb=short tests/test_phase5_models.py tests/test_phase5_panel.py tests/test_labels.py
learn train 2100
checks probe 360 -m diagnostics.phase5_probe
checks qualification 360 -m diagnostics.phase5_probe
checks search 150 -m pytest -q -p no:cacheprovider -m "not integration" --tb=short tests/test_phase5_search.py tests/test_phase5_panel.py tests/test_phase5_models.py tests/test_competitive.py tests/test_player_boundary.py
checks offline 360 -m pytest -q -p no:cacheprovider -m "not integration" --tb=short
selection collect 4800
checks reporting 150 -m pytest -q -p no:cacheprovider -m "not integration" --tb=short tests/test_phase5_report.py tests/test_phase5_search.py tests/test_phase5_models.py
transfer collect 1500
final collect 9000
checks focused 180 -m pytest -q -p no:cacheprovider -m "not integration" --tb=short tests/test_phase5_panel.py tests/test_phase5_models.py tests/test_phase5_search.py tests/test_phase5_report.py
checks verify 500 -m diagnostics.phase5_verify
checks quality 650 -m diagnostics.phase5_quality
checks report 180 -m diagnostics.phase5_report
checks reproduce 100 -m diagnostics.phase5_report --blocks docs/phase5/blocks.csv
checks closure 360 -m pytest -q -p no:cacheprovider -m "not integration" --tb=short -rs
~~~

The probe sampled opening positions. The later qualification used positions from opening through late game and superseded the probe before live search. Both were offline. The live comparison includes its own full policy replay, verified terminal accounting and disjointness checks. No historical training or unrelated battle-collecting test suite was run.

## Closing accounting

All 19 supervised jobs returned success. 150 cells consumed all 3,600 scheduled games. The supervisor charged **4,319.17 s** of the 21,600 s command allocation, about 72 minutes. Its sampled process trees used 3,926.91 CPU seconds, peaking at 1,696.3 MiB summed RSS. The resulting directory contains 8,931,457,579 bytes (8.32 GiB). It grew by 212 bytes between the last size sample and ledger close. No deadline exceeded. There was no second collection or model fitting attempt.

| Phase | Requested | Completed | Scored | Draws scored | Unknown intentions | Known warnings | Wall / limit s | Sampled CPU s | Peak MiB |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Additional fit data | 192 | 192 | 191 | 3 | 0 | 0 | 151.26 / 1,200 | 126.45 | 985.1 |
| Weak anchors | 144 | 144 | 144 | 0 | 162 | 64 | 77.03 / 900 | 63.95 | 827.6 |
| Supervised fit | 0 | 0 | 0 | — | — | — | 175.64 / 2,100 | 130.38 | 958.1 |
| Development selection | 576 | 576 | 576 | 6 | 26 | 30 | 683.76 / 4,800 | 653.56 | 1,354.8 |
| Familiar transfer | 384 | 384 | 384 | 1 | 15 | 20 | 349.45 / 1,500 | 296.95 | 1,296.8 |
| Held-out final | 2,304 | 2,302 | 2,302 | 21 | 487 | 354 | 2,393.42 / 9,000 | 2,241.14 | 1,696.3 |
| Checks and reporting | 0 | 0 | 0 | — | — | — | 488.60 / 2,100 | 414.47 | 1,176.5 |
| **Total** | **3,600** | **3,598** | **3,597** | **31** | **690** | **468** | **4,319.17 / 21,600** | **3,926.91** | **1,696.3** |

* `fit/0-fit1-learned-score-neural-tactical`, match 1, reached an Endless Battle Clause draw with a turn-count disagreement. The predeclared quarantine removed it from scoring and both learning tasks. The ledger retains the underlying completion and all four raw draws in this phase.
* `final/0-test2-pivot-plan-tree` match 0 and `final/1-test2-pivot-neural-belief` match 2 stopped at request turn 301. These are the same unordered team pair. Late turns involved Struggle and Recover in the first game and repeated Thunder Wave, switches and Recover in the second. Both were cleaned up, retained and unscored. No cleanup result became a reward.
* The 468 recognized poke-env messages concerned Wrap or Clamp annotations. There were zero unexpected client warnings, invalid actions, missing records, dispatch failures, timeouts, crashes, cancellations and cleanup failures. All 690 unknown intentions were engine choice or sequence mismatch suffixes across 24 games. They remain unknown even where terminal evidence is valid. Neither eligibility rules nor earlier data changed.

## What was checked

The [mechanic checks](../diagnostics/phase5_oracle.cjs) used a separate official battle stream. Cases were attack, voluntary switch, status, paralysis, recovery, replacement, win, loss, Wrap, Clamp, Hyper Beam, Struggle and sleep. The [probe](../diagnostics/phase5_probe.py) verified 35,236 candidate movesets and compared transitions with the detached worker. A preliminary timing-of-RNG discrepancy on paralysis and a missed sleep attempt were addressed before search qualification as described in the [freeze](PHASE-5-SEARCH.md#admission-and-evidence). These conditional checks do not prove exact reconstruction of a hidden live state.

The [cross-phase verifier](../diagnostics/phase5_verify.py) matched 16,613 inventory entries across the five collections. Its 3,600 new engine record hashes were distinct from one another and the 3,228 checked prior records. The training manifest used 2,016 games with zero intersections against 4,368 prohibited slots. Each phase passed the schedule, actual-seat, dispatch, terminal and cleanup checks. The per-cell audits replayed 156,976 neural and 158,502 reference decisions from their own frozen observations. In total **315,478** decisions were checked. Replaying a command cannot repair missing commitment evidence.

The post-collection [quality pass](../diagnostics/phase5_quality.py) verified weights, prediction agreement, partition separation and label joins. The [score reporter](../diagnostics/phase5_report.py) compared metrics with the raw reports and the CSV round trip. All 196 files in the live source manifest still matched the held-out freeze after testing. The closed job logs and phase budget sums were checked again without mutating the ledger. No active listener on port 8000, server, planner worker or supervisor lock remained.

Two additional read-only checks validated the documentation. Outside the workspace, an isolated copy of the report module, comparison statistics, reporting utilities, package initializer, configuration and CSV reproduced the chart byte-for-byte with Python site startup disabled and NumPy available. Separately, counting wins as two integer units and draws as one and resampling the resulting 12 × 12 paired block matrix gave +3.31523 points [−1.34398, +8.14085]. These checks do not collect games or invoke a policy.

Offline pytest results in job order were 42 panel, 15 model, 28 search, 748 broader, 18 reporting, 26 focused and **759 passed in the closing suite**. These overlap. The final suite took 79.83 s inside the 83.20 s job. One historical pre-dispatch-only 4B check skipped, 14 integration tests were deselected and the preexisting Starlette/AnyIO alias deprecation appeared once. The last run included the public CSV and chart regression. Campaign jobs provided the live coverage.

## Retained digests

Relative to `runs/planning-5-1/`. The ledger has no remaining games. Treat the directory as read-only.

| Artifact | SHA-256 |
|---|---|
| `ledger.json` | `11fc74f93d76c3a0e6ab398823ef9cd6951cfa9f8b3b89fd708594a34a1c2d55` |
| `learn/partitions.json` | `2e37fc79ecbc654c9c2d6f9430fd9ba037d89e5cc6f52075364a2b062947d5b5` |
| `fit/hashes.json` | `d9e70ccf7be930a4d85ac653fda0de5f0e8e0b5af37769cfdd85d8af5c371e43` |
| `anchors/hashes.json` | `43dfb4540d01f85319918dfc964702bf3d9506672d0ebec24eb241674f92145b` |
| `selection/hashes.json` | `9d923bf312d78719c23ef5175d6f576a9bea214ea8380db8f3a7158662673dad` |
| `transfer/hashes.json` | `49796f7d74c09c0d958ce0cca7d1bb4856b3de51cf3ee2d7a04ba0cec67ff195` |
| `final/freeze.json` | `bef3394f486f49c27a683273731330f96ed3a0d588b8bb007d0bd381d7f7b4c9` |
| `final/hashes.json` | `94296d7aae35d5952c088b8aa0d61e3f238be891115ce87b2f98b08cabacf3aa` |
| `final/metrics.json` | `b1465b6cc0f3f32cb30e3a55442647c581176c952178eb74513a0d4268aee787` |
| `checks-verify.json` | `6c1390b749e4ed1d88f9b141842fe2422fdd506ac490dd8f3a8ec8db25a88268` |
| `checks-quality.json` | `bf40f7566bd284b487bd2aa3a6217f4a27981e29eaabc01f03d2c29178200045` |
| `checks-report.json` | `956c49bb8fd4b04fd1a3b3f6244e882275c94489f579e5aba98b0b436e3d6aa2` |

### Portable evidence

Files in [docs/phase5](phase5/) contain only metrics, counts, losses, provenance hashes and rendered figures. The two scoreboard outputs are byte-for-byte copies. For the three aggregate JSON reports, Windows newlines were converted to LF and the parsed contents checked for equality. Use SHA-256 after LF normalization for these repository files.

| File | Source | LF SHA-256 |
|---|---|---|
| [blocks.csv](phase5/blocks.csv) | `blocks.csv` | `8ad1e003d625e2bd772ba879c09c3a9b80740ced37cd30e0b3b2701a31c3d371` |
| [scores.svg](phase5/scores.svg) | `scores.svg` | `ac81d4db685698e4cd80c5b6456c63013b69da6b6f72392d7a79b46dc37c4181` |
| [training.json](phase5/training.json) | `learn/trace.json` | `9ff30007daef3d745fffd30270db77de4140e8753a0ba3695c781df2cffb977f` |
| [validation.json](phase5/validation.json) | `learn/validation.json` | `3b42c3cc091729475f30f8b4973153e25ef3ce6d8db88ba74bdefe6cabfab61d` |
| [heldout.json](phase5/heldout.json) | `checks-quality.json` | `85ae9168ca6be17b77a3cb6e9f26d0446372a35ecb1c1ab097acc7b7ef887f9f` |
| [calibration.svg](phase5/calibration.svg) | Reply switch bins from `heldout.json` | `f9680e8cda21420abfdef788d2bc2be503c41fb1b501d5adbe005a316c3b78e5` |
