# Phase 6 | Reproducing the evidence

[Results](PHASE-6-STATUS.md) · [Plan](PHASE-6-PLAN.md) · [Methods](PHASE-6-METHOD.md) · [Interruption](PHASE-6-REPORT-REPAIR.md) · [Walkthrough](PHASE-6-WALKTHROUGH.md)

## Review a result without running a battle

Run from the repository root with the editable package and NumPy. These commands read the public data, recompute both primary contrasts, and optionally draw a fresh SVG. Choose an unused output file.

~~~powershell
.\.venv\Scripts\python.exe -B -m diagnostics.phase6_results
.\.venv\Scripts\python.exe -B -m diagnostics.phase6_chart --output FRESH.svg
~~~

| File | What it supports |
|---|---|
| [blocks.csv](phase6/blocks.csv) | 936 blocks of four in schedule order within each row, including development. W/L/D earn 1/0/0.5. C means capped, Q means quarantined. Neither earns a score. |
| [forecasts.csv](phase6/forecasts.csv) | 432 reserved-opponent blocks. Each metric column sums eligible game means. Divide the total by eligible games, not turns. Row order preserves the audit's seeded resampling order. |
| [quality.json](phase6/quality.json) | Forecast diagnostics, reliability bin counts and weights, support, group breakdowns and prediction replay error. |
| [engineering.json](phase6/engineering.json) | Training curves, selected epochs, coverage, same-position controls, decision counts and measured inference times. Search latency arrays give p50, p95 and p99 in milliseconds. |
| [spotlight.json](phase6/spotlight.json) | One allowlisted, completed local replay. Run `.\scripts\start-phase6.ps1` for [interactive inspection](PHASE-6-WALKTHROUGH.md). |

The [portable reporter](../diagnostics/phase6_results.py) checks the configuration and every schedule key. The competition estimate averages pack × opponent differences on scored games. The [paired bootstrap](../src/battlemind/comparison_stats.py) draws four-game blocks with replacement within each such stratum, 10,000 times with seed 6012027. Keep allocations paired across arms. The supplementary pair bootstrap samples all appearances of the same pair together within its pack. The forecast estimate pairs all models on identical observer decisions and resamples 2,000 sets of whole four-game blocks with seed 6200. Neither interval includes new training seeds, teams or a new opponent distribution. Showdown's random outcomes are unmatched.

These checks reproduce aggregate calculations. They cannot reconstruct private journals from a public CSV. The weights, paired evidence, dependencies and licensed local inputs remain outside source control. No source-only claim of retraining or live model availability.

## What ran

