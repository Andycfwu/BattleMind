# Phase 7E | Learning to rank legal actions

[Frozen plan](PHASE-7E-PLAN.md) · [Training curve](phase7e/training.json) · [All results](phase7e/summary.json) · [Roadmap](ML-SYSTEMS-ROADMAP.md)

**The ranker improved offline choices versus the original sampler. Its advantage over the two stronger controls remains uncertain.** Keep the live tactical default. The reference measures agreement with our own larger one-turn search, so this study cannot establish battle strength.

## ML · 60%

The [Phase 7D model](PHASE-7D-STATUS.md) learned numerical action values. The [ranker](../diagnostics/ranking_model.py) learns a preference for each pair of shortlisted actions, including the tactical starting scores. Both use the same observer-only features, 10,753 parameters, initial seed, training rows, optimizer, batch size and decision rule. We changed the loss and the corresponding validation criterion.

For example, a teacher score gap of 0.10 yields a soft training target of about 73% for the higher action. A tie yields 50%. The network receives a stronger correction when it confidently reverses a clear preference. Those percentages represent synthetic preferences. They have no win-rate interpretation.

- **Data.** Verified the [same 7D examples](../diagnostics/ranking_data.py) and reconstructed tactical scores from the archived observations. Each candidate already had a teacher target averaged over 12 hypothetical replies, with a downside penalty. No new training simulations. The original opposing menu, submitted action and winner are absent from the model.
- **Fit.** 2,068 training pairs from 1,722 positions in 863 games. Each three-action position makes three comparisons, each two-action position one. Padding contributes zero. Average loss per position and give each game equal total weight. Validation used 390 pairs from 334 positions in 168 separate games.
- **Selection.** 648 AdamW steps in 24 epochs. Pairwise validation loss fell from .35804 at epoch 1 to .30892 at epoch 21, then finished at .31864. The earliest minimum selected epoch 21. The L2 change from initialization was 8.29. A strict reload reproduced validation loss. The 7D regression loss uses a different scale.
- **Choice.** Subtract the tactical leader's network output from each alternative's output. Average that difference with the original sampled utility. Multiply by four, clip to ±.60, add the tactical score and take the first legal maximum. This preserves the 7D rule. Only two or three shortlisted actions get adjustments. Protected direct and deep decisions stay fixed.

### What changed at equal cost?

All methods ran on the same 1,381 observer requests from 355 of the 360 development games. The comparison covers the 484 one-turn requests where ranking can intervene, drawn from 282 games and 89 four-game blocks. Regret is the difference between the best reference score and the reference score of the selected action. Smaller means a less costly mistake. Pair accuracy gives half credit for ties. Percentages and regret average within games first. Raw matches count each decision once.

| Method | Raw matches | Top agreement | Pair accuracy | Regret ↓ | One-turn p95 |
|---|---:|---:|---:|---:|---:|
| Original sampled search | 446/484 | 92.08% | 92.79% | .010594 | 14.38 ms |
| Half search adjustment | 448/484 | 92.91% | 92.84% | .007671 | 14.27 ms |
| Frozen 7D blend | 455/484 | 92.97% | 93.64% | **.005748** | 15.15 ms |
| 7E ranking blend | **456/484** | **93.94%** | **94.34%** | .005880 | 15.16 ms |

| Ranking minus control | Changed | Reference favors ranker / control | Regret difference, paired 95% interval |
|---|---:|---:|---:|
| Original | 16 | 13 / 3 | −.004714 [−.009495, −.000542] |
| Half | 24 | 16 / 8 | −.001791 [−.004112, +.000760] |
| 7D | 13 | 7 / 6 | +.000132 [−.001429, +.002127] |

The ranker reduced regret **44.5% versus original search**. Against 7D it matched the reference one extra time overall, but its mistakes cost slightly more on average. Neither the half-strength nor 7D regret interval excludes zero. The predeclared rule requires improvement against all three controls. It failed. Those comparisons use the same new positions across arms. The earlier 7D headline came from a separate sample.

Five thousand paired draws resampled four-game team blocks within pack and opponent. Synchronized team-pair draws across opponents gave the same regret conclusions. The larger reference's two independent halves agreed on 464/484 choices. In the predeclared close subset (tactical gap ≤.10), just 34 positions in 32 games remained. Ranking and 7D both reached 78.13% game-weighted agreement. This small subset gives little precision. One training seed, shared teams, related snapshots and common modeling assumptions further limit inference.

