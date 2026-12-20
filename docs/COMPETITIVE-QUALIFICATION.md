# Phase 3D | Competitive evaluation qualification

**Ready for a bounded transport check.** Only the server handshake used live networking. No games, policy updates or competitive results. V6 and terminal-v2 acceptance remain incomplete.

## ML | three frozen arms

[Agent and audit](../src/battlemind/competitive.py) · [Runner](../src/battlemind/runner.py) · [Recorded comparison](HUMAN-SCALE.md)

The existing battle CLI accepts the following agent names on either side. Each player gets fresh per-battle context. The only decision input is a frozen observer snapshot. No filenames, opponent identity, outcomes or replay rows enter the policy. JSON weights require the original pinned manifests and compatible source. The count control reconstructs its aggregate table once per run from only the hash-checked fit partition. No fitting on evaluation games.

| Agent | How it ranks ordinary legal options | Changed vs base | Replay p95 |
|---|---|---:|---:|
| neural-3b | Mean probabilities of three Phase 3B networks | 0 | 1.58 ms |
| neural-count | Same base plus smoothed actor/defender event counts | 31 | 1.80 ms |
| neural-history | Same base plus three 3C.2 history networks | 34 | 2.07 ms |

Changes use 1,966 ordinary menus. Timings include all 2,416 decisions per arm, one CPU thread, excluding simulator and transport. The first run checked all 7,248 choices against original request mappings on the 36 development-check games. No claims about what would have happened after choosing differently. A second offline replay reproduced the counts with p95 of 2.30/2.33/2.74 ms under different machine load.

For example, an event four times as likely gets a multiplier of about 1.414 relative to the alternative, since both adjustments use the fourth root, floor 0.0001, followed by normalization over legal options. Highest probability wins, ties use request order. These are ranking scores, not calibrated win odds. Both priors abstain for unsupported menus or gaps. Only the previous ordinary-turn matchup is retained, including move requests with one option. Forced replacements do not advance history. All arms used the same V2 fallback for 321 multi-option forced/engine menus and deterministic handling for 129 singletons. Disagreement with the count control can reflect model capacity and history together.

## Systems | reproducible comparisons

[Qualification command](../src/battlemind/qualify.py) · [Config](../configs/competitive.json) · [Tests](../tests/test_competitive.py)

Three arms × two familiar references (frozen Gen1Heuristic and selected V5 c1) × two packs produce 12 candidate configs. Each plan has the same seed, 24 slots, six unordered pairs with both assignments and both challenger sides. Concurrency one, 300 turns, 60 seconds per battle, 600 seconds per cell. **These are candidate schedules only.** A full benchmark needs a separate total allocation, outcome and stop rules, and a frozen primary comparison. Policy seeds never match simulator randomness.

The official pinned validator and wrapper checks passed all eight Gen 1 OU teams. Four newly authored qual-v1 teams exercise sleep, trapping, setup, special offense and recovery. Normalized rosters are all distinct. No new team shares more than three exact sets with an original. The prior vocabulary covers every listed move and switch species. The frozen actor lacks explicit identity indicators for Lapras, Reflect, Sing, Double-Edge, Fire Blast and Pin Missile. Other descriptors still apply. New teams challenge local transfer, with unknown overlap in external demonstrations. No unseen-player or human-level claim.

The runner retains route, base and adjusted probabilities, chosen ID, request mapping and separate per-side attempts. The existing report --audit path rebuilds labels, replays neural decisions and checks assignments, observed roles, terminal IDs and legacy-terminal-v1 evidence. Unsupported terminal evidence fails audit. Never count an unaudited summary as a benchmark. Exact attempts still differ from commitments and execution. Mismatch suffixes stay unknown. Side counts are descriptive, so inspect observed balance before comparing. A historical 24-game V4 cell (v2-vs-gen1-heuristic) passed terminal checks with 12/12 roles and 1,604 labels. This used historical evidence only.

## Metamon disposition

Reviewed [upstream dependencies](https://github.com/UT-Austin-RPL/metamon/blob/0a00a759c9a4382a2877088d828302ec294a05a5/pyproject.toml), [base](https://github.com/UT-Austin-RPL/metamon/blob/0a00a759c9a4382a2877088d828302ec294a05a5/metamon/baselines/base.py), [GymLeader](https://github.com/UT-Austin-RPL/metamon/blob/0a00a759c9a4382a2877088d828302ec294a05a5/metamon/baselines/heuristic/basic.py) and [EmeraldKaizo](https://github.com/UT-Austin-RPL/metamon/blob/0a00a759c9a4382a2877088d828302ec294a05a5/metamon/baselines/heuristic/kaizo.py). Both native clients require older Battle imports that failed in our installed environment. Gymnasium 1.3.0 exceeds their 0.29.1 ceiling. Their [fork](https://github.com/UT-Austin-RPL/poke-env/blob/e1268d270c3f2bd32c7ff5713e01062302020579/requirements.txt) uses websockets 12.0. Native clients take Battle objects, outside our policy contract. Gen 1 format overlap does not solve these API differences.

Exclude both from results. No dependency downgrade, substituted opponent, native client launch or model download. Future admission requires isolated dependencies, local-only native opponent process, its own legitimate observations, verified submitted orders, deterministic reset policy and cleanup. [Earlier audit](METAMON_RESEARCH_AUDIT.md) covers simulator revision differences. The offline Metamon-derived prior stays local under the [data restrictions](HUMAN-PILOT.md).

## Checks and artifacts

Node drifted to 24.22.1. The optional [installer](../scripts/setup-eval-node.ps1) verifies the [official Windows x64 digest](https://nodejs.org/dist/v24.19.0/SHASUMS256.txt) before env.ps1 gives that ignored binary precedence. No system installation changed. The existing Showdown build passed the pinned runtime/config checks. No rebuild or pnpm upgrade was performed. The available pnpm 11.25.0 differs from the project build pin 11.19.0. Restore that pin before rebuilding.

~~~powershell
. .\scripts\env.ps1
.\scripts\setup-eval-node.ps1
. .\scripts\env.ps1
$env:PYTHONPATH=".local/event-deps;.local/value-api;.local/value-deps"
.\.venv\Scripts\python.exe -B -m battlemind.qualify --output runs/qualification-3d-1 --handshake
.\.venv\Scripts\python.exe -B -m battlemind.qualify --output runs/qualification-3d-2
.\.venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider -m "not integration" --tb=short
~~~

Use fresh outputs. Requires retained 3B/3C.2 models, 3C.2 dataset, V4 development records, V4 predictor and V5 selected checkpoint. No source-only regeneration. [Handshake report](../runs/qualification-3d-1/qualification.json) took 43.07 s including offline work, received challstr on 127.0.0.1:8000 and verified shutdown. [Final offline report](../runs/qualification-3d-2/qualification.json) took 34.21 s after adding normalized team fingerprints and parity assertions. Verified both hash inventories (14 and 13 entries). 645 tests passed, 14 integrations deselected, one existing Starlette/AnyIO warning. Initial dispatch fixtures had inconsistent battle and tracker turns. Aligning them fixed three tests while preserving the future-event check.

The actual client handler was exercised with captured sends, including duplicate request suppression, deliberate rejection and replay tampering. Those checks cannot establish live server acceptance, normal completion, or observed seat balance for the neural agents. Next qualify all three through a separately budgeted small live smoke before measuring strength.
