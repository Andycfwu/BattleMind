# Phase 3A offline protocol

Use only the original V4 development inventory with SHA-256
56faeade69712b6d450430ed0c961b459adc50f06291d67687ebd7e5d42b45e6.
Preserve its 108 fit / 36 development check games. No historical finals,
external data, new games, policy integration or reward optimization. Check
is validation for model selection, never an untouched test.

Rebuild the player choice and public evidence contracts before training.
Score the deterministic generating policies as a replay integrity reference.
Measure public move and switch recovery independently from private choices
using chronological announcements and faint events. Distinguish engine,
forced, ambiguous and missing actions. Count hidden actions even if they
do not enter public-only metrics.

Fit only ordinary multi-option chooser requests. Preserve every category
in the census. Compare uniform legal, add-one chosen/available rates by
move ID or switching species normalized within each menu, and a conditional
linear softmax on visible candidate features. Use game-balanced, then
side-balanced, then decision-balanced weights for the linear loss and
evaluation. Frequency rates count opportunities directly. Fit vocabularies
and coefficients on fit only. Use CPU float64, zero initialization,
one torch compute thread and at most 150 full-batch L-BFGS iterations per
L2 strength (0.01, 0.001, 0.0001). Choose lowest check negative log
likelihood, stronger penalty first on ties. Use no policy scores or IDs.
Measure top-1 and top-3 (original legal order breaks ties), calibration,
behavior by policy, turn and action kind, inference time and reload parity.
Use paired whole-game bootstrap intervals (1,000 resamples, seed 42)
as descriptive checks. No conclusions about battle strength.

One fresh run directory per invocation, 180 s wall target, 1 GiB working
data ceiling, no live services. Record source and output hashes. Stop on
corruption or nonfinite scores. See [benchmark design](BENCHMARKING_STRATEGY.md).
