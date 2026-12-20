# 3C.2 | Learning public events from 7,760 replays

[Plan written before extraction](HUMAN-SCALE-PLAN.md) · [Pilot and data terms](HUMAN-PILOT.md) · [Archive](../src/battlemind/event_archive.py) · [Network](../src/battlemind/event_net.py) · [Experiment](../src/battlemind/event_scale.py)

Both offline gates passed. The history model ranked public events better than the frequency and matchup controls. Its vocabulary covered every ordinary local validation menu. **No win-rate test was performed.**

## Data and scope

Credit Jake Grigsby et al., [Metamon](https://arxiv.org/abs/2504.04395), [v6 parsed dataset](https://huggingface.co/datasets/jakegrigsby/metamon-parsed-replays/tree/7d82b873647dee35a62e7b63cd253e5d273cbe87), [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/). Local noncommercial research only. Ignored local inputs and weights. Changes include grouping, filtering, species-only projection, chronological history and neural fitting.

Only bytes 0–201326591 of gen1ou.tar.gz were downloaded. The pinned partial tar is streamed in memory without extracting paths. The prefix hash protects exactly that slice. Pair numeric IDs within the two supported filename families and discard filenames. 10,572 other file entries skipped, 814 IDs unpaired or conflicting, 592 games quarantined by date and one duplicate or pilot fingerprint excluded. Keep the two views together, hash mirrored trajectories in canonical order, and check the prior 384 fingerprints. Zero overlap detected. This cannot catch edited copies or repeated players. No verification of player identity or skill. The slice contains 2017, 2021 and 2023 records with gaps, including tournament records. Dates come from filenames.

| Split | Games | Corroborated events |
|---|---:|---:|
| Fit through July 2023 | 5,973 | 565,743 |
| August–September 2023 validation | 701 | 80,816 |
| December 2023 check | 1,086 | 79,764 |

Kept 536,774 moves and 189,549 switches. October–November 2023 excluded because of the pilot. As in 3C, the two reconstructed views support a public transition proxy. Omitted 140,323 missing, 57,542 replacement, 41,838 uncorroborated, 28,927 actor changed or absent option, 15,520 terminal, 6,134 uncertain switch and 271 unsupported rows. KOs, failed actions and locks can bias the retained events. Never treat these as verified private choices.

## ML walkthrough

At each ordinary step embed the two active species in 16 dimensions each. For the history model also embed the preceding pair and append the step index capped at 60 and divided by 60. Advance even when the previous action was missing. Reset per perspective. Opposing-view evidence for labeling, future reveals, results, reconstructed menus and identities never enter this vector. Only fit data defines 134 species and 248 event tokens plus an unknown event.

A 64-unit ReLU layer learns corrections to the log of smoothed acting-species frequencies. Softmax turns corrected scores into probabilities. Optimize mean per-battle negative log probability of the observed event. The stronger count baseline combines matchup counts with 20 pseudo-observations distributed like the actor frequency. Ten AdamW epochs per seed. Validation picked epochs 3/5/6 for current and 7/8/10 for history. Average the three probability vectors. Each history network has 22,585 trainable parameters versus 20,473 for current.

| December check | Game-mean loss ↓ | Event top-1 | Switch loss ↓ |
|---|---:|---:|---:|
| Actor frequency | 2.5276 | 30.02% | 3.8457 |
| Smoothed matchup | 2.4718 | 33.03% | 3.7851 |
| Current pair neural | 2.3874 | 33.46% | 3.6867 |
| History neural | **2.2910** | **36.90%** | **3.5284** |

History minus matchup −0.1808 nats (paired 95% whole-game bootstrap −0.1932 to −0.1667). History minus current −0.0964 (−0.1026 to −0.0893). History includes progress and extra capacity, so this comparison cannot isolate the previous pair alone. 18,009 switch events and 85 unknown targets. Test loss exceeded validation loss 1.9849. Dates, populations and vocabularies differ from the pilot. No direct before/after strength claim.

## Systems and transfer

For each of the same 1,966 ordinary local menus from 36 development games, take the frozen 3B distribution, multiply by the fourth root of the predicted public event probability (floor .0001), and renormalize over legal options. Use only that side's current and immediately preceding move-request snapshots. Unsupported menus abstain. 100% applied, up from 73.4% vocabulary support in the pilot. All menu tokens and both current species also cleared ten global observations. Training now includes 314 Dragonite switches, 1,130 Golem switches, 403 Swords Dance events.

[Post-fit support diagnostic](../diagnostics/event_support.py) asks a harder question. For every option, did that actor use it? 1,966 menus qualify at one observation, 1,823 at ten. Against the exact defender, only 1,554 (79.0%) qualify at one and 920 (46.8%) at ten. The model extrapolates. Frequency, smoothed matchup and history changed 33, 31 and 34 top choices respectively. History produced six fewer switches net. A legal ranking change says nothing about the winner.

Extraction 45.59 s excluding download. Two-thread CPU Torch 2.10.0 experiment 131.08 s including local evaluation before report writing. History ensemble adjustment p95 0.563 ms excluding snapshot retrieval, 3B, transport and simulator. Six JSON reloads reproduced validation predictions exactly. Verified all 14 manifest entries and 58 focused tests. Generated dataset SHA-256 20e0e561eff2a32c2d64cfccc46d5714068f00b4654c3650e762d54bef4ce08c. [Report](../runs/action-phase3c2-1/report.json) SHA-256 5a0c62b8254f1702f6d2acf67c5c33884e8722095fd560da25aee1d149a69ecc.

## Local commands

Requires the original local pilot, 3A/3B and V4 development artifacts, existing optional Torch and LZ4 environments. Commands below used the already downloaded slice. For reproduction use fresh output names and optionally --fetch on a fresh prefix path. Only the pinned data is supported. The support diagnostic reads the retained dataset by its original path.

~~~powershell
$env:PYTHONPATH=".local/event-deps;.local/value-api;.local/value-deps"
.\.venv\Scripts\python.exe -B -m battlemind.event_archive --prefix .local/gen1ou-v6-192m.part --output datasets/events-3c2-1
.\.venv\Scripts\python.exe -B -m battlemind.event_scale --dataset datasets/events-3c2-1 --output runs/action-phase3c2-1
.\.venv\Scripts\python.exe -B diagnostics/event_support.py
.\.venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider tests/test_event_scale.py tests/test_public_events.py tests/test_action_policy.py tests/test_action_data.py tests/test_adapter.py tests/test_labels.py tests/test_player_boundary.py
~~~

Next, qualify a local frozen comparison with identical teams, opponents and budgets. Keep no-prior and smoothed-count arms. No live integration was added here.
