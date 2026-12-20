# Phase 3C | Can replay behavior inform a local policy?

[Before fitting](HUMAN-PILOT-PLAN.md) · [Phase 3B](ACTION-NEURAL.md) · [Import](../src/battlemind/public_events.py) · [Model and offline comparison](../src/battlemind/event_pilot.py)

**Decision — keep the model offline.** Matchup information helped predict visible events, but only 73.40% of ordinary local menus were fully supported. The 80% transfer threshold failed. There were no live games or updates to Phase 3B.

## Data card and compatibility

Credit Jake Grigsby et al., [Metamon paper](https://arxiv.org/abs/2504.04395), [parsed replays](https://huggingface.co/datasets/jakegrigsby/metamon-parsed-replays/tree/7d82b873647dee35a62e7b63cd253e5d273cbe87), [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/). Local noncommercial research only. Changes include pairing, filtering, public species projection and aggregated event modeling. Keep source records and derived weights private. Review any further use separately.

Used HTTP range 0–8388607 of gen1ou.tar.gz, 1,259,848,040 bytes total. SHA-256 of those 8 MiB is d4e539e1dfc9d1a2f6130bbee95e2beca0e8b28f729efff6cefceea929be9c2e. A separate 1 MiB schema probe overlapped the sample. Only the prefix is verified. No full archive, raw replays or Metamon runtime required. This parser intentionally accepts just this prefix and the observed 906 whole LZ4 members before the partial tar boundary. It never extracts paths. Filenames contain identifiers and results. Only game grouping and dates are used offline.

Both sources represent Gen 1 OU singles. Metamon's [backward pass](https://github.com/UT-Austin-RPL/metamon/blob/0a00a759c9a4382a2877088d828302ec294a05a5/metamon/backend/replay_parser/backward.py#L247-L335) fills teams and inserts per-side replacement subturns. Its [export](https://github.com/UT-Austin-RPL/metamon/blob/0a00a759c9a4382a2877088d828302ec294a05a5/metamon/backend/replay_parser/parse_replays.py#L60-L143) includes terminal flags. The [action interface](https://github.com/UT-Austin-RPL/metamon/blob/0a00a759c9a4382a2877088d828302ec294a05a5/metamon/interface.py) sorts normalized names, unlike stored array order. A naive array decoder corroborated only 14,063 events. Sorting corrected this before fitting. Index zero also covers engine actions. This source explains the observed encoding but the precise exporter build for each replay is unknown.

- Across 522 game IDs, 138 lacked paired views. All 384 pairs aligned after dropping 2,950 replacement rows. Remove both terminal rows per pair. Mirror-check active species at every aligned step. Skip whole games on disagreement. Identical paired context/event sequences even with reversed views share one digest. No such duplicates found. Different edits or near-duplicates can evade this check.
- The only inputs are the two active species at that step. No player, rating, date, team, hidden moves, HP estimate, future event, action, or outcome enters features. This is deliberately smaller than the full BattleMind snapshot. Reconstructed arrays are used only to decode targets. Match a switch to the changed opposing view, or a move to a new reveal or one-PP decrement plus last move in the next opposing view. Never search ahead.
- 32,462 moves and 12,385 switches survived. Excluded 11,290 missing actions, 864 changed active or missing option, 411 uncorroborated moves and 372 uncertain switches. These are selected public transition proxies. Unannounced moves, KOs, locks and sparse teams bias the sample. Both views derive from the same parser. Agreement cannot certify private intent, action freedom, raw chronology or that every participant is human. No original request or complete menu is reconstructed.
- [Tests](../tests/test_public_events.py) change hidden fields, future state and targets, check sorted indices, missing evidence, forced rows, mirrored duplicates, cutoffs, corrupt input, train-only vocabulary, abstention and permutation. The unknown sentinel initially counted as supported. Fixed before fitting. Synthetic invariance tests protect our projection, not upstream processing. Exact user overlap across time is unknown.

## ML results

The baseline counts each event for the acting species with additive smoothing. A small multinomial logistic model learns two adjustments to these log counts, one per defender and one per species pair. Adam minimizes per-game mean cross entropy plus L2. Only training games define the 68 output classes including unknown. Example from the fitted distribution: Alakazam's most common event overall was Psychic (32.4%). Against Starmie the model instead favored Seismic Toss (31.1%). It has no knowledge of whether that move is actually available.

| Filename dates in 2023 | Games | Events | Frequency loss | Learned loss |
|---|---:|---:|---:|---:|
| Oct through Nov 10 | 175 | 22,213 | fit | fit |
| Nov 11–20 | 138 | 14,994 | 2.1902 | 2.0568 |
| Nov 21 onward | 71 | 7,640 | 2.1557 | 1.9972 |

Validation selected step 20 of 20. On the last window, paired whole-game bootstrap 95% interval for mean loss difference was −0.1753 to −0.1396 nats. Event-weighted top choice rose from 33.12% to 37.68%. For 2,054 switch events mean loss fell from 3.219 to 3.002. 29 check events used the unknown bucket. This is an exploratory tournament-heavy convenience sample. Shared players and tournament conditions may narrow the interval. Phase 3B accuracy uses a different target with known menus and cannot be compared directly.

## Systems results

Verified frozen 3B source and three full checkpoints using the original manifest. For each ordinary local validation menu multiply the frozen action probabilities by the fourth root of corresponding event probabilities (floor 0.0001), then renormalize. No prior if either species or any token is unsupported. Support means present in the training vocabulary, not necessarily frequent for this matchup.

| Local development check | Changed top choices vs 3B | Net switch change |
|---|---:|---:|
| Frozen 3B alone | 0 | 0 |
| Frequency adjustment | 28 | −7 |
| Learned adjustment | 22 | −5 |

1,443/1,966 complete menus. 7,806/7,841 move options and 5,673/6,078 switches mapped. A post-run join of Phase 3A menus and targets by battle and decision found 252 Dragonite and 153 Golem switch options plus 35 Swords Dance options missing. Some active species are also unsupported. Per-option coverage hides these whole-menu abstentions. CPU run 26.12 s before report writing. Learned adjustment p95 0.0544 ms including abstentions, excluding 3B inference and transport. No selection on these changes. A changed decision has no measured win value.

## Reproduce locally

[Report and split digests](../runs/action-phase3c-1/report.json) · [Hashes](../runs/action-phase3c-1/hashes.json) · ignored prior.json beside them. Requires the retained 3B and V4 development inputs and existing CPU Torch setup. The original run used the already sampled prefix. Add --fetch with a fresh prefix path to request only the pinned range. Always use fresh output.

~~~powershell
.\.venv\Scripts\python.exe -m pip install --target .local/event-deps --only-binary=:all: --no-deps -r requirements-events.lock
$env:PYTHONPATH=".local/event-deps;.local/value-api;.local/value-deps"
.\.venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider tests/test_public_events.py tests/test_action_policy.py tests/test_action_data.py tests/test_adapter.py tests/test_labels.py tests/test_player_boundary.py
.\.venv\Scripts\python.exe -B -m battlemind.event_pilot --prefix .local/gen1ou-v6-8m.part --output runs/action-phase3c-1
~~~

53 tests passed. Verified all six hashes and ignored outputs. Next decision: qualify a separately bounded, more diverse sample with new date windows and the same coverage rule before any live comparison.
