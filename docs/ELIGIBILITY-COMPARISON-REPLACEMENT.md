# Eligibility comparison replacement — prepared, not executed

2026-09-17. This prepares one future replacement of the
[failed zero-game attempt](ELIGIBILITY-COMPARISON-RESULTS.md). The current request
authorizes **offline startup repair only**. This specification is not authorization
to collect games. No replacement directory, ledger or source freeze has been
created. A separate request is required to execute the command below.

## Design preserved

The [original frozen scientific specification](ELIGIBILITY-COMPARISON.md) is
incorporated without scientific changes. The new machine specification is
`configs/eligibility-comparison-replacement.json`. Its only differences from
`configs/eligibility-comparison.json` are `document` and the `replacement_of`
provenance record. The previous specification/results and consumed ledger remain
unchanged. In particular:

- Original initialization `f7734489bce5d74ce2dedffd8ab274a8483810a03e09b48a26ea0ebf28d44287`;
  unchanged V4/V5/historical-c6 identities, architecture, features and temperature.
- Legacy-v1 versus acceptance-v1; same instrumented r5 engine and evidence types.
  Original 1× actor step (30), value step .1, norm clipping/projection, gradient
  denominators and terminal +1/0/−1 reward remain unchanged. No shaping or learning
  rate adjustment for additional admitted episodes. Empty batches skip updates.
- Six 72-game training batches per arm: 24 games each against frozen V2, selected
  V5 and historical c6. Same opponents throughout; no new checkpoint admission.
  Evaluate both rules offline but update only with the arm's own compatible fresh
  training trajectories. No historical recovery or sharing between arms.
- c0/c3/c6 selection, 60 games per candidate, same three opponents and 20-game
  cells with offsets 0/8/20. Most completed, then mean completed reward, then
  earliest candidate. Complete four-game blocks, with the original disclosed
  8/8/7/7 team-appearance balance across selection's 15 blocks.
- Final initial/selected-legacy/selected-acceptance arms each receive 288 games:
  two 24-game cells per random, MaxBasePower, V2, V5, historical c0 and c6.
  Same arm rotation, team/player assignments, seed formulas and sampling.
- Seeds 294000 (base) and 324000/324001/324002 (bootstrap), with all original
  offsets. Simulator trajectories are unmatched. Primary acceptance-minus-legacy
  mean completed reward; initialization contrasts secondary. Same 1000-resample
  opponent-stratified four-game-block descriptive uncertainty and missing-outcome
  bounds. A single pair of training runs does not establish seed robustness.
- Same caps, exclusions, natural-outcome and exact acceptance requirements, audits,
  warning handling, frozen batches, selection/final separation and stop rules.
  No opponent, policy, eligibility or source change during collection.

## Identity and preparation

Future output: **`runs/eligibility-comparison-replacement-1`**, exclusively created.
The harness recognizes only the original and this named output/specification
pair; it does not permit arbitrary output names or resume. Every worker resolves
the same pair from its output path. The design/provenance identifier
`eligibility-comparison-1` remains unchanged; the attempt's new specification hash,
fresh run-manifest hashes and unique private sessions distinguish its records.
The failed attempt contains no training records and cannot contribute data.

Required-input manifest:
`configs/eligibility-comparison-replacement-inputs.json`. It retains every original
runtime/model/source/team input and adds the replacement files/startup regression
test plus pinned hashes of the failed freeze, ledger, report and traceback.
No compatibility check is removed. No complete archive scan is needed.

The earlier freeze SHA-256 is
`66365f57fe08cef385f3635fb286dbf92f53a76774a3b18855a467224399b319`; its stopped
ledger is `d11bb5bc87b3a601ed3ef3f421307620624211b60d53596fa42316effcce3864`.
New source/configuration/document hashes must be captured by normal preflight
after readiness and before collection. Old hashes must not be rewritten or
accepted as the repaired implementation's identity.

The narrow operational repair creates the exclusive `batches/` directory in
the guarded preflight worker, before dependency/server work. Directory and
manifest-write errors stop before collection and produce the usual partial
report where the root remains writable. New offline tests enter the actual
main/worker/startup path; they substitute live preparation and stop before the
first cell reservation. They are not live compatibility or performance evidence.

## Exact unchanged allocation and failure rules

| Allocation | Games | Seconds |
|---|---:|---:|
| Offline readiness/test reserve | 0 | 120 |
| Preflight, normal zero-battle readiness, freeze | 0 | 100 |
| Training, updates and cell audits | 864 (432 per arm) | 1,250 |
| Selection and selection freeze | 360 (180 per arm) | 500 |
| Final, including cell audits | 864 (288 per arm) | 1,250 |
| Independent audit, diagnostics, hashing and reports | 0 | 360 |
| Cleanup and final accounting | 0 | 20 |
| **Ceiling** | **2,088** | **3,600** |

All phases, final, reporting and cleanup are reserved before training. No
borrowing, retries, top-ups, increased budgets or second replacement. Preserve
concurrency 1, 127.0.0.1, the four Gen 1 OU teams, 300-turn/60s-game/300s-run
limits, 90s cell/66s game reservation guards, deadline checks inside I/O and
external worker supervision. Source/record corruption, unexpected protocol or
numerical errors and failed cleanup stop collection. Ordinary caps remain
unrewarded and may continue only after the existing integrity/cleanup checks.
Stopped ledgers do not accrue more time. Planned games are not actual requests.

Feasibility evidence remains the original specification's estimates: prior
actor-step collection/updates 1,048s, reporting 216s; instrumented functional
24-game collection 20.313s plus reporting 13.294s. The failed comparison's actual
preflight was 13.293s. These suggest the unchanged allocations are plausible,
not guaranteed. Startup repair adds one directory operation, not server reuse,
caching, reduced validation or parallelism. No new timing battles were collected.

## Proposed command — do not run without separate authorization

```powershell
. .\scripts\env.ps1
.\.venv\Scripts\python.exe -B diagnostics/eligibility_compare.py --output runs/eligibility-comparison-replacement-1
```

This selects the new specification/manifest automatically. If the output already
exists, fail without altering it. Before any future attempt, offline checks and
the full normal pinned-runtime/engine readiness must pass. Do not reuse the
failed attempt's freeze, call its consumed ledger or run an unbudgeted smoke game.
Live training, selection, final evaluation and the complete-report path remain
unverified by this offline repair.
