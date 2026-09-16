# Targeted acceptance normalization — predeclared specification

2026-09-12. This is a single authorized synthetic integration suite, following
[the trajectory contract audit](TRAJECTORY-CONTRACT-AUDIT.md),
[recording design](ACCEPTANCE-RECORDING.md), and
[24-game instrumented verification](ACCEPTANCE-INSTRUMENTED-ONLY-RESULTS.md).
The latter verified 1,697 decision links, including one Wrap continuation but no
semantic-ID rewrite. Its consumed games and all earlier failures/unknowns remain
unchanged. This suite tests transport semantics, not battle strength or training
eligibility. No historical episode is recovered.

The authoritative configuration is
[`configs/acceptance-normalization-scenarios.json`](../configs/acceptance-normalization-scenarios.json).
The harness copies and hashes this document, configuration, source, required
checkpoint and engine identities **before any scenario**. Results are separate.

## Allocation and stop rules

| Phase | Maximum seconds | Scenario slots |
|---|---:|---:|
| Input/runtime/model/team checks and source freeze | 60 | 0 |
| Six cases, each original then instrumented, including startup and per-case audit | 200 | 12 |
| Preservation, paired projection checks, aggregate audit/report | 25 | 0 |
| Owned-process/listener checks and final accounting | 15 | 0 |
| Total | **300** | **12** |

All slots are reserved before preflight. A slot is consumed immediately before
dispatching its instance worker, including failed setup/startup. Each instance has
16 seconds including its audit, with its last four seconds reserved for cleanup;
dispatch also requires four further seconds remaining in the collection phase.
There is no retry, resume, reordering, borrowing, rare-event search, extra probe or
general benchmark. Fresh exclusive directory:
`runs/acceptance-normalization-scenarios-1`. Ledger `bm-normalization-ledger-1`
separates planned/reserved/requested/finished/never-started instances. Closed phase
durations do not grow. Monotonic deadlines and external worker process-tree
watchdogs bound hashing, subprocesses, clients, startup, auditing and cleanup.

Every instance has a fresh server and two clients, **concurrency one**, port 8000
bound to **127.0.0.1**. A first-request/next-request probe has a maximum turn of two.
No second-turn policy choice is sent. After the relevant public barrier, the test
sends an intentional forfeit, waits for terminal/end recording, closes both
clients, seals journals and shuts down its owned server. That end is cleanup:
**zero naturally completed battles, zero performance outcomes, zero rewards**.
An early natural terminal is an unexpected setup failure, not success.

Missing target observations, failed assertions, unexpected warnings/protocol
errors, nonfinite probabilities, invalid/unsealed evidence, request gaps, failed
cleanup or a deadline stop all later slots. Deliberate stale rejection is expected
only in its declared protocol test. A public next request is a synchronization
barrier, **never proof of acceptance**. The post-close validator uses explicit
recording and the exact official end-log index, without searching forward.

Feasibility uses retained timings only: the previous instrumented run spent 16.52s
on preflight and 9.49s on reporting; zero-battle server startup took 3.78s. Twelve
fresh startups plus one-turn probes and small audits plausibly fit 200s, without
assuming they must. No timing-rehearsal games are authorized or run.

## Deterministic setup and real transport

The unmodified official test helpers (`test/common.js:97–111`) use fixed simulator
seeds; Gen 1 trapping tests inspect/control volatile state
(`test/sim/misc/trapmoves.js:294–309,365–373`). The narrowly isolated
[`acceptance_scenario_setup.cjs`](../diagnostics/acceptance_scenario_setup.cjs)
preload initializes one battle immediately before its **first** official
`Battle.makeRequest('move')`. It then always delegates to the original method.
It neither replaces choice/transport/commit methods nor alters their semantics.
No existing dependency file is edited, no admin permission is granted, and no
private setup text is broadcast using `/evalbattle`.

Setup uses the official `resetRNG([1,2,3,4])` and `addVolatile` mechanisms. For a
continuation it sets the established lock to total duration five, remaining three,
damage one, correct previously selected move/slot, then runs the engine's ordinary
DisableMove event to produce concealment. This is a synthetic state insertion,
**not evidence that the earlier trapping turns occurred**. Struggle setup sets
every active move slot's PP to zero. The engine itself generates menus, parses
choices, normalizes them and resolves the next turn. Synthetic one-Pokémon teams
are validated by both pinned engines as Gen 1 OU legal. They do not expand the
training/performance pool.

`ProbeClient` uses installed **poke-env 0.16.1 PSClient**, its real WebSocket framing,
ordinary challenge/accept flow and ordered battle-message lock. It deliberately
does not instantiate the stock Player retry dispatcher. The unchanged production
`PublicTracker`/`snapshot_request` build a frozen snapshot immediately on receipt;
`resolve_action` maps the sampled legal ID to that request's command. The original
**REINFORCE c0**, seeded with **1 separately for each client**, supplies genuine
action probabilities, draw, logits, observer-only value and chosen ID in the four
policy cases. No new policy, weights, optimizer or feature representation is added.
The raw request, setup, PRNG and account routing remain outside that policy call.

