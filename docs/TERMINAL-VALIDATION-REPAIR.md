# Terminal-evidence repair — offline only

2026-09-19. This repairs the failure described in
[the incomplete eligibility comparison](ELIGIBILITY-COMPARISON-REPLACEMENT-RESULTS.md).
That attempt remains **507 requested games, seven updates, no selection/final
games, stopped**. Its files, exclusions and conclusions are unchanged. No new
experiment, server, battle or learned checkpoint was created by this repair.

## Confirmed cause

In `training/legacy-b4-vs-v2`, match 2, the engine log has public turns 1–32,
then the exact system message `This battle cannot progress. Endless Battle Clause
activated!`, the separator `|`, and `|tie`. Both player terminal events report
draw at public turn 32. The room ID agrees throughout. The official end record
stores internal turn 33. Its SHA-256 is
`844e3da6b1c438db36882d0cae62f9f43a8ce2f52a1b62ded9bb45efd9f6435c`.

Pinned official commit `2f5b273925862ac242b419086c1e7a8868b51da1` explains this:

- `sim/battle.ts:1623–1624`: `endTurn` increments the internal counter.
- `:1773–1785`: the clause check can return before the next public turn is emitted.
- `:1804–1832`: Gen 1's no-progress branch emits this exact message and calls `tie`.
- `:1516–1542`: `tie`/`win` emit the separator and terminal announcement.
- `:3275–3280`: the end payload stores the internal counter.
- `server/room-battle.ts:899,918–923`: the room adds the full log, end type,
  room identity and format to the official record.

Original `battle.ts` SHA-256:
`1d413692d0ed518e992593c0644a5456ab5497cbf3baf2542e65d9fba8d054b1`.
The supported instrumented r5 manifest pins this upstream identity. No engine or
poke-env hook changed. Frozen Pokémon are contextual evidence, **not** a validator
input used to infer the clause. The old validator conflated public/internal turn
equality with battle identity and therefore raised `terminal_identity_mismatch`.

## Explicit contracts and evidence

`legacy-terminal-v1` names the historical default. Its `natural_reward` function
is unchanged, including its strict turn equality. `public-terminal-v2` is a new,
explicit post-battle option. It separates room/match identity, public turn,
internal turn, outcome, termination reason, reward and public-log indices in a
frozen `TerminalEvidence` record. Nothing enters observer, actor, critic, memory
or viewer inputs.

For v2, a result must have the supported r5 build, completed runner status, zero
invalid actions, no failure detail, normal engine end type, matching single room,
bijective player-role mapping and matching initialized player names. Both terminal
events must match the encounter, outcome and public turn. Unscoped failures,
disconnects, unexpected warnings/events, administrative inputs and inconsistent
format/initialization fail. Only ordinary move/switch inputs are supported.

The full Gen 1 singles log must contain contiguous public turns starting at one
and exactly one matching terminal win/tie, with no subsequent substantive event.
Ordinary results require public/internal equality; their particular causal reason
remains explicitly unspecified. Engine turn-limit notices are excluded.

The **only** offset exception requires all of:

1. Exactly one supported no-progress clause announcement in the official log.
2. A draw in the engine winner field, public `|tie`, runner and both player events.
3. Internal turn exactly public turn + 1, with the final public turn before the
   clause, and exactly the pinned separator between clause and tie.
4. All common identity, initialization, end-type and failure checks above.

Missing/duplicate announcements, intervening actions, another clause variant,
unexplained offsets (including −1/+2), same-turn claims for this branch, wrong
rooms/results and incomplete/cleanup outcomes fail. This is not a general ±1
tolerance. Turn-zero endings, other formats/builds and other clause orderings
remain unsupported. Validation trusts the pinned local recorder, not arbitrary
untrusted logs; hashes are corruption checks, not signatures against a hostile
writer. The helper alone does not establish action acceptance or execution.

## Caller and compatibility

The experiment's actual `replay_game` now takes the optional keyword
`terminal_contract="public-terminal-v2"`. The existing collector still calls its
historical default. Its new branch remains after policy sampling/command replay
and acceptance validation, requires committed choices, and writes terminal
evidence only in the private post-battle report. It has no arm-specific rule.
Truncated rows can still be audited but receive no terminal evidence/reward.

`assess_episode` and `acceptance_trajectories` expose the same explicit option.
The opt-in eligibility report uses `bm-trajectory-eligibility-2` and includes
`terminal_contract` and `terminal_evidence`; the default v1 report shape stays
unchanged. Sampling, original snapshot/journal equality, raw request/attempt
binding, exact commitments and **whole-episode** checks are still required.
No prefix can earn a final reward. Actual non-diagnostic construction additionally
requires the same contract frozen in `run.json`; old metadata is not implicitly
upgraded. Diagnostic episodes remain optimizer-ineligible.

