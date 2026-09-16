# Targeted normalization live verification — passed

2026-09-16. The single [frozen suite](ACCEPTANCE-NORMALIZATION-LAUNCH.md) completed
**12/12 instances, all passed**, with no failed or unobserved planned instance.
Six original-engine probes and six instrumented probes used ordinary poke-env
WebSocket challenge/request/choice transport after isolated deterministic setup.
No training, eligibility change, performance comparison or historical recovery ran.

## Observed coverage

Each row has two instances, original then instrumented. The instrumented subject
used rqid **2**, and its committed input was exactly at **index 3**; the other
side used rqid 3 and index 4. Commands below omit only the unique opaque attempt
token appended on the wire. Full tokens, raw request hashes, snapshots and joins
are retained in the per-instance journals and machine-readable coverage report.

| Case | Planned | Started | Passed | Failed | Unobserved | Actual subject evidence |
|---|---:|---:|---:|---:|---:|---|
| Wrap | 2 | 2 | 2 | 0 | 0 | `move:thunderbolt`, p=0.838214140560456; `/choose move 1\|2` → accepted/committed `move wrap`, `locked_move` |
| Clamp | 2 | 2 | 2 | 0 | 0 | `move:surf`, p=0.8872045937171068; `/choose move 1\|2` → `move clamp`, `locked_move` |
| fight | 2 | 2 | 2 | 0 | 0 | `move:rockslide`, p=0.9525741268224334; `/choose move 1\|2` → `move fight`, `gen1_fight` |
| Struggle | 2 | 2 | 2 | 0 | 0 | All usable PP zero; `engine:struggle`, p=1; `/choose move 1\|2` → `move struggle`, `no_enabled_moves` |
| Stale rejection | 2 | 2 | 2 | 0 | 0 | First move 1 committed as Psychic; resubmitted `/choose move 1\|2` after next request explicitly rejected; obsolete attempt has no acceptance/commit index |
| Replacement/cancellation | 2 | 2 | 2 | 0 | 0 | move 1 → move 2 → `/undo \|2` → move 1: first accepted Psychic replaced, accepted Recover cancelled, undo applied; only final Psychic committed |
| **Total** | **12** | **12** | **12** | **0** | **0** | All six controlled original/instrumented pairs passed |

Wrap, Clamp and fight establish the previously missing **sampled semantic-ID
rewrite** cases. Struggle establishes zero-PP engine interpretation, with numeric
command-text canonicalization but **no semantic-ID rewrite**. The two protocol
cases deliberately used a separate driver, with null probabilities rather than
fabricated policy samples. There were two deliberate stale submissions total,
one per engine; these are expected protocol-test inputs, not production retries.

All **16 policy decisions** across the eight policy instances reproduced their
probabilities, draws, logits, values and selected IDs from unchanged c0 and their
original frozen snapshots. On the instrumented side, **16 operations** were
linked: **12 committed, 1 rejected, 1 replaced, 1 cancelled and 1 cancellation
applied**. The latter four were never promoted to commitments. Instrumented branch
coverage across both players was locked move 3, Gen 1 fight 3 and no-enabled-moves
Struggle 1; nine remaining operations had no special normalization branch.

Acceptance, commitment and execution remain distinct. For example, the fight
case's public events announce Dragonite's Wrap, not Rhydon's submitted Rock Slide.
Exact canonical commitment is recorded before further Gen 1 queued-action
bookkeeping. No public announcement was used to infer an acceptance certificate.

## Integrity and isolation

All six instrumented audits passed the unchanged validator's exact raw-request,
snapshot, legal menu, unique attempt, room receipt, simulator request/parse,
accepted-object and final end-log index checks. There was no search ahead for a
similar command. Missing/truncated disposable evidence failed conservatively.