The opt-in `ClientRecorder` adds the existing attempt token, and the **unchanged**
PSClient `send_message` sends it. Original-engine instances ignore the extra field
as the official parser already does; they cannot provide instrumented acceptance
certificates. Instrumented instances use the unchanged r5 recorder, through the
normal room → simulator stream → parse → acceptance → all-choices commit path.
Both clients have separate live journals. Only after cleanup are they joined with
private engine evidence. No simulator methods are directly invoked for choosing,
accepting or committing a transport assertion.

## Scenario matrix

Each row has exactly **two instances**, original then instrumented. Other player's
choice is held while replacement/cancellation inputs are submitted. Engine `rqid`
is a room counter (different sides need not share its value); commands always use
the captured player's actual request. Policy cases each sample one action per side.

| Case / starting state | Expected subject request and sampled ID | Wire command before opaque token | Acceptance / commitment assertions |
|---|---|---|---|
| Wrap: Dragonite Thunderbolt/Wrap, established Wrap lock against Chansey Rest | Two ordinary moves, `maybeLocked`; c0 samples `move:thunderbolt` | `/choose move 1\|<rqid>` | `locked_move`, accepted **move wrap**, exact same attempt/actions at commit input index; semantic rewrite Thunderbolt→Wrap |
| Clamp: Cloyster Surf/Clamp, established Clamp lock against Chansey Rest | Two ordinary moves, `maybeLocked`; c0 samples `move:surf` | `/choose move 1\|<rqid>` | `locked_move`, accepted **move clamp**, exact commit; semantic rewrite Surf→Clamp |
| fight: Rhydon Rock Slide/Rest is partially trapped by Dragonite Wrap, concealed `maybeLocked` | Ordinary move menu, c0 samples `move:rockslide` | `/choose move 1\|<rqid>` | `gen1_fight`, accepted **move fight**, exact commit; semantic rewrite Rock Slide→fight; execution may be prevented |
| Struggle: Alakazam Psychic/Recover, all usable PP exhausted; Chansey Rest | Singleton **Struggle** engine menu; c0 samples `engine:struggle`, probability 1 | `/choose move 1\|<rqid>` | `no_enabled_moves`, accepted **move struggle**, exact commit; **no semantic rewrite**, although numeric command text is canonicalized |
| Stale/rejected: Alakazam Psychic/Recover versus Chansey Rest | **Protocol driver**, no policy sample; submit move 1 on both sides, wait for their next requests, deliberately resubmit the subject's earlier command | `/choose move 1\|<old-rqid>` | Exact old attempt receipt with current rqid different; explicit room rejection, no dispatch/accept/commit of obsolete attempt; first pair of choices remain committed |
| Replace/cancel: same ordinary teams, opponent withholds choice | **Protocol driver** submits subject move 1 → move 2 → undo → move 1 before opponent move 1 | Each choose uses current rqid; undo is `/undo \|<rqid>` | First accepted object **replaced**, second **cancelled**, undo `cancellation_applied`; only third subject choice and opponent choice committed |

Protocol-test rows carry `record_kind=protocol_test_input` and
`excluded_from_training=true`; their probability is **null**, never fabricated.
The legal-menu checker still checks their chosen IDs. A stale command deliberately
uses an older recorded legal menu. Replacement/undo have 50ms transport-spacing
pauses; those pauses are not acceptance evidence. No invalid menu index or hidden
retry is disguised as a policy decision. Invalid-index rejection and forbidden
undo while concealed remain outside this suite unless encountered as a failure.

The source-backed difference is recorded at three levels: **sampled semantic ID**,
**numeric submitted command text**, and **accepted normalized action structure**.
Struggle does not count as an ID rewrite merely because `move 1` becomes a name.
The canonical `fight` input is recorded before Gen 1 `commitChoices` changes queued
move bookkeeping. Commitment and a public announcement/prevention remain separate.

## Source anchors, evidence and acceptance

Pinned upstream commit `2f5b273925862ac242b419086c1e7a8868b51da1`, Node 24.19.0,
Python 3.14.3, poke-env 0.16.1. Relevant unchanged official source:

- `sim/pokemon.ts:955–969,1090–1134`: semi-lock concealment, Fight/Struggle menus.
- `data/mods/gen1/conditions.ts:192–275`: lock state, damage, duration, maybeLocked.
- `sim/side.ts:552–599,675–710,1142–1200`: numeric menu validation, branches,
  canonical accepted choice, queued Gen 1 bookkeeping, replacement.
