# Single-use eligibility boundary functional check

Frozen before collection, 2026-09-16. This is neither training nor a strength
comparison. The authorization permits exactly one fresh attempt, at most 24
requested games and 420 seconds aggregate, concurrency one on 127.0.0.1:8000.

Machine specification: `configs/trajectory-eligibility-verification.json`.
Explicit required-input manifest: `configs/trajectory-eligibility-inputs.json`.
Fresh exclusive output: `runs/trajectory-eligibility-verification-1`.
The persistent single-use ledger reuses the reviewed instrumented-only budget
implementation, including its 66-second conservative per-game reservation guard,
idempotent phase stops and external subprocess deadline enforcement.

| Phase | Seconds | Requested games |
|---|---:|---:|
| Preflight, strict loaders, official team/rule validators, full derived build/runtime/dependency validation, zero-battle readiness and source/input freeze | 100 | 0 |
| Instrumented collection, per-game audits and server cleanup | 240 | at most 24 |
| Read-only rehash, both eligibility rules, dry-run construction, isolation and reporting | 60 | 0 |
| Mandatory process cleanup/final ledger reserve | 20 | 0 |

All allocations are reserved before preflight. No borrowing, retry, resume,
extra game, second attempt or synthetic preload is permitted. Each requested
game consumes its slot. Imports, startup, hashing, replay and audit time count.
The retained equivalent 24-game instrumented run took 44.189 seconds total
(16.520 preflight, 18.175 collection, 9.490 reporting). The new retained replay
checks and additional dry-run cost fit comfortably within the unchanged reserves;
this is feasibility evidence, not a runtime guarantee.

## Fixed schedule and identity

Agent a is unchanged original REINFORCE c0; agent b is unchanged RandomLegalAgent.
Both remain frozen. c0 SHA-256:
`f7734489bce5d74ce2dedffd8ab274a8483810a03e09b48a26ea0ebf28d44287`.
The original V4 predictor and selected V5 artifacts must pass their strict loaders,
with pinned hashes in the input manifest. No substitution or regeneration.

Reuse seed 260911 and the existing `policy_seed(seed, match, side)` convention.
The machine specification enumerates `scheduled_match(0..23, 4)`: all six unordered
pairs of ou-v1-a, ou-v1-b, ou-v2-c, ou-v2-d, with four assignment/challenger games
per pair. All battle/session identities are fresh. This does not match Showdown
RNG or make the games duplicates of retained evidence.

Gen1ou, turn cap 300, game timeout 60 seconds, no modified teams/policies/mechanics.
Engine is `.local/pokemon-showdown-acceptance-v2-r5`, pinned upstream commit
`2f5b273925862ac242b419086c1e7a8868b51da1`. Build and manifest hashes are specified
in the design and configuration. Normal `recording_environment` and client
transport only. Reject NODE_OPTIONS or scenario preload environment variables.

Before requesting a game, copy c0 and the build manifest, freeze current source,
configuration, specification and named runtime/model inputs; seal their hashes.
The source freeze covers all package modules plus the actual harness and tests.
No full historical archive scan. The separate retained comparison documents exactly
which historical inputs it hashes before/after; it collects zero games.

## Acceptance and stopping

Every requested game retains its original journals, public messages, private
request/acceptance/end records, legacy labels, warnings and resource samples.
Run the existing unchanged acceptance validator and policy replay after each game.
Unexpected warning/protocol error, nonfinite model, corrupted/gapped evidence,
source/hash mismatch, leakage or failed cleanup stops collection immediately.
An ordinary audited cap keeps its records with no reward; later independent games
may proceed if cleanup and the conservative reservation pass. Never top up.

After collection, compare `legacy-v1` with `acceptance-v1` per whole episode.
Every natural completed episode must replay and pass the new linkage/outcome
contract. At least one must construct complete dry-run Steps and a terminal target
to establish end-to-end success. Keep decision linkage, natural outcome,
technical eligibility and actual training suitability separate. All run provenance
is `diagnostic_verification`, so actual training episodes and optimizer calls are
zero. Hash c0 before/after; compare its immutable parameters. Public-memory,
actor/value/predictor and viewer outputs must be unchanged under disposable
private-evidence corruption; that corruption must invalidate the private audit.

Full scheduled acceptance requires all 24 requests, completed reporting, preserved
inputs and no blocking failure. Caps and any never-requested games remain explicit.
Zero extra eligible episodes or unobserved normalization is a valid finding, not
a reason to extend collection. Report observed categories, semantic rewrites,
counts, warnings, actual durations/overruns, resources, hashes and cleanup.
No counterfactual wins, strength gains, historical recertification or eligibility
learning comparison is claimed. No model is saved or updated.

```powershell
. .\scripts\env.ps1
.\.venv\Scripts\python.exe -B diagnostics/eligibility_verify.py --output runs/trajectory-eligibility-verification-1
```
