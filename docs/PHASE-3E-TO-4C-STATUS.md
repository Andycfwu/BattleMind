# Competitive research | Phase 3E through 4C

**Scope.** Measure whether an observer-only neural player improves on its own frozen initialization. Gen 1 OU, loopback, one game at a time. This is a local eight-team study against two related agents. V6 acceptance and the terminal-v2 lifecycle remain incomplete. Historical REINFORCE updates did not establish a strength gain.

## Starting point

Phase 3D.1 was verified and pushed as `b620d7d`. All 95 inventory hashes, 12 terminal results and 377 neural choices matched the [retained smoke](NEURAL-LIVE-RESULTS.md). The smoke's 2/9/1 record does not rank the policies. The eight teams passed the pinned engine checks. The qualification pack has new arrangements but shared sets. The three 3B networks, history prior, fit counts, V4 predictor and selected V5 checkpoint remain frozen.

## Budget and protocol

[Single-use plan](../configs/competitive-research.json) · [protocol](COMPETITIVE-RESEARCH.md) · Local ignored evidence under `runs/competitive-3e-4c-1/`. Use the ledger and each frozen cell directory to recover progress, never restart consumed phases. Preserve actual failed attempts. The aggregate 3,600-game limit is partitioned before any new game. Planned use is 2,784 games with 960 reserved exclusively for the final. Separate ceilings cover all experiment commands including validation, reporting and cleanup. No paid services or new research downloads planned. CPU execution uses the installed single-thread Torch environment. No need for additional CUDA dependencies.

| Phase | Planned games | Maximum wall seconds | State |
|---|---:|---:|---|
| 3E | 288 | 2,400 | [288 verified](COMPETITIVE-3E-RESULTS.md), 315.72 s including checks. History +7.29 points, inconclusive |
| 4A | 384 | 3,600 | [384 verified](COMPETITIVE-4A-RESULTS.md), 377.16 s. Tactics +21.88 points, 1,264 neutral profile checks passed |
| 4B | 576 | 3,600 | [575 scored, one cap](COMPETITIVE-4B-RESULTS.md), 885.43 s including [shutdown repair](COMPETITIVE-4B-CLEANUP.md). Value +1.30 points over tactics, inconclusive |
| 4C | 576 | 3,600 | [576 verified](COMPETITIVE-4C-RESULTS.md), 723.18 s. Conditional log loss improved .066 on public windows. Only 9/15,428 different choices vs species frequency. Score −7.55 points, inconclusive |
| Final | 960 | 6,000 | Reserved for 480 games per arm |
| Checks and contingency | 0 | 2,400 | No live checks planned outside the experiments |

Development comparisons use the same references and packs. All experiments measure completed games independently of label coverage. Final comparisons will use fresh identities and no model updates. Both packs will by then be familiar. This design targets a defensible local improvement claim, with no ladder or human evaluation.

## Recovery notes

3E pushed at `7c6a553`, 4A at `4d8a8d5`, 4B at `cf051c0`. The first 4B job stopped on a normal close after a cap. The separate, single-use `4b-balance` job rechecked the 432 prior games, used only the 144 untouched slots and closed. Preserve both inventories and `stopped-4b.json`. Never retry a consumed job. The read-only [transfer measurement](../diagnostics/value_transfer.py) completed for 3E, 4A and 4B. Phase 4C uses the retained human prefix. Keep generated files ignored. Do not stage unrelated preparation or README/STATUS edits.