### Walk through the first disagreement in each direction

**Slowbro vs Zapdos, turn 4** (dev1 vs learned-score, `m0:a:r14`). Surf started at .70030 and Thunder Wave at .54822. Six transitions per method. The 7D adjustment lifted Thunder Wave to .71961, pushing it past Surf. The ranker gave Thunder Wave .69984, leaving Surf ahead by less than .0005. Both halves of the reference chose Surf, scoring Thunder Wave .64263. A tiny margin changed the choice.

**Snorlax vs Chansey, turn 12** (dev1 vs pivot, `m3:a:r35`). The ranker and original search chose Body Slam. The 7D and half-strength methods chose Self-Destruct. Both halves of the reference preferred Self-Destruct, with a full-reference advantage of .02874. Neither example tells us how the real opponent would have responded.

## Systems · 40%

- [Probe](../diagnostics/ranking_probe.py) used a new directory and verified all pinned 7D files plus the earlier source, model and engine checks. Archived fit, validation and evaluation games were disjoint. The selector removed all earlier 7B/C/D probe content and fit/validation observations after ignoring request ID. Up to four remaining requests per game yielded 59 fewer than the 1,440 ceiling. Five games had none. The **games** were previously studied even though these exact requests were excluded from prior probes.
- Each planner independently used **3,520 transitions**. Routing was direct 830, deep 67, light 209 and broad 275. Legal mappings, unchanged protected decisions and identical planner traces passed. All 180 altered-ID repeat calls matched, using 372 extra transitions. Only after all four choices did the 48-draw reference use another 49,296 transitions. No games, server, live policy changes or extra simulation slots for ranking.
- One-turn ranking p95 rose 5.4% versus original search, within the 20% guard. Median was 11.45 vs 10.80 ms. Preparation took 22.99 s, fitting and freezing 1.29 s, evaluation and verification 98.81 s. Total 123.11 s inside the 900 s allocation. One CPU thread and one detached worker. The worker exited cleanly. These are local timings.
- Local evidence lives under `runs/ranking-7e-1/`. The 336,303-byte `rank.json` has SHA-256 `9cdc30f33813a1918319b46d068aae1aa6a29b4c0fb60a79785569136a2feef1`. The `freeze.json` digest is `3d56f1d7003afb44ba4c562f6b7ed827600bc872596282df4b9feb0146fe2473`. `complete.json` records the individual output hashes. Local examples, private logs and weights remain ignored.
- [Read-only audit](../diagnostics/review_ranking.py) reselected the same requests, reloaded both models, reconstructed all 484 pairs of neural outputs from frozen observations, checked the four decisions using retained sampled utilities, and reconciled the reference metrics and blocks. It reuses the recorded simulations.

23 focused tests passed. The offline suite passed 855 tests in 76.20 s. One historical 4B check skipped, 14 integrations were deselected, and the existing Starlette/AnyIO deprecation warning remains.

## Reproduction

The [portable report](../diagnostics/ranking_results.py) uses Python and NumPy with [block totals](phase7e/blocks.json) and the recorded summary. Each block contains sums of per-game means in original, half, 7D, ranking order. Within each, columns are regret, top agreement and pair accuracy. Released JSON uses LF.

~~~powershell
.\.venv\Scripts\python.exe -B -m diagnostics.ranking_results
~~~

The full probe requires retained 7D and prior artifacts. The original command below refuses to reuse its consumed directory. The review is read-only.

~~~powershell
. .\scripts\env.ps1
$env:PYTHONPATH=".local/event-deps;.local/value-api;.local/value-deps"
$env:PYTHONUTF8='1'
$env:OMP_NUM_THREADS='1'
$env:OPENBLAS_NUM_THREADS='1'
.\.venv\Scripts\python.exe -B -m diagnostics.ranking_probe --output runs/ranking-7e-1
.\.venv\Scripts\python.exe -B -m diagnostics.review_ranking
.\.venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider -m "not integration" --tb=short -rs
~~~

**Next decision.** Before changing the architecture, compare the frozen 7D and 7E models on an independent set with more close decisions. Keep a representative sample alongside any deliberately enriched subset. No follow-up collection was run.
