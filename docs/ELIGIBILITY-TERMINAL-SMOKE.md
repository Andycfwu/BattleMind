# Eligibility comparison: terminal-v2 lifecycle smoke

2026-09-19. One separately authorized functional test, not a full comparison or
strength experiment. Historical attempts and exclusions remain unchanged. This
uses the repair in [TERMINAL-VALIDATION-REPAIR.md](TERMINAL-VALIDATION-REPAIR.md)
and the unchanged mathematics/opponents of [ELIGIBILITY-COMPARISON.md](ELIGIBILITY-COMPARISON.md).

Fresh, single-use output: `runs/eligibility-terminal-smoke-1`. Machine configuration:
`configs/eligibility-terminal-smoke.json`; exact dependency manifest:
`configs/eligibility-terminal-smoke-inputs.json`. No retry/resume/overwrite or
replacement games. The maximum is 48 requests, but **45 are planned**: 44 ordinary
games and one separately recorded synthetic terminal scenario. Three diagnostic
slots are deliberately unallocated and cannot be spent later.

## Frozen schedules and learning

Both arms start from original c0
`f7734489bce5d74ce2dedffd8ab274a8483810a03e09b48a26ea0ebf28d44287`, use the same
instrumented r5 engine, frozen observer features, sampled legal actions, actor
step 30×1, value step .1, original gradient normalization/clipping/projection,
and terminal +1/0/−1 rewards. Every ordinary phase uses **public-terminal-v2**
as a shared post-battle gate. The only arm difference is legacy-v1 versus
acceptance-v1 whole-trajectory admission. No new opponent checkpoint admission.

- Training: legacy then acceptance, one frozen 12-game batch each. Each batch
  has four games against V2, selected V5 and historical c6, in that order.
  Schedule offsets 0/4/8 use pairs (0,1)/(0,2)/(0,3) from the unchanged four-team
  pool. Each four-game block swaps assignments and challenger sides. Base seed
  319000 plus opponent index is identical across arms. Exactly one update per
  arm, only after all three cells are audited. At least one eligible episode and
  a finite nonzero actor delta are required; otherwise stop, without top-ups.
- Selection: c0 then c1; arm order legacy/acceptance for c0, reversed for c1.
  Each candidate receives one two-game pair versus frozen V2. Offset 12 with
  local match indices **0 and 2** keeps team assignment (team 1 for learner,
  team 2 for opponent), while swapping challenger/player sides. Seed 319100.
  Select most completed games, then greatest completed mean R, then earliest
  candidate c0. Selection data cannot update either candidate.
- Final: initialization, selected legacy, selected acceptance; four games each
  versus V2, offset 12, seed 319200. Full assignment/challenger balance for pair
  (1,2). Freeze selection and all three hashes before final. No final-driven
  changes, no intervals/strength conclusions from four games per policy.

Simulator randomness is unmatched. No imitation, reward shaping, architecture,
predictor, policy, optimizer, team-pool or hyperparameter changes. Every smoke
checkpoint is isolated and marked `smoke_only`; none is promoted or used as a
future initialization or opponent. Record both admission interpretations for
each training episode, but update only using the assigned arm's own fresh data.

## Targeted natural ending

Exactly **one** instrumented diagnostic after final; no seed search or rerun.
Both sides use the one-Alakazam Recover fixture with explicit legal Gen 1 EVs
(`configs/fixtures/terminal-smoke-alakazam.txt`), validated on original and derived
engines. The separate preload wraps only first-request setup: after public turn
1, before the initial requests, it applies freeze status to both Pokémon using
the pinned engine's status method. It does not change choice parsing, acceptance,
commitment, turn resolution or clause mechanics. No simulator RNG is exposed or
needed. The ordinary frozen c0 policies sample actual request-backed legal actions
through the same `AcceptanceLocalPlayer`/Showdown transport as other games.

Expected: natural clause announcement, separator and `|tie`, public turn 1,
internal turn 2, matching room/outcomes and both player terminal events. Require
reproducible sampling, exact request/attempt/acceptance/commitment linkage and
public-terminal-v2 validation. Missing conditions mean **unverified**, not passed.
The diagnostic's provenance is synthetic, its training reward is null, and the
normal eligibility builder must reject it even when its terminal evidence passes.
Cleanup forfeits cannot satisfy this check. Match timeout 10s, cap 2, local whole
probe timeout at most 20s with cleanup reserved inside the phase. No ordinary
training limits are altered.