Own snapshots were rebuilt chronologically from that observer's messages before
later events. Actor/value/predictor/public-memory outputs reproduced unchanged
when private copies were altered. Incomplete probes admitted no memory update.
Private-request/command viewer ingress rejection passed; no viewer was launched
and no private files were published. Synthetic setup state and RNG never entered
the policy call. These tests support the inspected boundary, not a hostile-writer
security guarantee or a new privileged critic.

All paired projections matched: first requests without account names, frozen
snapshots, sampled IDs, commands, canonical commitment entries and the specified
public events. This is **controlled-case behavior agreement**, not whole-engine
equivalence, matched general battle trajectories or performance evidence.

Full post-run verification rehashed **4,362 named inputs** and the derived build.
The separate closure checked **296 pre-existing source/historical files** unchanged.
This is the documented dependency/preservation scope, not a full historical archive
scan. Historical failed attempts, unknown suffixes, exclusions, V4/V5/c0 artifacts
and V6's incomplete acceptance remain intact.

## Budgets, warnings and cleanup

Preparation: **70.010s recorded / 70.159s external**, within 120s. Exactly two
zero-battle startup probes passed, original and instrumented, in 3.947s and 3.982s
respectively; remaining time was validators, setup and integrity work. The same
byte-identical preload in a Windows path containing spaces was used by preparation
and the live instances. Six direct-engine setup checks had zero committed turns.
They were supporting evidence, not substitutes for the live results above.

| Suite phase | Allocation | Recorded seconds | Overrun |
|---|---:|---:|---:|
| Frozen preflight | 80 | 9.792 | 0 |
| Collection, including per-instance audits/cleanup | 140 | 61.412 | 0 |
| Final integrity/paired audit | 65 | 7.809 | 0 |
| Closure/accounting | 15 | 0.008 | 0 |

Suite ledger duration was **79.521s**; external process duration **79.665s**, within
300s. The difference from summed phases includes imports and orchestration.
Stopped clocks remain immutable; post-run read-only review/documentation closure
times are recorded separately without reopening ledgers. No retry, extra startup,
budget increase, phase borrowing or second suite occurred.

There were **zero unexpected wrapper warnings, blocking failures, caps, timeouts
or remaining owned processes/listeners**. Original and instrumented services stayed
on 127.0.0.1. Process creation-time checks independently confirmed cleanup after
the run. All **12 short probes ended by intentional cleanup forfeit**: zero
naturally completed games, genuine wins/draws/losses or training rewards.

Measured instance Python CPU totaled 4.328s; sampled server-process CPU totaled
30.531s. Maximum sampled single-server-process RSS was 403,263,488 bytes (384.6 MiB).
These sampled values are not whole-machine peaks or total experiment CPU. Raw
per-process samples, startup and cleanup timings are retained. The run had
414 files / 9,692,678 bytes at read-only closure.

## Commands and artifacts

Relevant offline tests: **125 passed in 10.53s**. No unrelated integration suite
was run. Commands from the project root, after loading `scripts/env.ps1`:

```powershell
.\.venv\Scripts\python.exe -B -m pytest -q tests/test_acceptance_launch.py tests/test_acceptance_scenarios_launch.py tests/test_acceptance_scenarios_replacement.py tests/test_acceptance.py tests/test_acceptance_preflight.py tests/test_adapter.py --junitxml=runs/acceptance-normalization-launch-review-20260916/focused.xml
.\.venv\Scripts\python.exe -B diagnostics/acceptance_scenarios_launch.py --prepare --output runs/acceptance-normalization-launch-preparation-1
.\.venv\Scripts\python.exe -B diagnostics/acceptance_scenarios_launch.py --output runs/acceptance-normalization-launch-1
git diff --check
```

Both launch commands exited zero and their directories are consumed. Run records:

- `runs/acceptance-normalization-launch-1/report.json`, `verification.json`,
  `case-accounting.json`, `ledger.json`, `freeze.json`, `artifact-hashes.json`.