Local `gen1ou`, one active game, `127.0.0.1:8000`. Python 3.14.3, poke-env 0.16.1, Node v24.19.0, [Showdown 0.11.11](https://github.com/smogon/pokemon-showdown/tree/2f5b273925862ac242b419086c1e7a8868b51da1), PyTorch 2.10.0+cpu with one inference thread, NumPy 2.5.2. No new runtime dependencies. The separate simulation worker uses a local JSON pipe. The battle process alone handles the actual match. Turn limit 300, game limit 60 s, cell limit 600 s, 24 games per cell.

Historical job arguments, **consumed**. Each line below starts after `.\.venv\Scripts\python.exe -B`. The two [supervisors](../diagnostics/phase6_budget.py) [enforce one allocation](../diagnostics/phase6_balance.py). Do not repeat these commands.

~~~text
-m diagnostics.phase6_budget init
-m diagnostics.phase6_budget development collect 1500
-m diagnostics.phase6_budget learn train 2400
-m diagnostics.phase6_budget checks qualification 900
-m diagnostics.phase6_budget final collect 13800
-m diagnostics.phase6_balance final
-m diagnostics.phase6_balance checks
~~~

The final collection stopped in an offline report after five cells. Read the [repair record](PHASE-6-REPORT-REPAIR.md). The stopped directory preserves 120 requested games, with four original cell reports. The fifth report failed on a missing field. The subsequent worker replayed those five cells offline and requested only the other 139 cells. It required exact equality of the first four decoded JSON reports. The final budget includes both jobs. The change to `decision_audit.py` verifies the compact tactical rankings. No gameplay rule changed. The fifth cell, the first four and every later game enter the final result once each. Supervision time excludes engineering, authoring, offline tests and browser checks.

The following environment was set for the Python workers and offline tests.

~~~powershell
. .\scripts\env.ps1
$env:PYTHONPATH=".local/event-deps;.local/value-api;.local/value-deps"
$env:PYTHONUTF8='1'
$env:OMP_NUM_THREADS='1'
$env:OPENBLAS_NUM_THREADS='1'
.\.venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider -m "not integration" --tb=short -rs
~~~

For the recorded UI verification, the [browser script](../diagnostics/phase6_viewer.cjs) used Playwright with installed Edge 159.0.4402.72. The local launch windows were 180 and 100 seconds. The second check after mobile layout adjustments is in `runs/phase6-playback-2/browser.json` and `turn-7-{1440,1024,390}.png`. It covered all 37 requests, navigation, multiple decisions per turn, the switch forecast and score explanation, plus desktop, tablet and phone widths. No outside requests, script errors or game launches. The viewer uses its own loopback port 8766.

## Cost and verification

| Job | Phase allowance, seconds | Elapsed, seconds | New games |
|---|---:|---:|---:|
| Development | 1,500 | 192.47 | 288 |
| Supervised learning | 2,400 | 107.81 | 0 |
| Qualification and reporting | 3,900 | 47.95 + 257.87 | 0 |
| Final including interruption | 13,800 | 116.13 + 3,648.41 | 120 + 3,336 |
| Total | 21,600 | **4,370.64** | **3,744** |

No phase or job exceeded its ceiling. Collection jobs included 30 s shutdown and 90 s report margins. The second worker's maximum was 13,600 s of the 13,683.87 final seconds left. Supervised jobs sampled 4,111.69 CPU seconds, 1.65 GiB peak summed working set and 7.69 GiB campaign storage at closure. Half-second process samples can miss short-lived processes and summed working sets can include shared pages. The 686,128-byte JSON response checkpoint includes both controls and recurrent parameters. The score tables measure time inside the policy call. They are not HTTP or end-to-end throughput measurements.

The [independent audit](../diagnostics/phase6_review.py) confirmed assignments for both actual roles and both team directions, no overlap with the indexed 6,384 previous campaign games or between development and final, and no evaluation updates. The postreport check reconciled both ledgers, job log digests, 246 report input hashes, the entire report inventory and cleanup. The [one-game projection](../diagnostics/phase6_spotlight.py) recreated the same bytes as the browser recording. Active Showdown and viewer listeners on ports 8000 and 8766 were absent at close.

- 29 Phase 6 tests passed in 5.30 s. The [learning](../tests/test_phase6_learning.py), [planning](../tests/test_phase6_search.py), [viewer](../tests/test_phase6_display.py), [report fix](../tests/test_phase6_audit.py) and [aggregate](../tests/test_phase6_results.py) tests cover partitions, cold start, hidden information, forced and engine requests, uncertainty, numerical checks, scoring and recorded evidence.
- The non-integration suite passed 788 tests in 74.30 s. One original 4B pre-dispatch test skipped because it requires that stopped, unconsumed historical context. 14 integrations were deselected. Starlette's test client emitted one AnyIO deprecation warning. No historical training, live test games or extra demonstrations ran.
- A temporary checkout with just the two CSVs, the phase config, six Python files and NumPy reproduced the comparison and byte-identical SVG without PyTorch, FastAPI, poke-env, models or local game data. An Edge rendering check found no overlapping chart labels. `python -B -m battlemind bundle-verify --bundle runs/v7-release-bundle` still verified the previous 157-file bundle, seven recordings and 98 retained observer decisions.
- The original final source inventory also included the existing workspace's `configs/eligibility-preparation-inputs.json`. It was unrelated to this experiment and was left in place. The portable score comparison does not require this local file.

## What is frozen

Paths below are relative to `runs/uncertainty-6-1/`. SHA-256 covers raw bytes. Each collection freezes sources, models, teams, schedules, runtime and individual run hashes. The [prior manifest](../configs/phase6.json) pins the previous campaign. See [Phase 5 provenance](PHASE-5-REPRODUCIBILITY.md) for the earlier actors, V4/V5 and public move counts. [Qualification](../diagnostics/phase6_verify.py) independently rebuilds the supervised partition and runs detached engine checks. Development, learning and final sources differ because the new player and display were built in stages. The original final source list contains 217 inputs. The [offline review](../diagnostics/phase6_review.py) accepts only the documented single-file change for the last 139 cells. Digest equality relies on the original bytes, including newline conventions. Hashes alone cannot recover absent files.

| Evidence | SHA-256 |
|---|---|
| `phase6.json` | `810ad488d9d2de89c6e8fc8d87bfabc9e7f35d9a450ff8ad76b1b581dc72724b` |
| `PHASE-6-PLAN.md` | `b0a384d8ed83c02b87cf6d331732bc86af3047c62fcc20da7eda370a1490c588` |
| `development/hashes.json` | `42a97c135e4f8550a9f87ee2c68002e32973848ef9456db224e3057c50bc649b` |
| `learn/partitions.json` | `d80721e9f67917e14369d4b26f9b0890e54024d242f34b14ffcc6292cf0c18bd` |
| `learn/hashes.json` | `4d531b6fc251a04b159cb1e67fe9b621e1fee02c7c1c3d42a43216e3a4c690f8` |
| `learn/responses.json` | `3506c1f23de4885b1df1757bd779b732c6c9cb8cd4f74523cc5997684ddb8f54` |
| `checks/qualified.json` | `b93948e6bd559e2b65573bc04abd4adbb60c33c42e7c89c7023de13844ad0fd7` |
| `ledger.json` (stopped) | `907b6679bd8fc79ba44e4e7fe73b1d7805b1ea2a96b955dbd19ef7c57e57124e` |
| `final/hashes.json` | `a5ff16ad9153ca1d2a6c9fda0adc980667fe2acd52269e3112646f59c6b2c8fb` |
| `balance/untouched/freeze.json` | `bd433833d304dc9e412af5d4249b9553ee1ad9cb6390bc368a5e85a460be2ed4` |
| `balance/untouched/hashes.json` | `2386b810ee1c20f08edaf3e6a83342c44b14300b87ef0fd616159926aa91d7ba` |
| `balance/ledger.json` (cumulative) | `7de8c122fd1fc8284c0c7c4a3ea6d65a6b0b5dbe5f67862f8280c4909799c7f3` |
| `balance/report/hashes.json` | `06ca16b567fd12e4ae552d594a537fa4c331fe6e45cc076c01c2bde155c655ed` |
| `balance/report/audit.json` | `f7b550f9f6a84bb66e8f20ca96fa21f11212a1e5480fa739a48bfbcee4e94ab0` |
| `balance/report/blocks.csv` | `96142bc63a722111e25968cfee2e1ab103d597b217da3042411c60539c35f719` |
| `balance/report/forecasts.csv` | `467d04e8745acc1210d89ae2c4ee000cdcc6116b37891cd1b663465b4c10c6f6` |
| `balance/report/spotlight.json` | `6de77334cafe77c1b3b843a59e7dccc8bd6c85c29d5a828be8037d60ababc9be` |

The full local review traces the original request identities and labels, verifies command resolution, identities and frozen rosters, reconstructs score arithmetic and checks the stored root distributions against new batched predictions. It compares both portable exports to local metrics before closing. The original one-directory `phase6_data.dataset(final=True)` deliberately fails on the stopped final job. [The reporting worker](../diagnostics/phase6_report.py) uses the verified split inventory. Full audits require the local archives and the exact source manifests that ran.

The search proposal still uses [4C fit aggregates](COMPETITIVE-4C-PLAN.md) from Jake Grigsby et al., [Metamon parsed replays](https://huggingface.co/datasets/jakegrigsby/metamon-parsed-replays/tree/7d82b873647dee35a62e7b63cd253e5d273cbe87), [paper](https://arxiv.org/abs/2504.04395), [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/). Noncommercial local research. No new human replay downloads or redistribution of their data. These local games use BattleMind's own opponent references. The [renderer and art](ARTIFACTS.md) retain their existing attribution and local-use restrictions.