Historical source replay executed the retained original function and reproduced
its rejection, alongside the current unchanged function. An AST regression
specializes only the caller's explicit legacy version branches and compares the
entire resulting function to the old freeze. Schedule, collection, optimizer,
selection and ledger functions retain their original ASTs. No checkpoint loader,
source-compatibility profile, feature, sampling, reward scale or step changed.
Strict original c0/c6, retained legacy c3, V4 predictor and V5 checkpoint loads pass.
Full historical source-freeze audits still require their original retained source;
the new source is not substituted for an old freeze.

## Verification and preservation

Artifacts: `runs/terminal-validation-repair-1/`. All fixture changes and new private
reports live there or in pytest temporary directories, never inside an experiment.

- Before implementation: **3 failed, 1 passed** (2.43s): the historical rejection
  passed; the new helper and both opt-in caller cases were not implemented.
- Final focused suite: **118 passed** (24.30s), including ordinary outcomes,
  clause mutations, missing evidence, failure/cap rejection, strict version/build,
  frozen terminal records, both arm labels and conservative trajectory handling.
- Final offline suite: **569 passed, 14 integration tests deselected** (52.34s;
  53.18s including inventory overhead). Exact results and before/after digests
  of **203 historical files actually opened** are in `offline-final.xml` and
  `offline-final-input-preservation.json`; all were unchanged.
- `replay-final/verification.json` (1.41s): **190 decision replays** across the three
  retained games. The two ordinary caller reports reproduce their original
  contents. All **74** decisions in the clause case reproduce sampling/commands
  and acceptance/commitment linkage. No optimizer is called by this diagnostic.
- The isolated clause outcome passes v2 with reward **0**, while historical v1
  rejects it. The full stopped cell still produces **zero diagnostic episodes**:
  its global failure remains. Its old provenance also cannot authorize v2 training.

For the actual caller's passing case, a **new temporary fixture** represents the
instant before the caller logged its own exception: only the copied unscoped
exception event is removed. `fixture-only-changes.json` records that edit. Before
this edit the new caller also rejects the copied failed cell. This is a caller
regression test, not recovery or reclassification of the original episode.

`before-hashes.json` inventories 347 targeted existing files. Only the three
intentionally edited existing source/test files changed. The replay inventory's
**55 inputs** and the offline suite's file-open inventory identify exact checked
inputs, all unchanged, with before/after digests. No unrelated archive was scanned.
`preservation.json` and `verification.json` summarize final checks and changed
sources. Prior uncommitted README/STATUS/result-document work is preserved.
`git diff --check` passed; Git only noted its existing LF-to-CRLF conversion policy.

Actual final commands, from the project root:

```powershell
.\.venv\Scripts\python.exe -B -m pytest -q tests/test_terminal_evidence.py tests/test_trajectory_eligibility.py tests/test_eligibility_startup.py -m 'not integration' --junitxml=runs/terminal-validation-repair-1/focused-final.xml
.\.venv\Scripts\python.exe -B diagnostics/terminal_repair_verify.py --output runs/terminal-validation-repair-1/replay-final
.\.venv\Scripts\python.exe -B runs/terminal-validation-repair-1/offline_final.py
git diff --check
```

The last Python command invokes pytest with `-q -m 'not integration'` and records
hashes of historical files actually opened, rejecting historical writes. Offline
numerical unit tests exercise existing synthetic update arithmetic; there were
**zero experiment optimizer updates, training runs, server starts or games**.
The dedicated terminal tests/diagnostic actively forbid optimizer/collection calls.

Changed implementation: `src/battlemind/terminal_evidence.py`, the optional branches
in `src/battlemind/trajectory_eligibility.py` and
`diagnostics/eligibility_compare.py`. Tests: `tests/test_terminal_evidence.py` and
the version-aware preservation assertion in `tests/test_eligibility_startup.py`.
New diagnostic: `diagnostics/terminal_repair_verify.py`. This document describes
the new terminal/eligibility report extension; historical documents remain intact.

## A future comparison would need a separate specification

No future comparison is authorized or launched here. A separately reviewed spec
would need **one shared** `terminal_contract: public-terminal-v2` field for both
arms and every phase, frozen before collection. It would thread that field to
the shared post-battle gate and acceptance trajectory builder, record it in each
run manifest and audit, and pin the new source/report schemas and unchanged
engine/model inputs. Legacy unknown-label exclusions would remain separate from
the shared outcome validation. Initialization, steps, opponents, schedules, seeds,
rewards, budgets and selection/final rules would remain those explicitly specified.
Fresh outputs and a fresh authorized ledger are mandatory; neither consumed
attempt can resume, contribute recovered episodes or be silently reinterpreted.

No live execution under v2 has been verified. New collection, phase integration
and live occurrence handling remain untested; all current evidence is offline
replay of the retained ending and synthetic mutations. The repair addresses this
specific terminal-accounting blocker, not policy improvement or V6 acceptance.