- `sim/battle.ts:1377–1408,2964–3054`: request construction, parse, commit and undo.
- `server/room-battle.ts:617–659,785–808`: rqid gates, undo, request counter.
- `sim/battle-stream.ts:75–108`: official streamed input dispatch.
- Installed `ps_client/ps_client.py:155–186,256–294,307–326`: serialized own battle
  messages, local authentication bypass, actual WebSocket sends.
- Installed `player/player.py:295–432`: stock request/error retry behavior inspected
  and deliberately not invoked by the separate protocol driver.

Retained mismatch reference `runs/trajectory-contract-audit-20260910/examples.json`
includes the unknown Cloyster Blizzard→candidate Clamp case at
`m11:a:r55`, snapshot `aba6d0f2c3f61f84e4d468d7319ed61323587fbcfaa2ffe265cf54050fea0536`.
It motivates the state shape, not a new historical classification. Existing
`tests/acceptance_engine.cjs` compared original/derived methods on stubs; those are
offline evidence and are not counted as transport coverage here.

Required inputs are freshly verified through the existing strict loaders:

| Artifact | SHA-256 / identity |
|---|---|
| `runs/reinforce-main/checkpoints/c0.json` | `f7734489bce5d74ce2dedffd8ab274a8483810a03e09b48a26ea0ebf28d44287` |
| `models/v4-supervised.json` (isolation audit) | `44a403e1771cf15f31987a08d31c7856900f04d3fc2eca2c957a23704f04a252` |
| `runs/v5-acceptance/selected.json` (strict compatibility/isolation dependency) | `35c2071bf94364bd8812a196091ab06c0d7c1fa994a6e0a4003c23d2ac8bcd6e` |
| `.local/pokemon-showdown-acceptance-v2-r5/acceptance-build.json` | `41ec777dc02811d55c8b8c3762d24e6e5ee41c488bc3077ad3d2b1fc69d1a813` |
| Derived build ID | `b2b0a1b1bdc30749a38e3c6ae3beea27ea03387d75dda0afe4e7ba7051d1b19a` |
| Unchanged instrumentation patch | `84c4c66dfdf4a165b8e17f54c5b32a455a5715a8b7daaae02bb7a3d1c40214d3` |

`required-inputs.json` explicitly enumerates every checked file: full named
original/wrapper runtime inventory, full derived build/dependency verification,
source, harness/setup, configuration, fixture definitions, schemas/models and named
historical references. Source copies and hashes are frozen; the same named inputs
and derived build are rechecked after collection. No historical archive scan runs.

Per-instance assertions require sealed separate own-client, room and simulator
streams; original engine assertions have **no** new acceptance claim. Instrumented
validation binds raw request/hash/rqid, snapshot/menu, scalar and vector probability,
draw, sampled ID, resolved command, send result, room receipt, simulator epoch,
parse result, normalization branch, accepted object and exact commitment index/text.
Every policy probability/draw is reproduced from unchanged c0 and the original
snapshot. Each snapshot is independently reconstructed in chronological order from
that observer's own raw messages, before any later request/event is read.

Disposable missing/truncated/corrupted evidence must fail the unchanged validator.
Replaying observer-only actor/value/predictor/public-memory outputs after corrupting
private copies must be identical. Short probes are explicitly incomplete for public
memory: **no memory evidence update**. No viewer starts or serves these files; its
unchanged private-request rejection and public-input allowlist are checked. Raw
player-channel messages are not mislabeled spectator recordings.

Controlled original/instrumented projections compare sampled IDs, actual commands,
canonical commitment entries and listed public switch/move/cant events. This is a
narrow deterministic-input behavior check, **not whole-engine equivalence**, an
unmatched outcome comparison, or a performance metric. Setup randomness is confined
to the isolated simulator and is absent from snapshots/critic/memory.

## Execution and future contract boundary

Run offline harness/recording/snapshot tests first; no historical training or battle
integration suite. Then execute exactly once:

```powershell
. .\scripts\env.ps1
.\.venv\Scripts\python.exe -B diagnostics/acceptance_scenarios.py --output runs/acceptance-normalization-scenarios-1
```

A separate result document will report actual counts, observations, failed/unseen
cases, exact hashes, warnings, runtime, resources and cleanup. All output remains
ignored and excluded from learning/performance evidence. No source/eligibility
changes occur during collection; a failed case is retained, not repaired and retried.

Only if new live evidence supports it may the result **propose** a future versioned
episode contract: reproducible frozen-policy sampled-ID probabilities, exact
request/attempt linkage, explicit final acceptance/commitment, source-supported
normalization, no unresolved gaps/conflicts, and a naturally completed verified
terminal outcome. The gradient remains `log π(A_sampled | O)` when the supported
normalization is part of the environment; it is not automatically a marginalized
probability of a canonical command. Rejected, replaced/cancelled, stale, missing,
corrupted, unsupported or incomplete trajectories remain ineligible. This suite
does not implement that proposal or supply qualifying terminal rewards.
