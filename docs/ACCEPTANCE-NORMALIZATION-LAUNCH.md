# Targeted normalization suite using the repaired Windows launcher

Frozen 2026-09-16 after successful fresh preparation. This is the single newly
authorized suite, not a resume of either consumed attempt. Read the
[launcher repair](ACCEPTANCE-LAUNCH-REPAIR.md),
[previous specification](ACCEPTANCE-NORMALIZATION-REPLACEMENT.md),
[previous failure](ACCEPTANCE-NORMALIZATION-REPLACEMENT-RESULTS.md),
[recording contract](ACCEPTANCE-RECORDING.md) and
[estimator audit](TRAJECTORY-CONTRACT-AUDIT.md).

Authoritative configuration: `configs/acceptance-normalization-launch.json`
(`bm-normalization-spec-3`). Harness: `diagnostics/acceptance_scenarios_launch.py`.
Only new diagnostic/configuration/test/document files are added. Existing repaired
launcher, policies, instrumentation, fixtures, mechanics, models and eligibility
stay unchanged. Source and configuration are rehashed and copied before collection.

## Preparation already completed

Fresh preparation `runs/acceptance-normalization-launch-preparation-1` passed in
**70.010 seconds / 120 seconds**, with exactly **two** zero-battle startups:
original then instrumented. Both returned the normal challstr handshake, bound to
127.0.0.1, and left no owned processes/listeners. No scenario slots were requested.
The prep ledger is single-use and stopped; it is not reopened during the suite.

All twelve explicit-EV team definitions passed both pinned validators. Six fresh
original-engine setup/parse checks passed, including zero usable PP, concealed
continuation menus and replace/undo before the other side chooses. These direct
engine checks have **zero committed turns, terminal outcomes or transport claims**.
The unchanged `acceptance_scenario_offline.cjs` blocks network listening.

Both servers used the repaired `scenario_environment` / `scenario_readiness`
path with the actual unchanged preload copied to
`runs/acceptance-normalization-launch-preparation-1/preload with spaces/scenario setup.cjs`.
That exact spaced path is also used by live instances. Node's require-cache marker
proves loading; no setup-output file appeared, so no Battle was instantiated during
startup checks. Both environments preserve the normal LocalServer entry point,
cwd and descendant inheritance. Only fresh session/output paths differ per instance.

The full named original/wrapper runtime inventory and instrumented build/patch
passed fresh checks, as did strict c0/V4/V5 loaders. No archive-wide scan ran.
Preparation captures all new source/configuration/setup/result hashes in
`offline-freeze.json`; stale or partial preparation must fail live preflight.
The live phase performs fresh full dependency/hash checks without extra readiness
server startups. Both-engine preparation cannot be replaced by an old cached result.

Relevant offline checks: **125 passed in 10.53s**; no server/battle integrations.
Output is `runs/acceptance-normalization-launch-review-20260916/focused.xml` and
`focused.txt`. Tests include actual Windows Node preload loading from spaced paths,
omitted/later-invalid EV fixtures, immutable legal snapshots, recording/sampling,
deadlines, no retry, partial/stale preparation and conservative corruption handling.

## Cases, unchanged from the repaired fixture plan

Each case runs original then instrumented, with a fresh owned server and two fresh
clients. Policies sample from actual request-backed frozen DecisionSnapshot values
using unchanged c0 and seed 1 separately per client. The setup seed `[1,2,3,4]` and
synthetic volatile/PP state exist only inside the isolated engine, never features.

| Case | Starting conditions and actual request required | Subject choice / required interpretation |
|---|---|---|
| Wrap | Dragonite Thunderbolt/Wrap versus Chansey Rest; established Wrap lock; two-move `maybeLocked` menu | Sample `move:thunderbolt`; numeric `move 1` accepted/committed as `move wrap`, branch `locked_move`; semantic-ID rewrite |
| Clamp | Cloyster Surf/Clamp versus Chansey Rest; established Clamp lock; two-move `maybeLocked` menu | Sample `move:surf`; `move 1` becomes `move clamp`, `locked_move`; semantic-ID rewrite |
| fight | Rhydon Rock Slide/Rest trapped by Dragonite Wrap; concealed two-move menu | Sample `move:rockslide`; `move 1` becomes `move fight`, `gen1_fight`; semantic-ID rewrite, not proof of execution |
| Struggle | Alakazam Psychic/Recover versus Chansey Rest; every usable PP zero; singleton engine menu | Sample `engine:struggle`, probability 1; numeric `move 1` becomes `move struggle`, `no_enabled_moves`; no semantic-ID rewrite |
| Stale | Ordinary Alakazam/Chansey; initial choices commit and next requests arrive | Separate protocol driver resends subject's old-rqid move 1; explicit rejection, no obsolete dispatch or commitment |
| Replace/cancel | Ordinary Alakazam/Chansey; other player withholds choice | Protocol driver sends move 1, move 2, undo, move 1; then other move 1. First choice replaced, second cancelled, undo applied, only third subject choice commits |

All teams retain explicit project-convention 252 EVs in every stat. The original
test preload initializes state only before the first official request; it never
changes choice parsing, acceptance instrumentation or mechanics. Source-backed
anchors remain `sim/side.ts:675–709,1142–1200`, `sim/battle.ts:2964–3054`,
`server/room-battle.ts:617–659,785–808`, Gen 1 `conditions.ts:192–275` and
`sim/pokemon.ts:955–969,1090–1134`. Installed poke-env 0.16.1 PSClient framing,
serialized callbacks, sends and cleanup were inspected. Stock Player retries are
not used by this separate driver.

