# Phase 6 | How the player decides

[Plan](PHASE-6-PLAN.md) · [Training](../diagnostics/phase6_fit.py) · [History](../src/battlemind/planning/sequence.py) · [Search](../src/battlemind/planning/adaptive.py)

## 6A and 6B — forecast and calibrate

Freeze Phase 5's 61 public position features, three reply networks and their original
temperature, three outcome-value networks and the tactical action prior. The Phase 5
response classes are previously revealed switch, new switch, attack, trade,
recovery, status, setup and other. These are the historical operational categories.
For example a zero listed-power attack can land in other. Only the offline label join
knows if a legal move and switch were both available to the other side. The model
predicts an intended reply conditional on that eligibility. At inference the eligibility
is unknown. An announcement does not prove a selection, success or execution.

For the twelve preceding turns, encode the publicly announced opponent move family
or switch to a known or new public slot. A switch after a faint gets its own token.
Use separate cannot-act and missing tokens. Multiple announcements, drags, uncertain
switches and a possible lock/copy/charge on that turn or the preceding two turns
map to ambiguous. Left-pad with a separate symbol. Ignore the opening send-out as an
action. Compute from scratch each request. No key, nickname, true hidden destination,
previous battle or mutable memory. The state control already has two recent-switch flags.

For each of three seeds, concatenate a 16-unit GRU's last hidden state with the
61 features. Apply a 32-unit SiLU layer, then eight outputs and add 2 tanh(output / 2)
to the frozen logits. Zero-initialize the output projection. The state control omits
the GRU. Optimize only the correction using the [declared settings](../configs/phase6.json).
Average logits across seeds. Fit one temperature and a **shared** switch offset per
ensemble, including a separate base calibration. Divide first, then add the offset to
both switch logits. Break grid ties by closeness to identity, then numeric order.
The cold-start baseline is the calibrated base. Development frequency uses weighted
fit counts times the number of examples plus one per class. Smooth public proxy counts
with six observations' worth of that prior. Also blank the history of the trained GRU.

For n event proxies in the window, use weight
`w = n/(n+3) × clamp(1 − 4D, 0, 1)` on the corrected distribution and `1 − w` on
the calibrated base. D is the average total variation distance of each calibrated
member from their mean distribution. Normalized entropy H divides mixture entropy
in nats by ln 8. D measures seed disagreement. Shared blind spots can have small D.
H measures dispersion, including genuinely unpredictable behavior. Neither certifies accuracy.

## 6C and 6D — use the forecast within a budget

Apply the existing support gate first. Forced, singleton, engine, volatile, lock,
unsupported and clear-margin requests retain the direct legal choice. For supported
positions the calibrated policy uses the original tree with only root probabilities
changed. Continuation policy, masked hypothetical replies, moveset proposals,
Gen 1 mechanics and observer-only neural leaf values stay frozen.

Adaptive starts with the top three tactical scores. Drop third if over 0.25 behind
first. For first-to-second gap g, apply the following rules in order.

| Rule | Sampled worlds | Second-step expansions |
|---|---:|---:|
| g ≤ .06, H < .60 and D < .06 | 3 | Up to six via the Phase 5 tree |
| g ≤ .25, H ≥ .48 or D ≥ .04 (any) | 3 | 0 |
| Otherwise | 2 | 0 |

Candidates within a world face the same sampled response. Compare each candidate's
mean backed value with the tactical leader. Subtract `(.10 + .25 H)` times the mean
positive shortfall to that leader across worlds. Multiply this difference by four,
clip to ±0.60 and add to the tactical score. Unsearched choices retain their scores.
Take the first legal maximum. This is a cautious decision preference under few samples,
not an unbiased estimate of action value. The model never sees simulator RNG or the
opponent's actual party. Use existing bounded static-profile, support and set-validation
caches. No reuse across hidden worlds of a realized transition or an action.
The 15-transition cap is deterministic. Check a two-second deadline before/after
simulation stages with the existing per-call pipe timeouts. Expiration stops the run.
A blocking call can finish after the check. There is no clock-dependent choice or retry.

## 6E and 6F — inspection and tests

The read-only viewer uses an audited completed adaptive game. Take the first game
in schedule order with a changed tactical choice and supported public replay assets,
preferring an actual search over a direct-only example. Do not filter on wins.
Show public animation and a strict allowlist of post-game player-A decision fields.
One time index can have both an ordinary decision and a forced replacement.
Streaming a recorded frame is independent of the live request path.

Before final collection, compare all three search players on the same sampled
development observations. For adaptive, remove risk, restore full computation or
replace the mixture with calibrated probabilities while holding its budget signal fixed.
These are decision comparisons only. Keep the first four-game block per cell, at most
64 player-A observations per cell with evenly spaced indices. Replay identity changes
on a subset. Require all policies legal, nonzero simulation coverage, exact loader,
frozen input checks and detached engine qualification. No threshold-based tuning.

Final references [Pressure and Counter](../src/battlemind/planning/panel.py) share
neutral-spread conditional damage estimates. Pressure values aggressive trades and
status. Counter also considers the last and worst revealed incoming attack and can
pivot to reduce exposure, with a two-turn switch cooldown. Both respect disabled
actives and legal replacements. Both are newly authored and unranked.

Ten equal-width calibration bins include 1 in the last bin. ECE is the weighted
absolute gap between accuracy and confidence per bin, summed over bins. Binary
switch reliability uses observed switch fraction. Use whole-block forecast intervals
with 2,000 draws, seed 6200. Compare high vs low disagreement thirds. Use the
[locked competitive plan](PHASE-6-PLAN.md) for scores, exclusions and decision gates.
