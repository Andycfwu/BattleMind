# Opt-in request-bound trajectory eligibility

`acceptance-v1` is an explicit alternative at `reinforce_training.trajectories`.
The default remains `legacy-v1`, with its existing exact-input/unknown-suffix
exclusions and target schema. Historical labels, models and reports are unchanged.
This implements the narrow proposal in
[ACCEPTANCE-NORMALIZATION-LAUNCH-RESULTS.md](ACCEPTANCE-NORMALIZATION-LAUNCH-RESULTS.md),
following the [trajectory audit](TRAJECTORY-CONTRACT-AUDIT.md).

## Rule and trust scope

An entire learner episode must pass all of these independent checks:

1. Strict checkpoint loader, recorded checkpoint hash, frozen own snapshots,
   original separate own journal, ordered legal menu and command mapping.
   Replay the seeded actor from the beginning of the encounter; reproduce its
   entire evaluation (probabilities, logits, value, draw, selected semantic ID).
2. Sealed `bm-acceptance-1` client/room/simulator chains from the explicitly
   supported r5 build. The exact raw request, own slot registry, unique attempt,
   successful send, parse, acceptance, and final commitment index must agree.
   Every engine input after initialization must have its exact commitment;
   every actionable learner request must have its one sampled decision.
3. No learner retries, rejection, replacement, cancellation, missing or conflicting
   evidence, reconnect/recovery, or unsupported mapping. No prefix admission.
4. Completed runner status, normal engine end type, two consistent player terminal
   events, matching room/turn/winner, and the engine's public win/tie announcement.
   Administrative inputs, cleanup forfeits, caps and other incomplete outcomes
   cannot yield a terminal target. Explicit synthetic provenance is excluded.

`bm-trajectory-eligibility-1` reports accepted/excluded status, machine reasons
and details, input paths/hashes, normalization categories, decision linkage,
natural outcome, and training suitability separately. Hashes detect accidental
corruption; these are trusted local records, not hostile-writer attestations.
Offline eligibility cannot prove an unrecorded OS/network event never occurred.
Known wrapper annotation warnings remain visible; unexpected events fail closed.

Supported mappings: exact ordinary move; exact engine action; request-position
switch (including forced `instaswitch`, checked by the existing validator);
explicit `locked_move` to Wrap, Clamp or Recharge; `gen1_fight` to fight; and
`no_enabled_moves` from the singleton `engine:struggle` menu to Struggle.
Other locked moves or unverified Struggle interpretations remain unsupported.
See [ACCEPTANCE-RECORDING.md](ACCEPTANCE-RECORDING.md) for pinned source locations.
IDs, numeric command text, canonical commitment and later execution are distinct.

The supported build is `b2b0a1b1bdc30749a38e3c6ae3beea27ea03387d75dda0afe4e7ba7051d1b19a`;
its manifest SHA-256 is `41ec777dc02811d55c8b8c3762d24e6e5ee41c488bc3077ad3d2b1fc69d1a813`.
Future instrumentation builds require explicit review/version support, not a
wildcard acceptance. Checkpoint mathematics/schema/strict compatibility remain
unchanged. Historical whole-source experiment audits still need their retained
source freeze; the new training-boundary option does not bypass those audits.

## What probability means

The optimized variable is still sampled semantic action A from pi(A | observer
snapshot). A verified state-dependent normalization can be part of the environment
transition, independent of the policy parameters conditional on state and A.
Then the score term is grad log pi(A | O), weighted by the completed outcome
(and the existing observer-only baseline). A deterministic many-to-one mapping
does not by itself require marginalizing pi. That would represent a different
recorded action variable. Acceptance alone cannot establish these assumptions,
execution, or a valid reward; the complete episode checks remain necessary.

This rule does not claim unbiased learning: state/action/length-dependent failure
and exclusion can still change the admitted population. More retained episodes
are neither improved play nor evidence that selection bias disappeared.

## Boundary and phase provenance

Only post-match code imports `trajectory_eligibility`. Private evidence enters
neither snapshots nor actor/value/predictor/public-memory/viewer code. Observation,
checkpoint, reward, optimizer and opponent-label schemas remain unchanged.

The optional API is:

```python
trajectories(run, frozen_checkpoint, phase,
             eligibility_rule="acceptance-v1",
             acceptance=AcceptanceEvidence(private_directory, build_manifest),
             dry_run=True)
```

`bm-rollout-provenance-1` records phase, purpose, checkpoint/specification hashes,
frozen-rollout flag and absence of synthetic setup before collection. Actual
training construction requires explicit `training` / `on_policy_rollout`
provenance and matching checkpoint. Missing historical provenance, evaluation,
selection and verification cannot be relabeled by the caller's phase argument.
This is dataset provenance under the local recorder trust model, not authentication.

Dry runs always emit `diagnostic_dry_run` Episodes regardless of the requested
phase. The existing optimizer rejects that phase; arrays are also read-only.
The report path has no optimizer invocation or model-saving path. Terminal targets
are separate from the original pre-decision observations. Technically valid
verification episodes may build diagnostic targets but are not training data.

```powershell
.\.venv\Scripts\python.exe -B -m battlemind.trajectory_eligibility --run RUN --checkpoint FROZEN.json --acceptance PRIVATE_DIRECTORY --build-manifest BUILD.json --output FRESH_DIRECTORY
```

The CLI is dry-run only and creates a fresh report directory. Missing evidence
never falls back to legacy; unknown rule versions raise. This task adds no option
to historical training commands and does not recover historical unknown episodes.
Retained synthetic probes validate decision linkage only and remain reward-ineligible.

Functional specification: [TRAJECTORY-ELIGIBILITY-VERIFICATION.md](TRAJECTORY-ELIGIBILITY-VERIFICATION.md).
Results: [TRAJECTORY-ELIGIBILITY-RESULTS.md](TRAJECTORY-ELIGIBILITY-RESULTS.md).