## Exact wall allocation (600 seconds aggregate)

| Phase | Games/scenarios | Seconds |
|---|---:|---:|
| Focused offline regressions / directory checks | 0 | 20 |
| Full required-input checks, fixture validation, two zero-battle startups, freeze | 0 | 90 |
| Training, dual eligibility, two updates/checkpoints | 24 | 150 |
| Selection / selected checkpoint freeze | 8 | 120 |
| Final evaluation | 12 | 120 |
| Targeted natural terminal diagnostic | 1 | 30 |
| Independent audits, hashing and report | 0 | 50 |
| Mandatory cleanup/accounting | 0 | 20 |
| **Total** | **45; ceiling 48** | **600** |

All allocations are reserved before executable preparation. Every phase uses a
monotonic deadline and externally supervised worker; three seconds within each
phase are withheld for worker termination/accounting. Preparation includes all
focused tests, validators, model checks, preload checks and startup subprocesses.
Interactive implementation/document review is not experimental compute time.
No unbudgeted live check or historical archive scan. No borrowing unused phase
time, hidden retries, resumed ledger or extra games. Stopped times are immutable.

Existing ordinary 300-turn/60s-game/300s-run limits, 90s cell/66s request guards,
per-cell server lifecycle, full build verification and audits stay intact. Selected
phase allocations accommodate those guards: at most 57/27/27s respectively may
elapse before the last training/selection/final cell reservation (including the
three-second worker margin). The retained 507-game run took 572s over 22 cells;
its first three 24-game cells took 14.17/24.29/14.14s and preflight took 35.37s.
The 90s preflight allocation accommodates a second startup and its existing 35s
reservation guard. These timings and the 24-game functional recorder checks
suggest the small cells can fit, but this is not guaranteed.
Required-input hashing is scoped, chunk-deadlined and externally supervised.

Unexpected runtime/protocol/phase/numerical/integrity or cleanup failure stops
the single attempt. An ordinary cap supplies no reward; independent cells may
continue only if cleanup and recording checks pass. Missing/incomplete batches
cannot update. Reporting retains partial counts, actual saved updates and errors.
Unobserved targeted coverage prevents full acceptance even if the ordinary
lifecycle succeeded. Do not repair/retry a consumed attempt.

## Before collection and audit criteria

Preflight strictly loads original c0/c6 and V4/V5 dependencies, checks pinned
runtime/original/derived identities and patch/dependency bytes, validates all
four teams and the synthetic fixture, then checks the exact preload path with
spaces and normal/preloaded instrumented startup/handshake/cleanup. The offline
setup probe constructs only the first request on the official engine, submits
zero choices and claims no transport coverage. Freeze all source, configuration,
required inputs and copied artifacts before requesting a game.

Focused offline tests exercise actual smoke orchestration through selection,
final, report and close with controlled collection/update substitutes; historical
training/battle integration suites are excluded. Source AST tests preserve the
legacy collection path when the new explicit context is absent. The context adds
only smoke provenance, terminal version and selection's explicit match indices.

Audit accounting by phase/arm, raw completion versus eligibility, all rewarded
episodes under their assigned rule and shared terminal gate, recorded sampling,
legal choices, legacy labels and request-bound commitments. Independently rebuild
both actual updates and check saved parameters/hashes; reproduce selection and
check final immutability. Identity is SHA256(run.json):match, disjoint across all
phases and named retained histories. Synthetic records never enter the optimizer.
Preserve warnings, exclusions, failures, resources and cleanup evidence. Report
lifecycle success separately from terminal coverage; neither implies better play.

Authorized one-shot command (not a full comparison):

```powershell
. .\scripts\env.ps1
.\.venv\Scripts\python.exe -B diagnostics/eligibility_smoke.py --output runs/eligibility-terminal-smoke-1
```

No follow-up collection, full comparison, commit, push or deployment is authorized.
