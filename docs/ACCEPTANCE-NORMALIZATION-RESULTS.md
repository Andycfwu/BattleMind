# Targeted normalization suite — stopped before collection

2026-09-12. **No targeted live coverage was obtained.** The single execution of
[the frozen scenario specification](ACCEPTANCE-NORMALIZATION-SCENARIOS.md) stopped
at official team validation. **12 instances planned/reserved, zero requested,
zero executed, 12 never started.** No server was launched, no new request/attempt/
acceptance/commitment trace was collected, and no retry was performed.

The fixtures I authored omitted explicit EVs. The pinned official validator
rejected all 12 imported subject/opponent team definitions as having exactly zero
EVs. For example: `Dragonite has exactly 0 EVs - did you forget to EV it?`
This is a **scenario-authoring error**, not an acceptance-recorder or transport
failure. The frozen fixtures were not silently corrected and re-executed.

The original command's `preflight-console.txt` records
`ValueError: Illegal synthetic fixture team`. A separately saved, read-only
TeamValidator diagnostic identifies the individual errors in
`runs/acceptance-normalization-preparation-20260912/legality-failure.json`.
That diagnostic took **0.4592s**, constructed no Battle, started no server and
consumed no scenario slot. It did not restart preflight. Its results are not
integration evidence.

## Case-by-case coverage

| Frozen target | Planned instances | Requested / executed | Actual command / accepted action | Status |
|---|---:|---:|---|---|
| Wrap: sampled Thunderbolt interpreted as Wrap | 2 | 0 / 0 | Unavailable | Unverified |
| Clamp: sampled Surf interpreted as Clamp | 2 | 0 / 0 | Unavailable | Unverified |
| fight: sampled Rock Slide interpreted as fight | 2 | 0 / 0 | Unavailable | Unverified |
| Struggle from exhausted usable PP | 2 | 0 / 0 | Unavailable | Unverified |
| Stale submission explicitly rejected | 2 | 0 / 0 | Unavailable | Unverified |
| Accepted choice replaced, cancelled, then another choice committed | 2 | 0 / 0 | Unavailable | Unverified |

There were **zero** observed semantic-ID rewrites, normalization branches, live
sampling reproductions, deliberate invalid submissions, short probes, naturally
completed battles, cleanup forfeits or training rewards. This means **not observed**,
not evidence that the mechanisms cannot work. Original/instrumented controlled
projection equivalence and live corruption/isolation tests did not run.

Historical coverage remains exactly as reported in
[ACCEPTANCE-INSTRUMENTED-ONLY-RESULTS.md](ACCEPTANCE-INSTRUMENTED-ONLY-RESULTS.md):
24 completed games, 1,697 verified decision links, one Wrap continuation, no
semantic-ID rewrite; Clamp continuation and Struggle remain unverified. The new
synthetic unit fixtures do not fill those gaps or recover historical exclusions.

## Checks, timing and integrity

- **96 focused offline tests passed in 2.32s.** These covered the new ledger,
  immutable/legal snapshot handling, retained c0 sampling on explicitly synthetic
  menus, request recording, protocol-input separation and existing boundary checks.
- **396 offline tests passed in 12.62s; 14 integration tests deselected.** Zero
  test-suite games or training runs. Some focused tests also occur in this suite;
  the counts are not additive unique tests.
- The test-only Node preload passed syntax and import checks. Import constructed
  no battle and did not verify its live setup behavior. Existing production
  policies, features, sampling, instrumentation and dependencies were not edited.
- The harness reached team validation after its runtime/build and strict c0/V4/V5
  loader calls returned. The initial c0 copy has its original hash. The source/input
  freeze stage was **not completed**: `freeze.json`, `required-inputs.json` and
  full post-collection verification do not exist. The document/configuration were
  copied before the failed check; preparation source hashes remain unchanged.
- Preflight: **57.8293s / 60s**, stopped with zero timing overrun. Collection was
  untouched. The ledger's 0.0007s audit phase performed no detailed audit because
  the freeze was absent; `verification=null` in the report correctly indicates
  unavailable evidence. Cleanup/final check: **0.0016s**. Ledger total **58.2692s**;
  external command duration **58.4050s**. No allocation was increased or borrowed.
- The stopped worker PID **14088** was reaped. Its worker record lists no remaining
  owned PID. Port 8000 had no listener at closure or the later bounded read-only
  check. No battle server needed termination. Engine overhead and peak CPU/RSS
  measurements are **unavailable**, not inferred from this preflight duration.
