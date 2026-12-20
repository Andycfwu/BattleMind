# BattleMind after Phase 2

**Proposed direction for review.** Build a Gen 1 OU player whose *decisions* improve on strong baselines under a measured desktop budget. Use Metamon to make the test harder and to introduce human behavior under controlled conditions. Keep the action model, data-quality assessment and local measurement system independently explainable. No roadmap item here is authorization to implement, download or run an experiment.

## Read in decision order

1. [What actually works](BATTLEMIND_CURRENT_STATE.md) and [what Metamon supplies](METAMON_RESEARCH_AUDIT.md)
2. [Comparison of six strategies](ARCHITECTURE_COMPARISON.md) and [target architecture](RECOMMENDED_ARCHITECTURE.md)
3. [Benchmark and evidence rules](BENCHMARKING_STRATEGY.md) and [desktop limits](COMPUTE_AND_COST_ANALYSIS.md)

The [earlier roadmap](ML-SYSTEMS-ROADMAP.md) proposed critic-assisted decisions next. Revise that sequence. The value service maps 576 ordinary opening decisions to five different feature vectors and does not evaluate alternative actions. The V4 evaluation left out a strategy from fitting in Phase 2, while related heuristics remained. An independent family test is still owed. Adding a critic, more historical input or new infrastructure before resolving both issues would muddy the experiment.

## Essential path, 60% ML / 40% systems

Illustrative 100-hour allocation at ten focused hours a week. Ranges allow for debugging and do not include waiting for rights, model availability or unattended computation. Hours are planning estimates, independent of experiment wall-time ledgers. Existing paths link to code. All new file names are proposals.

| Stage | Target ML / systems hours | Effort range | Deliverable to review |
|---|---:|---:|---|
| 3A. Data contract and baselines | 8 / 6 | 11–18 h | Local exact-menu dataset and public-evidence bias report |
| 3B. Compact policy | 14 / 5 | 15–24 h | Frozen linear and neural controls, score and latency reports |
| 3C. Transfer pilot | 14 / 6 | 15–26 h | Rights-cleared data card and no-prior / frequency / learned prior comparison |
| 3D. Qualification | 5 / 11 | 12–24 h | Local engine restored, approved team packs and one native opponent under test |
| 3E. Controlled play | 14 / 6 | 16–30 h | Frozen panel, comparison, all failures and uncertainty |
| 3F. Demonstration | 5 / 6 | 8–18 h | Clean replayable evidence, interview-ready explanation |
| **Total** | **60 / 40** | **77–140 h** | A result worth showing even if transfer loses |

A short internal screen can precede full qualification. The full study may take longer if compatibility work expands. Prefer finishing a credible local study over claiming an incomplete external one.

### 3A. Exactly what the next implementation round should do

**Scope the next request to retained V4 development games only.** No live engine, Metamon installation, external data, optimizer for an RL policy, historical finals or new service. Use CPU and a fresh ignored directory. A standalone 1 GiB working-data cap and a few minutes of processing should be ample for this first offline job. Stop on unverified data.

- Use [value_data.py](../src/battlemind/value_data.py) for the integrity pattern, [labels.py](../src/battlemind/labels.py) and [schema.py](../src/battlemind/schema.py) for the contract. Create proposed src/battlemind/action_data.py, tests/test_action_data.py and a narrow diagnostic for simulating spectator information. Keep source hashes and evidence loaders compatible. Use the chooser's snapshot for imitation, the associated observer's for opponent modeling. Store targets and offline reasons separately.
- Reconcile the [existing development manifest](../runs/v4-development/development-data/manifest.json), verify file and snapshot digests, request ID, semantic choice, mapping, actual locked evidence and natural completion. Preserve exclusions. Build a variable legal menu with explicit move, switch and engine kinds. Reject accidental cross-game joins, snooping at later turns, duplicated IDs and unsupported rows. Do not feed the source policy's scores or identity to the model.
- Reproduce the [benchmark census](BENCHMARKING_STRATEGY.md) of 9,599 decisions in 144 games, 5,694 ordinary multi-option fit rows and 1,966 check rows before additional filtering. Exercise permutations, forced replacements, engine-plus-switch menus, unknown features and altered hidden suffixes. Measure exact event recovery, coverage and missingness versus a public-only projection, including the 744 unannounced or prevented moves in the genuine-choice subset. The oracle labels are used to score the extractor, never to construct its inputs.
- Fit only a smoothed frequency control and a regularized conditional linear action scorer under a declared CPU budget. Use a fixed three-point regularization grid and validation-only selection. Compare against uniform legal loss and the generating policy's own choices as an offline reference. Record accuracy, loss, missingness, per-kind metrics, hashes and timing. Show a real case where two openings with the same value vector receive different action features.

**Gate.** Zero split overlap, zero illegal output, complete denominator reconciliation, repeatable logits after reload, and passing leakage and negative tests. If the linear baseline fails to beat uniform, inspect target alignment and feature coverage before increasing capacity. Even a perfect clone would certify plumbing, not competitive progress.