Protocol inputs are marked `protocol_test_input`, with no fabricated sampling
probability. Replacement spacing is only transport spacing, never acceptance proof.
The next public request is a synchronization barrier, not an acknowledgment.

## Allocation and execution

| Phase | Seconds | Live slots |
|---|---:|---:|
| Frozen preflight / fresh integrity checks | 80 | 0 |
| Sequential collection, per-instance audits and cleanup | 140 | 12 |
| Full post-run hash / paired-projection audit | 65 | 0 |
| Final listener checks and accounting | 15 | 0 |
| Total | **300** | **12** |

Concurrency one, 127.0.0.1:8000 only. Each instance has 20 seconds with the last
four protected for cleanup; dispatch requires 24 seconds remaining in collection.
Maximum turn two; no second-turn choice. All slots are reserved before preflight
and consumed immediately before dispatch, even on startup failure. There is no
retry, reordering, borrowing, rare-event search, second suite or extra readiness
probe. Fresh exclusive output: `runs/acceptance-normalization-launch-1`.

Monotonic DeadlineIO checks and parent process watchdogs cover operations and
subprocesses. Closed phase clocks cannot resume. Preparation consumed 70 seconds,
including its two startups and setup checks; full scans therefore plausibly fit
the 80-second no-startup preflight. The earlier post-run scans took seven seconds;
65 seconds remains reserved conservatively. Twelve short one-turn probes are
bounded by 140 seconds; feasibility is not a guarantee of full completion.

Full original/wrapper and derived build inventories bracket the suite. Every
instance freshly rehashes frozen request-path engine files, all policy source,
models, harness, preload and launch/readiness helpers, and verifies runtime pins.
The exact inventory appears in `required-inputs.json` and
`freeze.json:critical_instance_inputs`. There is no timestamp-only trust or
historical archive scan. Original attempts and pre-existing source are checked
against the review's before-hashes.

```powershell
. .\scripts\env.ps1
.\.venv\Scripts\python.exe -B diagnostics/acceptance_scenarios_launch.py --prepare --output runs/acceptance-normalization-launch-preparation-1
# Already consumed; do not repeat.
.\.venv\Scripts\python.exe -B diagnostics/acceptance_scenarios_launch.py --output runs/acceptance-normalization-launch-1
# Execute once after this document is frozen.
```

## Evidence requirements and stop rules

Unchanged production snapshot/resolution/recording code connects each original raw
request/hash/rqid to its frozen observation, ordered menu, sampled ID/probability/
draw, resolved command and unique attempt. Post-close validation joins exact room
receipt, simulator epoch/parse, acceptance, replacement/cancellation and final
commitment input index/text. No ahead-search or inference from silence is allowed.
Original-engine runs cannot produce instrumented acceptance certificates.

Every policy choice is reproduced from c0 and its own recorded snapshot. Each
snapshot is reconstructed at the original chronological request boundary using
only that observer's messages. Disposable missing/corrupt evidence must fail closed.
Private-copy changes must not affect actor/value/predictor/public-memory outputs;
incomplete probes update no memory. Viewer ingress must reject private requests
and commands; no viewer starts or serves these private files.

Paired checks compare first requests without account names, frozen snapshots,
sampled IDs, command text, canonical inputs and selected public events. This is a
narrow controlled-input check, not whole-engine equivalence or matched outcomes.
Commitment and public execution are separate. Rejected, replaced, cancelled,
missing, conflicting and unobserved evidence cannot be promoted to commitment.

Any blocking protocol/integrity/numerical/cleanup failure, missed required target
or deadline exhaustion stops all later slots. Warnings and errors are retained;
only the deliberately stale rejection is expected in its protocol case. No fixture,
assertion, policy or instrumentation changes occur after collection starts.
Intentional forfeit is cleanup only, with no genuine outcome or training reward.
An unexpected natural terminal is a setup failure. Unsupported cases remain
unverified even if an ordinary move completes.

Pinned identities remain upstream `2f5b273925862ac242b419086c1e7a8868b51da1`,
Node 24.19.0, Python 3.14.3, poke-env 0.16.1; r5 build
`b2b0a1b1bdc30749a38e3c6ae3beea27ea03387d75dda0afe4e7ba7051d1b19a`,
manifest `41ec777dc02811d55c8b8c3762d24e6e5ee41c488bc3077ad3d2b1fc69d1a813`.
c0 SHA-256 is `f7734489bce5d74ce2dedffd8ab274a8483810a03e09b48a26ea0ebf28d44287`;
V4 `44a403e1771cf15f31987a08d31c7856900f04d3fc2eca2c957a23704f04a252`;
V5 `35c2071bf94364bd8812a196091ab06c0d7c1fa994a6e0a4003c23d2ac8bcd6e`.

Results may support a proposal for a separately versioned future recorded-episode
contract: reproducible sampled-ID probabilities, exact acceptance/final commitment,
source-supported mapping without gaps and naturally completed verified reward.
The estimator stays `log pi(sampled semantic ID | observation)` under the audit's
assumptions; normalization does not automatically require marginalization.
No rule is implemented here, no old exclusion recovered and no learning performed.
If a substantial infrastructure blocker appears, retain it and assess a specific
repair's value; do not automatically launch another suite or build a framework.
