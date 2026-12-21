# Phase 8A/B | The learned policy won two more games than tactical play

[Frozen design](PHASE-8AB-PLAN.md) · [How the adapter works and verification commands](PHASE-8AB-METHOD.md) · [Schedule](phase8/schedule.json) · [Summary](phase8/summary.json)

**Live integration passed. The playing advantage remains uncertain.** The learned 7D correction influenced decisions in 54 of its 96 games. Both 7D score comparisons span zero. Keep the faster tactical policy as default.

![Live comparison and uncertainty](phase8/scores.svg)

## ML · 60%

Each policy played 48 games against Tempo and 48 against Pivot. These are results against common opponents, not head-to-head games between the candidates. All games scored. A win counts one point and a draw half. Win rate counts outright wins divided by completed games.

| Player | W/L/D | Win rate | Score | Tempo score | Pivot score | Mean turns | p50 / p95 / p99 decision ms |
|---|---:|---:|---:|---:|---:|---:|---:|
| Tactical | 53/42/1 | 55.21% | 55.73% | 47.92% | 63.54% | 33.91 | 1.75 / 2.47 / 2.94 |
| Half search | 47/49/0 | 48.96% | 48.96% | 47.92% | 50.00% | 35.04 | 2.27 / 17.90 / 30.10 |
| 7D search | 55/40/1 | 57.29% | 57.81% | 60.42% | 55.21% | 33.24 | 2.23 / 19.46 / 30.11 |

| Contrast | Score difference in percentage points | Paired 95% interval |
|---|---:|---:|
| 7D minus half (primary) | +8.85 | −2.60 to +20.83 |
| 7D minus tactical | +2.08 | −10.43 to +14.58 |
| Half minus tactical | −6.77 | −18.23 to +4.17 |

7D led half on both opponents. Against tactical it gained 12.50 points on Tempo but lost 8.33 on Pivot. It trailed tactical on dev1 by 5.21 points and led on dev2 by 9.38. This variation matters more than the overall ordering. The tactical comparison also missed the five-point minimum gain. The 7D p95 met the 25 ms target but cost about 7.9 times tactical.

The [portable report](../diagnostics/live_results.py) resamples six team pairs per pack, keeping all four assignments, both opponents and every arm together. The 10,000 paired draws use seed 8101. Engine randomness differs. Twelve clusters share eight familiar teams. This exploratory development study cannot establish generalization or support promotion.

### How much did learning change?

7D took 3,583 decisions. Of these, 2,090 followed direct handling and 151 used deep search. The network ran on 1,342 one-turn decisions. It changed **82** choices versus half on these same inputs (6.11% of eligible, 2.29% overall). Across those changes 68 were between moves, ten replaced a switch with a move and four replaced a move with a switch. Full 7D search differed from the tactical choice 221 times. Half search differed from tactical on 144 of its own 3,769 decisions. Both had the same transition limits. Actual paths used 9,053 and 9,542 transitions respectively.

**Post-hoc clue.** 42 of the 82 changed choices selected Thunder Wave. Of those, 38 had public move announcements, three had no announcement and one was recorded as prevented or waiting. The [read-only audit](../diagnostics/review_live.py) reproduces these counts. An announcement cannot establish successful paralysis. The comparison cannot identify wins caused by this preference.

One example comes from `0-dev1-pivot-search-7d`, game index 0, request `m0:a:r14`. On turn five Slowbro faced Zapdos. Tactical scored Surf .702 and Thunder Wave .548. Half search still preferred Surf. The network valued Thunder Wave .473 against .382 for Surf. Twice that difference added .183, lifting Thunder Wave to .730. The engine committed the action. The public record has no verified announcement for this request.

### What would another test cost?

The observed standard deviations of eight-slot pair differences within packs, pooled across the two packs, were .227 against half and .244 against tactical. As a planning approximation, (2.8 × SD / .05)² gives roughly 162–187 independent pairs for 80% power at a two-sided 5% level and a five-point effect. At eight games per arm per pair that is roughly 3,900–4,500 total games for three arms, or about 65–76 minutes at the measured post-parity pace. This is a rough scale estimate, not an allocation. Twelve shared-team clusters poorly estimate independent variation. Repeating them cannot create new team diversity. Review status decisions using retained evidence before considering a large generalization test.

## Systems · 40%

- Exact parity on 4,606 decisions covering 1,406 one-turn, 830 direct and 67 deep requests per variant. Frozen models, one CPU thread, pinned official local Showdown, concurrency one, 12 cells with 24 slots each. No separate smoke games or training. No changes to historical code or policy defaults.
- `runs/live-8ab-1` failed before collection because Windows inserted an intermediate Python launcher. Zero requested games. Preserved its ledger and log. Tested the parent check with an actual virtual environment subprocess. The new supervisor required the exact failed ledger, reduced the available time by three seconds and kept the same 288 unused slots. No battle was repeated.
- `runs/live-8ab-2/panel` used all 288 slots exactly once. All terminals verified, including two draws. 144 games on each side. Checked fresh identities against 10,488 previous competition games and earlier archive indexes. 22,092 decisions including 11,093 opponent choices. All commitments verified. Zero unknown labels, invalid actions, warnings, quarantines, caps, missing games, timeouts, cancellations, crashes or cleanup failures. No remaining worker or port 8000 listener.
- Supervisors took 2.55 s and 347.57 s, about 350.12 s combined against 1,500 s. The second duration includes 48.25 s parity and 174.81 s inside live run timers. Sampled process-tree CPU 342.70 s, peak combined sampled RSS 1.29 GiB, about 489 MiB of private evidence. Separately, development parity took 48.98 s. Offline tests and post-study analyses are outside collection.
- 868 offline tests passed in 79.18 s. One original-source 4B check skipped, 14 integrations excluded. One existing Starlette/AnyIO deprecation warning. [Live regression tests](../tests/test_live_search.py) and [release checks](../tests/test_transfer_release.py) cover both scoring methods, protected routes, accounting, registry restoration, bootstrap and reproducibility.
- The [public summary](phase8/summary.json) contains the ledger, code hashes, parity and aggregate audit. Local ledger SHA-256 `71154d1653df211cdda23eb90563f7a2d06feb52c22cba452e05ba12f3a44263`. Local panel inventory SHA-256 `a869cdf9b722ac09a636328fafc91dcc4a868c0e8089d91597e8654d7d1a7b3c`. Raw journals and model files remain private and ignored.
