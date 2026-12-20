# Phase 3B protocol

Only Phase 3A’s pinned V4 development data, ordinary menus, same game/side
weighting and split. Replay the frozen linear checkpoint and compare paired
validation NLL (primary), top-k, switches, turn bands, Brier and calibration.
No new games, external data, policy registration or RL. Report first-option
determinism for singletons and explicitly route unsupported requests to V2.

Predeclare a shared team encoder and shared legal scorer. Test full, no explicit
identity (remove species/move indicators and crosses, retain derived attributes),
and no recent history (remove recent events and switch cooldown, retain current
reveals). Train each with seeds 42–44 on one CPU thread, AdamW lr .003, decay
.01, gradient norm cap 1, batch 256, 20 epochs, earliest minimum validation NLL.
No additional search. Stop on nonfinite values. Target under ten minutes.
Use the mean of three full-model probabilities as the primary prediction.
Report individual seeds. Keep linear unless all full seeds improve validation
NLL, the ensemble improves exact switch agreement and end-to-end ensemble
p95 is ≤20 ms on the validation workload. No tuning on these results.
Bootstrap matched games as in 3A. Development comparisons only.
