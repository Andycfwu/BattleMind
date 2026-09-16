# Targeted normalization fixture repair and single replacement

2026-09-12. This separately authorized replacement follows the
[original failed attempt](ACCEPTANCE-NORMALIZATION-RESULTS.md). That attempt
requested **zero scenarios** because every synthetic team omitted explicit EVs.
Its specification, ledger, results and files remain unchanged. This document and
[`configs/acceptance-normalization-replacement.json`](../configs/acceptance-normalization-replacement.json)
are frozen before collection. There is one replacement, no retry or further
permission handoff after successful preflight.

The scientific contract remains the [original scenario matrix](ACCEPTANCE-NORMALIZATION-SCENARIOS.md),
[acceptance recorder](ACCEPTANCE-RECORDING.md) and
[sampled-action audit](TRAJECTORY-CONTRACT-AUDIT.md). Production policies,
instrumentation, mechanics, checkpoints, exclusions and reward rules do not change.

## Repair and validation

Every one-Pokémon synthetic team now explicitly includes
`EVs: 252 HP / 252 Atk / 252 Def / 252 SpA / 252 SpD / 252 Spe`, following
`configs/teams/ou-v1-a.txt`. Gen 1 permits this distribution. The pinned validator
rejects the earlier all-zero default at `sim/team-validator.ts:1338`.
The replacement asserts that these inserted EV lines are the **only** team-text
differences and that all non-team case settings match the original specification.
Both official and instrumented validators examine all 12 definitions, saving all
results before reporting any invalid fixture. This occurs before server startup.

The new diagnostic harness is
[`diagnostics/acceptance_scenarios_replacement.py`](../diagnostics/acceptance_scenarios_replacement.py).
The separately named `acceptance_scenario_setup_v2.cjs` remains byte-identical to
the original preload: only test state before the first request is initialized;
all request generation, choice parsing, instrumentation and resolution delegate
to the pinned engine. No production module or dependency is edited.

Two diagnostic lifecycle repairs accompany fixture validation:

- Pinned PSClient's `run_coroutine_threadsafe` returns a concurrent Future
  (`ps_client.py:105–110`). Cleanup now uses `asyncio.wrap_future`; directly awaiting
  this object raises TypeError. A regression test reproduces both paths.
- The official end log is asynchronously written after terminal messages
  (`server/room-battle.ts:891–931`). After closing both clients, a bounded two-second
  wait requires a complete JSON end record with the exact room ID before stopping
  the owned server. This is filesystem completion, not an action retry.

The preparation directory is
`runs/acceptance-normalization-replacement-preparation-1`. It retains before-hashes
and copies of original files, both-engine team validation, six offline setup
results, integrity timing and offline test outputs. `offline-freeze.json` binds
the final setup/configuration and those results by content hash; live preflight
rejects stale evidence.

The offline checker `acceptance_scenario_offline.cjs` constructs six original-engine
Battle objects with the same preload, checks real generated requests and submits
only the subject's choice for parsing. The other side never chooses: **zero turns
commit, zero terminal outcomes, zero transport coverage**. It checks hidden
continuation menus, zero PP and replacement/undo choice objects. A network-listen
guard forbids accidental server startup. Stale room-rqid rejection still requires
live transport; these offline objects do not prove it. The ordinary offline unit
suite does not rerun these setup objects or any battle/training integration suite.

## Frozen cases and assertions

Each row has two instances: original engine, then instrumented engine, in this
order. Only the first requested choice is resolved; a second request is a public
barrier. It is never used as an acceptance certificate.

| Case | Starting state / request | Sample or protocol submission | Required observed interpretation |
|---|---|---|---|
| Wrap | Dragonite Thunderbolt/Wrap, established lock; concealed two-move menu | c0 samples `move:thunderbolt`; `/choose move 1\|rqid` | `locked_move`, canonical `move wrap`; semantic-ID rewrite |
| Clamp | Cloyster Surf/Clamp, established lock; concealed two-move menu | c0 samples `move:surf`; `/choose move 1\|rqid` | `locked_move`, canonical `move clamp`; semantic-ID rewrite |
| fight | Rhydon Rock Slide/Rest trapped by Dragonite; concealed two-move menu | c0 samples `move:rockslide`; `/choose move 1\|rqid` | `gen1_fight`, canonical `move fight`; semantic-ID rewrite, execution may be prevented |
| Struggle | Alakazam Psychic/Recover, all usable PP zero; singleton engine menu | c0 samples `engine:struggle`, probability 1; `/choose move 1\|rqid` | `no_enabled_moves`, canonical `move struggle`; command-text normalization, no semantic-ID rewrite |
| Stale | Ordinary Alakazam/Chansey, initial choices followed by next requests | Separate protocol driver resends subject's old-rqid choice | Explicit rejected receipt, no obsolete dispatch/acceptance/commitment |
| Replace/cancel | Ordinary Alakazam/Chansey, other side withholds its choice | Separate driver: move 1, move 2, undo, move 1, then opponent move 1 | First accepted choice replaced, second cancelled, undo applied; only third subject choice commits |

All cases preserve seed 1 separately per c0 client and isolated engine setup seed
`[1,2,3,4]`. Setup values/RNG, accounts and protocol identities are orchestration
only. Policies and value evaluation consume unchanged immutable DecisionSnapshot
values. Protocol inputs have no invented probability and are explicitly excluded
from training. The harness has no production retry dispatcher.