- `instances/00-wrap-original` through `11-replace_cancel-instrumented` contain
  lifecycle/audit/server records; own request/decision and room/simulator/end logs
  remain under each instance's `privileged/` directory.
- Preparation: `runs/acceptance-normalization-launch-preparation-1`, including
  team validation, six offline setup directories, spaced preload, both readiness
  records and the fresh `offline-freeze.json`.
- Review: `runs/acceptance-normalization-launch-review-20260916/coverage.json`
  gives case-by-case probabilities, request hashes, attempt identities, accepted
  choices, commitment indices, public events, resources and complete artifact hashes.
  Test XML/consoles, before-hashes, frozen review and execution timings accompany it.

| Artifact | SHA-256 |
|---|---|
| Configuration | `cee485dd34ec1e3d0973cf43807e02e37958a095a37a224b68cdf41d1154b63e` |
| Frozen specification | `ef5a1b06d6f8749a23860e5f5a6948a480103346fd2406f41226b7f937c6f36f` |
| Harness | `4d6b39a3cca2963b23d6f3215fdd21d92f344230ede4ca2549cd33522b9c2b6d` |
| Preparation freeze | `cda6eef5b32537416db1ecde16833d4b2c4ade63025723a7620b029bf4d0e3eb` |
| Live freeze | `3991b6c07b0fcc1c38aeb68b3d004c359850da3f6f37e81459f48a6ae07056a0` |
| Consumed ledger | `a506882813031a28b6ba06402fb3e344da24bd36821dd0a87a51e4bcc1ba04bb` |
| Report | `5886bddeeda42caf28403f32ae8a5715d5ac84ef95697bca3b554f0bb2530a61` |

Pinned engine/patch/model identities are unchanged and recorded in the frozen
specification and build manifest. Generated outputs remain ignored. Tracked
production diff is empty. New source/test/config/document files are not committed.
Whitespace checks recognized Windows CRLF through command-local Git settings;
no frozen bytes were changed to satisfy those checks.

## Narrow future eligibility proposal — not implemented

**Yes: this coverage supports proposing a separately versioned rule for future
recorded trajectories**, limited to the demonstrated request-bound normalization
path. It does not make these cleanup probes or any historical episode eligible.
The prospective rule should require all of the following throughout an episode:

1. Compatible frozen policy/source hashes and reproducible sampled semantic IDs,
   probabilities, legal menus and snapshot/request mappings.
2. Complete sealed `bm-acceptance-1` evidence from a supported pinned build,
   exact request/attempt linkage, explicit acceptance and final commitment.
3. An explicitly recorded, source-supported normalization branch and accepted
   interpretation agreeing with that commitment; no gaps or conflicting evidence.
4. A naturally completed, independently verified terminal outcome. No cap,
   timeout, failed cleanup, test termination or fabricated reward.

Keep the sampled-action estimator `log pi(A_sampled | O)` under the trajectory
audit's stated assumptions. Do not silently substitute a canonical-action
probability or sum probabilities merely because normalization is many-to-one.
Rejected/replaced/cancelled policy choices, absent/conflicting evidence, unsupported
branches and unresolved episode records still fail the proposed contract.
Protocol-driver operations have no learner probability and never become training.

An implementation would need its own eligibility schema/version and regression
tests separating accepted-but-uncommitted, replaced/cancelled, malformed evidence,
verified normalization, real terminal outcomes and cleanup-only outcomes. Preserve
legacy unknown labels; new acceptance certificates are not retroactive labels.

Remaining limits are specific: one controlled instrumented instance per case;
synthetic established traps rather than naturally played lead-in turns; no live
disconnect/reconnect or recording-loss injection; no failed-replacement-parse or
invalid-menu-index transport case; and no naturally completed rewarded episode
in this suite. Offline corruption tests do not establish live recovery, which
remains unsupported. No additional infrastructure blocker appeared. No broader
benchmark or general audit is needed to interpret these results, and no follow-up
was automatically executed.
