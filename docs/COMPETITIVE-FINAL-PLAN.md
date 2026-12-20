# Independent integrated evaluation | 960 reserved games

This is the final contrast from the [campaign protocol](COMPETITIVE-RESEARCH.md) and [locked allocation](../configs/competitive-research.json). It has no checkpoint selection step. The identity of the integrated player was fixed before collecting 4C games. Development results cannot replace it with a more favorable participant.

## Freeze

* **Control** is the [3B actor](ACTION-NEURAL.md) with three frozen full-model seeds, native ordinary menu probabilities, deterministic argmax and its original forced, singleton, uncertain and engine handling.
* **Integrated** is that actor plus [tactics](COMPETITIVE-4A-PLAN.md), [one-step value guidance](COMPETITIVE-4B-PLAN.md) and the conditional [hidden slot penalty](COMPETITIVE-4C-PLAN.md). Both ultimately select from the observed legal menu. No online history model from 3E, parameter updates, memory transfers, additional learning or selection.
* The whole bundle versus 3B is the only primary question. No estimate of a component's marginal causal effect can be recovered by subtracting historical arm means. Use the controlled development ablations to assess components.
* Runtime requires the exact 3B actor, 4A and 4C profile proofs, V4 predictor, V5 c1, Phase 2 ensemble, public fit aggregates and legal support catalog frozen in 4C. Before dispatch verify the 4C and final model provenance and source agree on the policy, feature and scoring path, verify all 1,824 distinct development identities and reservations, and execute the strict loader and all team checks. Record the final source and configuration manifest. Keep public-only inputs, separate journals and legacy terminal validation.

## Schedule

Five cycles with seeds 4900–4904. Cross both opponents (frozen V2 heuristic and V5 learned-score) with both four-team packs, then both arms. Reverse arm order on odd cycles. Each of 40 cells contains 24 games, reversing both assignments and challenger for every unordered pair. Verify the actual seat in the end record. Each arm plays 480 games, 120 per stratum. Showdown RNG is independent. Fresh battles on familiar teams and against related agents test this local distribution. They cannot support human, ladder or new-team claims.

Loopback only, concurrency one, 300 turns, 60 s per game and 600 s per cell. 6,000 s total final phase allocation, the supervised live job limited to 5,000 s including built-in 90 s report and 30 s cleanup reserves. Leave at least 1,000 s for preflight and other checks, reports and hashing. Never resume or repeat this phase. Keep caps and unsupported clause records excluded with explicit counts. A cleanup failure, timeout, invalid action, unexpected warning, unverified terminal, overlap or replay failure blocks a competitive conclusion. Stop per the [campaign rules](COMPETITIVE-RESEARCH.md).

## Analysis

For each opponent/pack stratum use (wins + 0.5 × draws) / supported games. Primary estimate is the mean of four integrated minus control differences. Resample the same four-game schedule blocks in both arms within each stratum, 10,000 times, seed 20261220. Report 2.5th and 97.5th percentiles, W/L/D, supported and requested counts, descriptive Wilson intervals for outright wins, and extremes assigning missing slots 0 or 1 in opposite directions. Apply the predeclared 99% coverage, positive lower percentile, positive worst-case difference and complete audit conditions. Separately report whether the estimate and the lower bound exceed five points and flag any opponent drop of ten points or more.

Report the range when omitting one team pair in one pack across cycles and opponents, keeping equal stratum weights, as sensitivity only. Give policy latency, score per inference second, switch behavior, disabled stays and conditional finishing opportunities. For interpretation, measure changes when toggling score layers on the same menus and separate common shifts from rank changes. Report offline slot and value prediction metrics with their own targets and exposure counts after collection. No turn-level test of playing strength, matched simulation claim, performance tuning or transfer of final outcomes into learning.

~~~powershell
# After the shared environment setup, from a fresh campaign only
.\.venv\Scripts\python.exe -B diagnostics/competitive_budget.py final collect 5000
~~~