- One experiment-level preflight failure; no requested battle/scenario outcome
  failures, caps or timeouts. Unrequested planned slots are not losses or missing
  battle records. No policy, eligibility, historical classification, checkpoint,
  learner, viewer default or scientific result was changed.

The intended future harness uses ordinary PSClient transport and production
snapshot/resolution/recording components; its unexecuted path is not claimed to be
verified. Review also identifies two practical limitations for a future repair:
team legality should be established **offline before freezing the live suite**,
and preflight should retain the full validator result before raising. This run
spent most of its preflight allocation before discovering the fixture error;
per-operation timing was not retained, so that cost cannot be attributed precisely.

## Artifacts and commands

Consumed attempt: `runs/acceptance-normalization-scenarios-1/` contains immutable
`ledger.json`, `report.json`, `preflight-console.txt`, `preflight-worker.json`,
copied specifications and `inputs/c0.json`. No `instances/` directory was created.

Preparation and read-only closure:
`runs/acceptance-normalization-preparation-20260912/` contains the two test consoles
and JUnit files, `review.json`, `execution-console.txt`, external `execution.json`,
`legality-failure.json`, `coverage.json` and `closure.json`. The closure records
every attempt-file hash, unchanged new-source hashes and selected historical model/
ledger/build hashes. It does **not** claim a full historical archive recheck.

| Artifact | SHA-256 |
|---|---|
| Frozen scenario configuration | `54398ac255c0cb233e6d63d511cae30f187724978a76d8d24cdb66057768ab98` |
| Frozen specification document | `f95a6d910c66ef88f7100f2587af254ab7f683f7afdc7065497258c09f426b41` |
| Scenario harness | `caaf940930f560b5657f97dfed4870fe98a57ec3a029446718a81d124a4b124b` |
| Test-only setup preload | `8e1d99c887c9ec7e1de1a2395df8d5aabe118f637018a062dbbe1c5a3d6af168` |
| Consumed ledger | `2e8de551eb42f3846f5435aaa2f5e8f48d03796a96a50659b36e440c4aaaad54` |
| Failed report | `9be4366c4076bd5912908260b4b167be9737ad6c17c7ba38df459b4d9a3358bb` |

The c0/V4/V5 hashes remain `f7734489…d44287`, `44a403e1…4a252`, and
`35c2071b…8bcd6e` respectively; full values are in the specification and closure.
The r5 build manifest remains `41ec777d…d1a813`. The three selected historical
verification ledgers also retain their previously recorded hashes.

Actual primary commands, from the project root:

```powershell
. .\scripts\env.ps1
node --check diagnostics/acceptance_scenario_setup.cjs
.\.venv\Scripts\python.exe -B -m pytest -q tests/test_acceptance_scenarios.py tests/test_acceptance.py tests/test_acceptance_preflight.py tests/test_adapter.py --junitxml=runs/acceptance-normalization-preparation-20260912/focused-junit.xml
.\.venv\Scripts\python.exe -B -m pytest -q -m 'not integration' --junitxml=runs/acceptance-normalization-preparation-20260912/offline-junit.xml
.\.venv\Scripts\python.exe -B diagnostics/acceptance_scenarios.py --output runs/acceptance-normalization-scenarios-1
git diff --check
```

The live-suite command was invoked **once**, exited 1, and must not be resumed or
repeated under the consumed specification. The preparation console records its
actual output. Git HEAD at review was `121d284ac92b9ead4c52c056245024094c33fcb4`;
tracked diff was empty. Added files are only this isolated harness/setup,
configuration, offline tests and the new specification/result documents. Generated
evidence remains ignored. No commit, push or deployment occurred.

## Contract decision

**No new evidence supports narrowing eligibility in this task. Preserve the current
exclusions.** The earlier sampled-semantic-action estimator analysis remains valid,
but this attempt supplies no live acceptance certificate for any missing case.
Do not substitute synthetic probabilities, canonical text or a cleanup end for
request-bound commitment and a genuine terminal reward.

The one warranted next action is a **separately scoped fixture/preflight repair**:
add explicit appropriate Gen 1 EV definitions, validate every fixture offline using
the pinned official engine, retain validation failures, and review timing before
authorizing a fresh targeted suite. No such correction or rerun was performed here.
Any later eligibility proposal still needs the complete frozen-sampling,
request/attempt/acceptance/final-commitment and natural-outcome contract from the
specification, with unresolved, stale, replaced/cancelled and incomplete episodes
remaining ineligible. Historical unknowns and V6's incomplete acceptance stand.
