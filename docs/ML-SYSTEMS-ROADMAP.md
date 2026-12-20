# BattleMind ML and systems roadmap

Plan each ten work sessions as six for ML and four for systems. The original
four-team Gen 1 OU pool has expanded to 48 local teams, including 12 reserved
for the [Phase 5 generalization test](PHASE-5-STATUS.md). Training and
inference ran on CPU. Previous V6 and eligibility smoke attempts remain incomplete.

Phases 1–4 below are the initial plan. The [Phase 3E–4C record](PHASE-3E-TO-4C-STATUS.md)
documents the actual experiments and their scope.

| Stage | ML sessions | Systems sessions | Evidence to move forward |
|---|---|---|---|
| 1. Position value | 6. Predict wins with logistic regression and a small PyTorch network | 4. Validate retained logs, version features, reload checkpoints, measure runtime | Reproducible grouped test scores, calibration and uncertainty |
| 2. Generalization | 6. Compare material only, active matchup and public history. Reserve an opponent family for a separate test | 4. Build a local batch inference service, measure throughput and p50/p95 latency under controlled load | Error breakdowns, ablation table and a reproducible load test |
| 3. Decision quality | 6. Compare a frozen policy against a critic-assisted variant with action-specific evidence | 4. Profile simulation, expose metrics, test queue backpressure and failure handling | Fresh balanced battles and a comparison against initialization |
| 4. Opponent-aware learning | 6. Compare actor-critic with and without a frozen switch estimate under equal budgets | 4. Stream spectator metrics, evaluate Redis Streams for independent workers if a queue bottleneck is measured | Multiple seeds, block uncertainty, exclusions and a live explanation |
| [5. Neural search and transfer](PHASE-5-STATUS.md) | 6. Train value and reply ensembles, compare flat and learned forecasts, allocate a second step and test transfer | 4. Isolate simulated worlds, validate teams and transitions, replay choices and publish portable results | Completed 5A–5F. Better held-out forecasts. Search gain over tactics uncertain. [Decision walkthrough](PHASE-5-WALKTHROUGH.md) |

Redis requires a concrete use for durable dispatch and duplicate protection.
Keep simulation local. A later AWS exercise could package a public-safe inference
demo with least-privilege IAM and cost limits under separate authorization.
Graph routing belongs in a project with an actual routing problem.

## First experiment

Use only retained V4 manifests. Keep both perspectives and every decision in their
original whole-battle partitions (108 fit, 36 validation, 288 retrospective test).
These battles have been analyzed previously. No unseen-team or human claim.
Use verified natural completions only. Predict an outright win from the observer's
pre-decision state, with draws counting as non-wins. Weight each battle equally,
each side equally within it, and each decision equally within a side.

Compare training prevalence, logistic regression and a 32/16 ReLU multilayer
perceptron on identical inputs. Full-batch AdamW on CPU, seed 42, learning rate
0.01, weight decay 0.01, maximum 120 epochs per model. Keep the earliest lowest
validation log loss. Save and reload both before reading test outcomes. Report
log loss (primary), Brier score, calibration, turns 1–10, 11–25 and 26+, and
1,000 paired whole-battle bootstrap draws for the neural minus linear difference.
Retain negative results. A position value describes play under the recorded
policy mixture. It cannot rank unplayed actions by itself.
