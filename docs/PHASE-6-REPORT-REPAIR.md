# Phase 6 | Interrupted postgame review

Addendum to the [single Phase 6 allocation](PHASE-6-PLAN.md). This records an
operational deviation discovered during collection. The game schedule, policies,
inputs, criterion, score definitions and phase ceilings stay frozen. No retraining,
replacement games, repeat cells or fresh allowance. No historical V6 change.

The fifth 24-game cell ended in a postgame reporting exception. The compact
planning trace includes tactical scores and leader. The old reporter assumed
the same scores always accompanied the guided player's full feature table.
It raised `KeyError('tactics')` after the regular action/label and terminal
replay. Qualification had exercised planner choices without running this last
report. Three new report regressions reproduced the missing-key error. The
offline check now recalculates scores and verifies the stored leader for the
two new routes. Guided reports still require their exact feature table.
Full policy replay remains mandatory, including for unsupported menus.

## Frozen boundary before any further dispatch

- Preserve `runs/uncertainty-6-1/ledger.json`, `final/`, the failed job log,
  training outputs and qualification verbatim. The ledger stopped after 120
  requests, 120 completed, 96 audited and 24 awaiting postgame review. All
  288 development slots had already completed. The fifth cell must be audited
  from existing records only. Do not edit the original inventories.
- Pin the stopped ledger, failure signature, request prefix, qualification and
  first five full cells. Reject any discrepancy in dispatch order, counts, source,
  models, teams, terminal rules or cleanup. Allow exactly one versioned change
  in the original final source manifest, the offline decision report. Pin both
  file digests. Keep any new orchestration separate. Re-run the entire five-cell
  review offline, comparing the first four reports exactly. Exercise the adaptive
  reporting path on retained development observations. Only then may a new
  single-use subledger under `balance/` dispatch untouched cells 6 through 144.
- 139 × 24 = 3,336 never-requested games. Maintain order, counterbalancing,
  teams, seeds, audit, worker, 127.0.0.1 and runtime limits. Allocate at most
  13,600 s of the 13,683.867 remaining final seconds including prefix audit,
  hashing and all cleanup. Keep the same 30 s shutdown and 90 s reporting margins.
  Separately use at most 3,600 s of the 3,852.051 remaining check seconds for
  final reporting. Both draws on the existing 120 games stay in the schedule.
  Preserve the stopped ledger, distinct cumulative ledger and both source manifests.
  On any mismatch halt before another dispatch. No automatic restart mechanism.
- Audit the original 120 plus the previously unused 3,336 exactly once each
  in the final totals. Assess the original primary metrics over all 3,456 fresh
  assignments and retain the interruption in the result. No selection on final data.

Frozen SHA-256 pins are in [the narrowly scoped worker](../diagnostics/phase6_balance.py).
The offline [report tests](../tests/test_phase6_audit.py) cover both new routes,
missing legacy fields and changed leader, score and feature evidence.
