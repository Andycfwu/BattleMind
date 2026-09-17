# Controlled legacy versus acceptance-v1 learning — frozen specification

One separately authorized experiment, 2026-09-16. Hypothesis: under equal requested
game budgets, acceptance-v1 retains additional valid experience and may improve
learning. The preceding 24-game check established technical admission of two
additional episodes, not a learning benefit. Preserve V6's incomplete acceptance
and the original REINFORCE/actor-step inconclusive results.

## Exact contrast

Both arms copy original c0, use the same instrumented r5 engine, record all the
same evidence, and run six 72-game batches. Only the rule selecting whole episodes
for the update differs: `legacy-v1` versus frozen `acceptance-v1`. No newly learned
checkpoint enters opponents. This is outcome-based optimization against fixed
references including a historical learner, not adaptation to an evolving adversary.

Initialization SHA-256 `f7734489bce5d74ce2dedffd8ab274a8483810a03e09b48a26ea0ebf28d44287`
is `runs/reinforce-main/checkpoints/c0.json`: zero actor/value residual, original
clipped V2 prior. Strict loaders verify it is the original initialization.
Historical c6 is `597d456a01f009e4638f537d56b950983b4b2de7893f585418de1a567c51bff4`.
V4 predictor `44a403e1771cf15f31987a08d31c7856900f04d3fc2eca2c957a23704f04a252`
and selected V5 `35c2071bf94364bd8812a196091ab06c0d7c1fa994a6e0a4003c23d2ac8bcd6e`
are frozen dependencies/opponents; no model is regenerated. Engine upstream commit
is `2f5b273925862ac242b419086c1e7a8868b51da1`, instrumented build
`b2b0a1b1bdc30749a38e3c6ae3beea27ea03387d75dda0afe4e7ba7051d1b19a`, manifest
`41ec777dc02811d55c8b8c3762d24e6e5ee41c488bc3077ad3d2b1fc69d1a813`.