### 3B. Can a compact neural policy learn better preferences?

Depends on 3A. Proposed action_policy.py and action_fit.py alongside [reinforce.py](../src/battlemind/reinforce.py), plus tests/test_action_policy.py. Keep the rollout and viewer defaults frozen. Encode known species, own moves, observed opposing moves, public stages, uncertainty masks, separately pooled teams and legal move or reserve features. Use one shared scorer around 0.1–1M parameters and cross-entropy. Singletons remain deterministic. Separate forced decisions and mixed engine menus. Report an explicit gated frozen reference for any unsupported class, never a silent random substitute.

Compare the same examples and three seeds to the linear control. Ablate species/move identity and history. Require the action descriptor to distinguish examples the old encoder merges and verify candidate-order equivariance. Measure opening and late-game errors, checkpoint safety and p95 single-decision time, targeting at most 20 ms on the CPU for the compact model. Budget CPU first, tens of minutes for prototyping, use CUDA only if measured. If the neural model does not improve validation loss consistently, freeze the linear student for the next comparison. A weak demonstrator limits both.

### 3C. Can human public evidence improve the same policy?

Depends on 3A and data-use review. Proposed offline research/metamon_import.py, public_events.py, tests/test_public_events.py and a manifest of revisions, attribution and checksums. No runtime dependency on Metamon. Start with the [parsed Gen 1 v6 archive](https://huggingface.co/datasets/jakegrigsby/metamon-parsed-replays/tree/v6) only under a separately reviewed noncommercial scope. **1.26 GB compressed** even for a small subset. If a faithful prefix requires raw logs, obtain permission for that source first or stop. Allow no more than 4 GiB pilot data. Target 100–500 distinct audited replays to qualify semantics, then a separate bounded 1k/5k/10k learning curve only if justified. Sample across dates and split whole replays before fitting.

- Use observed prior public events only. A paired opponent view can help check what was revealed. It cannot recover the original private request. Drop unresolved action or timing labels. Log all exclusions. Never infer a complete switch opportunity from a spectator log.
- Compare a species-conditioned smoothed frequency prior against a small public event model on held-out future upload windows. Join supported events to legal actions only as a bounded score term on the frozen 3B scorer. Select strength including zero using validation only. Compare event likelihood, coverage, abstentions, changes to switches and timing. Distinguish learning human actions from reproducing historical local bots. Do not optimize the new prior for agreement with weak bots.
- Require zero demonstrable suffix leakage or cross-POV split overlap. Predeclare a useful coverage floor before training, suggested 80% of ordinary development requests with all alternatives mappable. Report coverage per action family so mapping bias cannot disappear in the aggregate. Require the learned event model to beat the frequency control on its own time split before costly live tests. Confirm the added signal changes a nonzero fraction of legal choices.

If provenance fails, demonstrate the limitation and fall back to a local-only or separately qualified teacher comparison. If the prior is unhelpful, retain the student and revise the research question before new collection. Anticipate minutes to a few hours locally depending on sample size and CPU decoding. See [compute assumptions](COMPUTE_AND_COST_ANALYSIS.md).

### 3D. Qualify opponents and harder teams

Can proceed in parallel with 3B/3C after approval. [Runtime guard](../src/battlemind/environment.py), [environment script](../scripts/env.ps1), [versions](../configs/versions.json), [team fixtures](../configs/teams), [runner](../src/battlemind/runner.py), proposed research/opponent_bridge/ and tests/test_opponent_contract.py. First restore v24.19.0 resolution in an isolated, pinned location or review an upgrade separately. Keep loopback binding, strict validation and recording. If the new evaluation depends on public-terminal-v2, separately qualify its lifecycle and budget. Never resume the failed smoke. A legacy-policy comparison must declare its actual contract before collection.

Obtain permission for team sources or use independently authored legal teams. Qualify originals before any derived normalization. Compare the original four-team pack to held-out packs. Start with a native heuristic such as EmeraldKaizo in an isolated environment, then Minikazam only after an offline load, reset and mapping test. Native clients generate their own actions from their own public and private view. The supervision process can record returned actions offline. No remote play or fallback retries. A CPU and bounded local disk should suffice for the heuristic. Budget CUDA separately if truly required.

Gate on successful version and team checks, exact legal transport, distinct battle IDs, reliable timeout/cleanup, observed player roles, compatible evidence, and a fully frozen opponent manifest. Include rejected and replaced choices in contract tests. A reviewed native opponent with richer information is a separate systems track. If integration exceeds its time box, run a properly labeled V2/V5 study on novel local teams. Do not claim Metamon compatibility or unseen-opponent generalization.

### 3E. Measure play independently

Depends on frozen 3B, one accepted treatment and 3D. Proposed configs/action-benchmark.json and scripts/benchmark-actions.py using [runner](../src/battlemind/runner.py), [reporting](../src/battlemind/reporting.py) and immutable ledger patterns. Follow [the protocol](BENCHMARKING_STRATEGY.md). Declare fresh game, wall, disk, audit and shutdown budgets before any play. Include technical checks and collect no exploratory retries. With old clients 96 games were approximately a minute of amortized work and 1,728 games would be roughly 15–18 minutes and 3 GB. These estimates exclude changes in latency, server preflight and external integration. Measure a separately authorized functional check before setting actual limits.

Use 96 games only as an optional operational screen. For confirmation compare the same trained student with and without the selected signal, across training seeds, packs and fixed opponents. Keep the direct score against V5 visible. Report all seed-level and opponent-level differences, score uncertainty, cap sensitivity, inference costs and how frequently actions change. Seek a practically meaningful +5 score points, with evidence requirements in the protocol. Distinguish a useful learning result from competitive parity. Stop on failures of integrity. If results are negative or uncertain, preserve them and publish 3F. No rerun for a favorable outcome.

### 3F. Deliver a readable public demonstration

Depends on trustworthy evidence, even if the hypothesis failed. Reuse [viewer_records.py](../src/battlemind/viewer_records.py), [demo_bundle.py](../src/battlemind/demo_bundle.py), [value_api.py](../src/battlemind/value_api.py), [benchmark-value.py](../scripts/benchmark-value.py) and the [interview guide](INTERVIEW.md). No live public server required. Render sanitized local recordings with actual own legal alternatives, scores and the prior's contribution. Include a loss, an abstention and a success from a predeclared selection rule. No claims of counterfactual wins. Preserve viewer defaults and exclude unsanctioned assets, external weights, usernames and private journals from public material.

Ship a short video or licensed screenshots, a reproducible offline command on a clean machine, a model card, cost and ablation table and a data attribution manifest. Measure multi-game latency under serial and concurrent HTTP loads and parity against direct inference. Require every reported aggregate to regenerate from shareable summaries, or label any local-only dependency. If distribution is blocked, provide source, small independently generated examples and aggregate metrics with honest reproduction limits. CPU-only, no new games.

## Optional branches after a result

Pick **one** based on observed errors. Each requires its own approval and a fresh untouched benchmark.

| Trigger | Experiment and proposed location | Effort and compute | Continue only if |
|---|---|---|---|
| Strong teacher wins under fair conditions | Cache compatible distributions, compare hard labels and soft distillation at matched examples in research/distill.py | 20–40 h, single GPU or CPU teacher if fast enough | Student beats equally sized unassisted control at fixed cost. Otherwise report the compression gap. |
| Losses concentrate on wrong switch destinations | Smoothed compatible-set beliefs plus held-out calibration in a new belief.py, ablate versus [uniform anticipation](../src/battlemind/anticipation.py) | 15–30 h, CPU | Better probability estimates change decisions and improve fresh scores. Otherwise keep the prior diagnostic. |
| Tactical failures remain | First evaluate damage-range features, then budgeted simultaneous one-turn planning in research/planning/ | 30–70 h, CPU with strict deadlines | Mechanics checks and a live gain over an equal-time direct policy. Otherwise return to the direct model. |
| Sufficient varied, reliable complete episodes | Compare a compact advantage-weighted offline agent to behavior cloning in research/offline_rl/ | 35–70 h, single GPU, no simulated throughput assumption | Matched data, stable estimates, no missing-transition shortcuts and an independent play gain. |
| Imitation hits a measured ceiling | Warm-started on-policy improvement with fixed reference and archived opponent mixture, separately versioned collector | 40–90 h, CPU rollout plus optional GPU | Stronger than frozen initialization without forgetting, measured across seeds. Address terminal lifecycle first. |
| Sustained measured serving backlog | Batching, queue limits, backpressure and metrics around [local API](../src/battlemind/value_api.py) | 8–20 h, local load generator | Better throughput at same p95 and correctness. Redis or cloud only for a demonstrated deployment need. |

## Parallel work and independent contribution

One Codex subagent can own offline prefix parity and missing-label fixtures. A second can own the model and order-invariance tests using a frozen toy schema. A third can assess opponent runtime/rights and team disjointness. The main engineer owns the decision contract, review of leakage tests, outcome definitions, freeze and the only live ledger. Parallel code review is useful. Parallel battle collectors defeat this budget.

For a new graduate résumé, lead with the hardest demonstrated result. Examples include the measured announcement bias on verified decisions, a reproducible speed-versus-strength tradeoff, or an independently trained policy that beats a named reference with uncertainty on disjoint teams. State the exact test population and include upstream pretraining and CPU costs. Avoid claims of general human strength, learning merely from playing, a novel RL algorithm, or production scale based on a local load generator.

For a research submission, the most promising question is **how censoring of public actions changes policy transfer under partial observability**. Compare paired private and public reconstructions, stratify by information loss, test an explicit treatment against masking and simple priors, and measure transfer in games. The [original work](https://arxiv.org/html/2504.04395v2) already studies missing labels, and [recent search research](https://arxiv.org/abs/2612.08749) studies offline versus live disagreement. Novelty would require a fresh literature review, broader team and policy populations, independent reproduction, licensed release and evidence beyond these case studies. An honest null result can be an excellent engineering portfolio. Publication is speculative.
