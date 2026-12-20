# Competitive research | Phase 3E through 4C

**Complete.** The frozen integrated player scored **56.35% vs 40.21%** for the original neural player on a fresh 960-game local Gen 1 OU schedule. The difference was **+16.15 percentage points** with a 95% paired block interval of **+11.04 to +21.25**. The strongest separate evidence is for tactics. Value guidance and hidden-move prediction changed decisions, with no clear additional gain in battle score.

[Final results and reproducible arithmetic](COMPETITIVE-FINAL-RESULTS.md) · [Architecture, worked examples and interview guide](PHASE-4-INTERVIEW-GUIDE.md) · [Predeclared final](COMPETITIVE-FINAL-PLAN.md)

The games were new. The eight teams and two related reference policies were familiar. No human, ladder, unseen-opponent or new-generation claim. Historical V6 acceptance and the terminal-v2 lifecycle remain incomplete. Previous REINFORCE updates did not establish a strength gain.

## Starting point

Phase 3D.1 was verified and pushed as `b620d7d`. All 95 inventory hashes, 12 terminal results and 377 neural choices matched the [retained smoke](NEURAL-LIVE-RESULTS.md). The smoke's 2/9/1 record does not rank the policies. The eight teams passed the pinned engine checks. The qualification pack has new arrangements but shared sets. The three 3B networks, history prior, fit counts, V4 predictor and selected V5 checkpoint remain frozen.

## Budget and protocol

[Single-use plan](../configs/competitive-research.json) · [Protocol](COMPETITIVE-RESEARCH.md) · [Cross-phase audit](../diagnostics/campaign_audit.py). All allocations are closed. All 2,784 planned, reserved and requested slots are accounted for, including 960 protected final slots. No retries, duplicate requests or never-started planned games. The remaining 816 games under the 3,600 ceiling were unused.

| Phase | Planned games | Maximum wall seconds | State |
|---|---:|---:|---|
| 3E | 288 | 2,400 | [288 verified](COMPETITIVE-3E-RESULTS.md), 315.72 s including checks. History +7.29 points, inconclusive |
| 4A | 384 | 3,600 | [384 verified](COMPETITIVE-4A-RESULTS.md), 377.16 s. Tactics +21.88 points, 1,264 neutral profile checks passed |
| 4B | 576 | 3,600 | [575 scored, one cap](COMPETITIVE-4B-RESULTS.md), 885.43 s including [shutdown repair](COMPETITIVE-4B-CLEANUP.md). Value +1.30 points over tactics, inconclusive |
| 4C | 576 | 3,600 | [576 verified](COMPETITIVE-4C-RESULTS.md), 723.18 s. Conditional log loss improved .066 on public windows. Only 9/15,428 different choices vs species frequency. Score −7.55 points, inconclusive |
| Final | 960 | 6,000 | [960 verified](COMPETITIVE-FINAL-RESULTS.md), 950.17 s. Integrated 269/208/3, 3B 189/283/8, W/L/D |
| Checks and contingency | 0 | 2,400 | Unused. Checks charged to their respective phases |

## Evidence by component

| Question | Evidence | Decision |
|---|---|---|
| Does a human event prior help? | 3E 3B and count 37/58/1 each, history 44/51/1. History vs base interval −.52 to +15.10 points | Retain as comparison. Do not add to the integrated player |
| Does explicit tactical reasoning help? | 4A 114/77/1 vs 71/118/3. Interval +12.50 to +31.25. The tactical advantage over 3B also appeared in 4B | Strongest component evidence. The reranker changes several rules at once |
| Is projected position value worth its cost? | 4B 112/80/0 vs tactical 109/82/1. Interval −7.29 to +9.90. Final full value log loss .51753 vs .51382 for material alone | Keep it as a separate ablation. Predicting an observed outcome is easier to validate than ranking a hypothetical position |
| Do public reveals matter? | 4C conditional 105/87/0 vs frequency 119/72/1. Interval −15.63 to +.52. Against disabled 103/89/0 the change was +1.04 points [−7.29,+9.38] | Further evidence of better slot prediction on 12,995 fresh windows, limited influence on choices |
| Did the frozen combination improve? | 960/960 verified, score up in all four strata. p95 client inference 2.00 → 3.29 ms. V5 qualification score still 45.42% | Yes on this panel. The final isolates the whole combination only |

## Resources and failure accounting

The single-use [supervisor](../diagnostics/competitive_budget.py) charged 3,251.66 of 21,600 seconds (54 min 12 s) to 43 jobs, including offline suites, failed work, launch, gameplay, model checks, audits and reports. This is measured command time, excluding development, inspecting summaries, writing documentation and Git. Sampled CPU totaled 2,898.27 s. Sampled process-tree peak RSS was 1,173 MiB. Sampling can miss short-lived processes. The closed campaign directory measured 6,797,256,525 bytes (6.33 GiB of 10 GiB), 216 bytes more than the size sample just before the final ledger write. No GPU training, additional external data, new dependencies, paid services or public connections for battle play.

Python 3.14.3, NumPy 2.5.2, PyTorch 2.10.0+cpu with one thread, poke-env 0.16.1, Node 24.19.0 and [Showdown 2f5b273](https://github.com/smogon/pokemon-showdown/tree/2f5b273925862ac242b419086c1e7a8868b51da1). The RTX 3080 was available. The small models and batch sizes fit CPU execution, so no GPU installation or speedup claim. The existing reviewed build passed the checks. The available pnpm differs from the build pin, as recorded in [qualification](COMPETITIVE-QUALIFICATION.md). No rebuild.

Across all phases, **2,783 scored games, 22 draws, one excluded turn cap**. The four recognized client messages were 4B Wrap annotations. Zero invalid actions, unknown intended labels, quarantines, timeouts, game crashes, cancellations or missing records. All 237,901 journaled decisions were checked for commitment and 118,769 neural decisions reproduced. The distinction between a verified intention and a public announcement remains essential. No updates used these outcomes. All services were loopback-only and closed.

The final local offline suite passed 732 tests including existing workspace tests. One 4B pre-dispatch-only check was skipped after its successful dedicated run. Fourteen unrelated integration tests were deselected. One existing Starlette/AnyIO deprecation. The local official-engine jobs supplied the integration coverage. [All commands](COMPETITIVE-RESEARCH.md) and phase-specific tests, failures, metrics and hashes are linked in the table above.

## Audit trail and next decision

3E `7c6a553`, 4A `4d8a8d5`, 4B `cf051c0`, 4C `5bf4865`, final protocol `603ad95`. Two jobs failed. The first 4B collection stopped on a normal socket close during cleanup after the cap. One offline repair test lacked a temporary directory and was fixed. The separate single-use `4b-balance` job rechecked all 432 prior games and used only the 144 untouched slots. Both inventories and `stopped-4b.json` remain intact.

The ignored local root is `runs/competitive-3e-4c-1/`. See `ledger.json`, `jobs/`, `campaign-audit.json`, the per-phase freezes, cell reports, `metrics.json` and `hashes.json`. 4B's combined index is in `4b-balance/`. The [final report](COMPETITIVE-FINAL-RESULTS.md) publishes the aggregate blocks and the exact digest of the closed ledger. Full replay requires the local model files and compatible source. The historical results are unchanged.

**Next, if separately authorized**, test transfer with the same frozen 3B, tactical and integrated players on a genuinely new, sealed team pack and an independently designed reference policy. Including tactical alone would show whether paying for the value and belief layers is justified. Stop here before any further experiment.