Architecture, features, actual legal-action softmax, temperature-one sampling,
critic, terminal R=+1/0/-1 and optimizer are unchanged. Both call the already tested
`controlled_update(..., multiplier=1)`, exactly equivalent to original experiment
`update(actor_lr=30, value_lr=.1)` on identical input (not the smoke's .3 setting).

```
gW = -sum_episodes sum_t (R - V_old) outer(state, chosen_action - E_old[action]) / (100 N)
gv = sum_t (V_old - R)(1 - V_old²) state / T
clip(g) = g / max(1, norm(g))
W_new = project_norm_6(W_old - 30 clip(gW))
v_new = project_norm_3(v_old - .1 clip(gv))
```

N is the arm's eligible episode count; T is its eligible decision count. Retaining
more episodes changes the empirical gradient and both denominators; no compensating
rate adjustment is made. Six equal update opportunities per arm. An empty eligible
batch skips optimization and records a checkpoint with identical parameter values
and explicit skipped provenance. No replacement games, reward shaping, extra epochs,
imitation, replay buffer or shared trajectories. Learning policies are frozen
throughout each batch; updates occur only between complete audited batches.

## Eligibility and provenance

Preserve [acceptance-v1](TRAJECTORY-ELIGIBILITY.md) byte-for-byte: original frozen
observer records, exact sampled semantic probability/draw replay, pinned sealed
request/attempt/acceptance/final-commitment linkage, supported mapping and natural
outcome. Legacy unknown suffixes remain unchanged. Privileged evidence is post-match
only. No policy, value input or public memory sees it. Whole uncertain episodes,
rejected/replaced/cancelled/retried learner decisions, recovery, unsupported mappings,
caps, failures and cleanup rewards remain excluded. No prefix admission.

Both rules run on every fresh training episode. Only the assigned set enters that
arm's update. Run provenance requires this experiment, arm, training phase, original
frozen checkpoint and specification hash; selection/final/diagnostic/synthetic/other
arm input fails. No historical verification game becomes training data. The sampled
semantic ID remains the gradient variable even when its command normalizes.

## Schedule and selection

Machine specification: `configs/eligibility-comparison.json`; fresh single-use
output `runs/eligibility-comparison-1`. Four unchanged teams, gen1ou, concurrency
one, 127.0.0.1:8000. Base seed 294000; policy streams use existing
`policy_seed(cell_seed, match_index, side)`. Showdown RNG is not controlled.

- **Training 864:** 432 per arm; six batches, each 24 V2, 24 selected V5, 24
  original historical c6. The pool is identical and fixed for all batches and
  both arms. Odd batches run legacy then acceptance, even batches reverse.
  Each 24-game cell uses all six unordered pairs and all four assignment/challenger
  combinations. Cell seed = base + 100×batch + opponent index.
- **Selection 360:** separately for each arm, c0/c3/c6 each receives 60 games,
  split equally into 20 V2, 20 V5, 20 historical c6. No shared c0 selection outcomes.
  Candidate order 0,3,6; arm order reverses for c3. Opponents use schedule offsets
  0,8,20 respectively and local indices 0..19. Every included unordered pair gets a full four-game
  block. Each opponent omits one different pair (indices 5,1,4); five pairs per
  opponent, identical across candidates and arms. Across the 15 blocks, team
  appearances are 8,8,7,7 blocks for teams 0,1,2,3; this unavoidable partial coverage
  is disclosed, not claimed to be a full 24-game cell. Seed = base + 5000 + j,
  equal across candidates/arms. Select by most completions, then highest completed
  mean R, then earliest c0/c3/c6. Selection cannot update models.
- **Final 864:** 288 each for selected legacy, selected acceptance, original c0.
  Each gets two full 24-game cells versus random, MaxBasePower, V2, V5, historical
  c0 and historical c6. Rotate arm order by (repeat + opponent index) modulo three.
  Seed = base + 10000 + 100×repeat + j. Freeze selection/checkpoint hashes before
  final. V2/V5/c6 are familiar; random/MaxBasePower/c0 were reserved from new
  training and selection, not held-out teams or human generalization.

Every identity is SHA256(run.json):match. Audit uniqueness across all new phases
and named retained main/actor-step/functional records. Unique fresh private sessions
and accounts prevent old replay reuse. No final result changes settings or selection.

## Exact budgets and failure policy

| Allocation | Requested games | Seconds |
|---|---:|---:|
| Offline readiness/test reserve (charged conservatively, report actual) | 0 | 120 |
| Preflight, zero-battle operational readiness, freeze | 0 | 100 |
| Training including optimization and per-cell audits | 864 | 1250 |
| Selection including audits and selection freeze | 360 | 500 |
| Final including per-cell audits | 864 | 1250 |
| Independent eligibility/update replay, diagnostics, hashes, report | 0 | 360 |
| Mandatory cleanup and final accounting reserve | 0 | 20 |
| **Ceiling** | **2088** | **3600** |

Reserve all allocations before preflight, including final/report/cleanup. No phase
borrowing, retry, resume, extra functional game or second attempt. Planned/reserved
cell slots differ from actual per-game requests. A started/requested game consumes
its slot. An untouched phase requests zero; never-started slots are not losses.
One externally supervised worker per phase bounds blocking work; DeadlineIO checks
large hashes by chunks, subprocess waits and iteration boundaries. Duration uses
monotonic clocks; phase stop is idempotent; reports are read-only. Actual overruns
are retained. Interactive coding/document-writing latency is not experimental
compute time; offline checks are measured and charged against the 120s reserve.

Existing 300-turn/60s-game/300s-run limits remain. Require at least 90s to reserve
a cell and 66s before each game; leave six seconds within a run for cleanup. No
shared-server optimization, relaxed audits, silent retries or synthetic preloads.
Each cell uses the proven normal recording_environment / LocalServer / client
factory path, full derived-build validation, fresh requests and clean shutdown.

Caps have no reward; after successful cleanup/integrity audit, later independent
scheduled games continue. No replacements. Unexpected protocol errors/warnings,
crash/timeout/cancellation, missing/corrupt evidence, leakage, nonfinite arithmetic,
source/model changes or failed cleanup stop. Unsupported eligibility categories
stay excluded; the rule is never broadened during collection. An incomplete batch
does not update. Failure retains partial files and requested accounting.

Feasibility: the earlier actor-step 2088 games took 1048s for collection/updates
and 216s for reporting/audits. The new instrumented 24-game check took 20.313s
collection and 13.294s full reporting, including build validation. Ninety cells
at that collection rate imply about 1828s; this is a rough estimate, not a promise
for stronger opponents. Training has extra dual-eligibility work. Per-cell replay
seals hashes immediately; final reporting verifies those seals and independently
rebuilds both training rules and every update, avoiding unnecessary repeated
final-policy inference while preserving its already completed replay evidence.
No exploratory timing games or archive-wide scan is needed.

## Metrics and audit

Primary: fresh final acceptance minus legacy completed mean R. Secondary: each
selected arm minus fresh initialization. Report W/L/D, completed denominators,
caps/failures/incomplete rates and opponent breakdowns before interpretation.
Use the unchanged 1000-resample opponent-stratified four-game block bootstrap,
seeds 324000/324001/324002 for primary/acceptance-initial/legacy-initial. Resample
12 blocks per opponent with common schedule indices, not paired simulator RNG.
Withhold intervals if the requested panel is incomplete. Include [-1,+1]
unknown-outcome sensitivity bounds; never fabricate missing rewards.

One pair of trained seeds does not estimate training-seed variability. Fixed team
dependence and mismatched engine randomness limit descriptive inference. Require
a positive supported primary difference without higher incompleteness to claim
benefit here; increased retention, movement or reward alone is insufficient.

For every training cell/batch: actual requests/completions/caps/failures, eligibility
under both rules, disagreements/normalization categories, eligible steps/lengths,
included/excluded outcomes, rewards, updates/skips, gradient norms/clipping,
projections, deltas and advantage/value-error distributions. Same original batch
snapshots compare parent/child TV, directed KL, entropy, maximum probability,
greedy changes and common-recorded-draw changes. After final freeze, compare all
three final checkpoints on identical final snapshots, with generating-arm/opponent
breakdowns. These are descriptive and cannot trigger tuning.

Policies consume only frozen observer snapshots. Both players' own journals are
separate; acceptance joins occur only after their cleanup. Replay policy choices,
probabilities, legal maps, private commitment evidence and legacy labels in every
cell before use. Seal each audited cell's files. Independently reconstruct both
eligibility decisions and every batch update during reporting; verify selection,
phase disjointness, final immutability, source/model/configuration and artifact
hashes. No checkpoint compatibility exemption or historical edit.

```powershell
. .\scripts\env.ps1
.\.venv\Scripts\python.exe -B -m pytest -q tests/test_eligibility_comparison.py tests/test_trajectory_eligibility.py tests/test_actor_step.py -m 'not integration'
.\.venv\Scripts\python.exe -B -m pytest -q -m 'not integration'
.\.venv\Scripts\python.exe -B diagnostics/eligibility_compare.py --output runs/eligibility-comparison-1
# Read-only stored reports; never resumes:
.\.venv\Scripts\python.exe -B diagnostics/eligibility_compare.py --report --output runs/eligibility-comparison-1
```

No further training, tuning, follow-up, commit, push or deployment is authorized.