Audits reproduce every policy draw/probability/choice, resolve its original command,
and reconstruct snapshots from that observer's chronological raw messages. On the
instrumented engine the unchanged validator must bind raw request, rqid, snapshot,
unique attempted send, receipt, simulator epoch, accepted object and exact final
commitment index/text. Replaced/cancelled/stale/missing/corrupted evidence cannot
become committed. Missing/truncated disposable copies must fail closed.

Original/derived comparisons cover first requests with account names removed,
frozen snapshots, sampled IDs, submitted commands, canonical input entries and
specified public switch/move/cant events on these controlled inputs. This is
neither whole-engine equivalence nor an inference from unmatched winners.
Acceptance is distinct from commitment; a committed move is distinct from a
public announcement or successful execution.

Public-memory, actor, critic and predictor replay uses own observer records only;
mutating private copies must leave those outputs unchanged. Incomplete probes
admit no memory evidence. Viewer ingress checks reject private requests/commands;
no viewer is launched or raw recording published. Recognized production warnings
remain unchanged; this separate PSClient driver captures warnings and stops on
unexpected ones rather than suppressing them.

## Allocation, integrity and feasibility

| Phase | Maximum seconds | Live instance slots |
|---|---:|---:|
| Fixture/runtime/model checks, zero-battle readiness and freeze | 80 | 0 |
| Twelve sequential instances, including per-instance audits/cleanup | 140 | 12 |
| Full post-run integrity and paired-projection audit | 65 | 0 |
| Listener checks, case accounting and closure | 15 | 0 |
| Total | **300** | **12** |

Each instance has 20 seconds including startup/audit, with four seconds protected
for cleanup. Dispatch requires 24 seconds remaining in collection. No phase borrows
another allocation. All slots are reserved initially and consumed immediately
before dispatch, including failed startups. Concurrency is one; each instance has
fresh clients and an owned server on **127.0.0.1:8000**. The turn ceiling is two.
The ledger separates planned/reserved/started, completed probes, passed assertions,
failed instances and never-started cases. Closed clocks are immutable. DeadlineIO
checks file chunks and subprocess deadlines; parent watchdogs bound each worker
and clean its process tree. Mandatory audit/cleanup allocations are protected.

No scenario runs before the full preflight passes. The unchanged readiness helper
retains its 35-second startup/cleanup reservation guard. After validating teams,
the full derived build/runtime check and operational handshake precede the full
original/wrapper inventory. This order permits readiness without weakening the
guard or skipping the inventory before scenario collection.

The fresh read-only timing check took 54.6744 seconds: 31.3096 seconds for the
4,049-file original/wrapper inventory and 23.2985 seconds for the complete derived
build. Earlier retained zero-battle startup took about four seconds. Eighty seconds
therefore provides plausible preflight room; 65 seconds covers the complete
post-run scans plus small probe records. Twelve short instances plausibly fit
140 seconds, but the reservation guard can stop earlier. No rehearsal games or
random searches are used to estimate feasibility.

Integrity frequency is explicit: the **complete current** original/wrapper and
derived build/dependency inventories are freshly verified before and after the
suite. Each instance additionally rehashes the current-run frozen executable,
configuration, relevant compiled request/choice/Gen 1/instrumentation paths, all
policy source, installed client hooks, required models, harness and setup. These
names and hashes appear in `freeze.json:critical_instance_inputs`. Repeating the
entire 54-second dependency scan for every short instance cannot fit the ceiling.
There is no cross-run cache, timestamp trust or omission of the full bracketing
checks. The exact named historical files are checked; no full archive scan occurs.

Strict unchanged loaders require c0 SHA-256
`f7734489bce5d74ce2dedffd8ab274a8483810a03e09b48a26ea0ebf28d44287`,
V4 `44a403e1771cf15f31987a08d31c7856900f04d3fc2eca2c957a23704f04a252`,
V5 `35c2071bf94364bd8812a196091ab06c0d7c1fa994a6e0a4003c23d2ac8bcd6e`.
Pinned upstream is `2f5b273925862ac242b419086c1e7a8868b51da1`, Node 24.19.0,
poke-env 0.16.1, Python 3.14.3. Derived r5 build ID is
`b2b0a1b1bdc30749a38e3c6ae3beea27ea03387d75dda0afe4e7ba7051d1b19a`;
manifest `41ec777dc02811d55c8b8c3762d24e6e5ee41c488bc3077ad3d2b1fc69d1a813`.
Original pinned-source anchors and patch identity remain in the original matrix.

The single-use output must not exist:

```powershell
. .\scripts\env.ps1
.\.venv\Scripts\python.exe -B diagnostics/acceptance_scenarios_replacement.py --output runs/acceptance-normalization-scenarios-replacement-1
```

Unexpected request/protocol errors, unobserved target conditions, failed sampling
or linkage, nonfinite values, source drift, missing evidence, cleanup failure or
deadline exhaustion stops all later instances. No repairs occur after this freeze.
An intentional forfeit ends each successful short probe solely for cleanup:
**no performance game, genuine win/draw/loss or terminal reward**. Early natural
completion is an unexpected setup failure. Failures and unobserved cases remain
visible; an ordinary move does not count as normalization coverage.

A separate result document will report actual counts, assertions, runtime,
resources, warnings, failures, hashes and cleanup. Live evidence may support only
a proposal for a separately versioned future contract, requiring reproducible
sampled-ID probabilities, exact acceptance/final commitment and a source-supported
mapping with no gaps, plus a naturally completed verified outcome for reward.
The estimator remains `log pi(sampled semantic ID | frozen observation)` when
normalization is a verified environment mapping. This suite neither changes
eligibility nor supplies qualifying rewards, recovers historical episodes,
trains, benchmarks, commits or automatically executes a follow-up.
