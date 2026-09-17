# Eligibility-comparison startup repair — offline verified

2026-09-17. [Failed attempt](ELIGIBILITY-COMPARISON-RESULTS.md) ·
[Unchanged scientific design](ELIGIBILITY-COMPARISON.md) ·
[Prepared replacement, not executed](ELIGIBILITY-COMPARISON-REPLACEMENT.md).

## Root cause and narrow repair

The training worker saved `batches/legacy-b1.json` before creating `batches/`.
The shared `save` helper correctly uses exclusive creation (`open('x')`) and
does not create parents. Other paths already create parents through their
existing directory setup or `DeadlineIO.copy`. The original test suite never
entered training startup from a fresh experiment root.

`diagnostics/eligibility_compare.py` now creates **only the missing `batches/`
directory** in the preflight worker, after ledger/phase validation and before
dependency or server preparation. Deadline checks surround the operation.
`exist_ok=False` rejects a conflicting file or directory; the exclusive writer
remains unchanged. Failures flow through the existing stop, partial-report and
closure path. No change to the ledger implementation or reporting calculations.

A small explicit output-to-specification mapping prepares the separately named
replacement. Parent and worker resolve the same specification/input manifest;
arbitrary output paths are still rejected. The original output and specification
remain recognized for historical reporting and cannot be reused while their
directory exists. No resume or overwrite option was added.

Changed/new files: `diagnostics/eligibility_compare.py`,
`tests/test_eligibility_startup.py`,
`configs/eligibility-comparison-replacement.json`,
`configs/eligibility-comparison-replacement-inputs.json`, this note and the
replacement document. README/STATUS link the repair. Previous uncommitted work
and the failed report/specification/ledger/source snapshot are preserved.

## Regression evidence

The new test calls **real `main` → worker → collection startup → first batch
manifest write** in a fresh temporary root. Only live dependency/server preflight
and the collection boundary are substituted; workers execute synchronously in
the test rather than launching subprocesses. Real strict initialization loading,
ledger transitions, manifest writing, failure handling and partial reporting run.
The collection substitute reads and asserts the manifest's original checkpoint
hash, legacy eligibility and all three scheduled opponents, then deliberately
stops **before a cell reservation**. The resulting stopped ledger is a test
fixture, not a completed experiment or performance result.

Guards fail the test if server inspection/startup, live games, game requests,
worker subprocesses, batch optimization or controlled updates are reached. Both
named attempt mappings are tested. Additional cases cover:

- Existing empty/populated output directories or output files: rejected unchanged.
- Batch-directory permission errors and file/directory collisions: stop in
  preflight before live preparation.
- Manifest-open denial, an interrupted partial write, and an existing manifest:
  preserve evidence and stop before collection/optimization.
- Readable ledger/closure errors and partial reports, zero reserved/requested
  games, planned slots retained, and unavailable reward metrics.
- Repeated phase finish/close, stopped-worker rejection, and repeat `main` calls:
  stopped ledger bytes remain unchanged.
- An unwritable root: a clear `PermissionError` before any worker; no on-disk
  failure report is possible if the root itself cannot be created. Existing
  output rejection similarly does not write a report into someone else's files.

| Check | Actual result |
|---|---|
| Initial regressions against failing implementation | **4 failed, 5 passed**, 1.25s |
| Initial startup tests after repair | **9 passed**, 0.66s |
| Expanded startup + existing comparison tests | **35 passed**, 11.67s |
| Full offline suite | **523 passed, 14 integration tests deselected**, 48.60s |

The previously failing fresh-startup regression now passes. The additional early
failures were the directory-failure and partial/existing-manifest cases: the
missing directory previously prevented them reaching the intended boundary.
No integration suite was run. External measured focused/full-suite times were
12.784656s and 49.627029s. Logs, JUnit XML, timing and preservation records are in
`runs/eligibility-startup-repair-1/`.

Actual test commands:

```powershell
.\.venv\Scripts\python.exe -B -m pytest -q tests/test_eligibility_startup.py -m 'not integration' --junitxml=runs/eligibility-startup-repair-1/before.xml
.\.venv\Scripts\python.exe -B -m pytest -q tests/test_eligibility_startup.py -m 'not integration' --junitxml=runs/eligibility-startup-repair-1/focused-startup.xml
.\.venv\Scripts\python.exe -B -m pytest -q tests/test_eligibility_startup.py tests/test_eligibility_comparison.py -m 'not integration' --junitxml=runs/eligibility-startup-repair-1/focused.xml
.\.venv\Scripts\python.exe -B -m pytest -q -m 'not integration' --junitxml=runs/eligibility-startup-repair-1/offline.xml
git diff --check
```

## Scientific and artifact preservation

AST comparisons against the failed source freeze verify unchanged schedule,
validation, ledger, policy/command replay, collection, eligibility routing,
batch-update, checkpoint-selection and phase-collection functions. All `src/`
files retain their prior hashes. Configuration equality verifies identical
initialization, actor/value steps, clipping/normalization, rewards, opponents,
team assignments, seeds, update opportunities, selection/final rules and budgets.
Only the replacement's `document` and `replacement_of` fields differ.

Original c0/c6 load with strict hashes/compatibility; original V4 and selected V5
also pass their intended loaders. No compatibility exemption was introduced.
All **106 failed-attempt files** are byte-identical. The targeted before/after
inventory covers **324 existing files**; before documentation edits the sole
change was the orchestrator. The final inventory permits only that file and
README/STATUS documentation changes. This is not a full historical-archive scan.

Repair source SHA-256:
`b72839841bd37eadde14fbd4e7786fead456a50485a67d8953685cf3d970ae12`.
Replacement configuration SHA-256:
`2e576d6d1eb5e862bc3cbf0ea369f1c2d1d5eeef3d742dc285e33db58054ffe3`.
Detailed hashes/loader checks are in
`runs/eligibility-startup-repair-1/compatibility-preservation.json`.

## Proposed replacement and remaining uncertainty

**Not executed; requires separate authorization:**

```powershell
. .\scripts\env.ps1
.\.venv\Scripts\python.exe -B diagnostics/eligibility_compare.py --output runs/eligibility-comparison-replacement-1
```

Same **2,088-game / 3,600-second ceiling**: 864 training, 360 selection, 864 final;
120s offline reserve, 100s preflight, 1,250s training, 500s selection, 1,250s final,
360s audit/reporting, 20s cleanup. No borrowing or retries. The fresh output has
not been created. Future normal readiness must rerun and freeze repaired source
and input hashes before collection; no historical hash is overwritten.

**Zero servers started, zero games requested, zero training runs and zero model
or checkpoint updates in this repair.** Startup tests also assert zero optimizer
calls. Existing offline numerical unit tests calculate synthetic in-memory
updates to check arithmetic; they do not train on battle records or save learned
checkpoints. No experiment ledger was created or consumed.

This verifies startup and failure handling offline. Real collection, training,
selection, final evaluation and the complete-run audit remain unverified for this
orchestrator. The original attempt remains a zero-game failure; it supplies no
learning benefit evidence. No automatic follow-up, commit, push or deployment.
