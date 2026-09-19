# Eligibility comparison replacement — stopped during training

2026-09-17. The single authorized replacement requested **507 games**, recorded
507 terminal battle rows, and made **seven updates** before the frozen outcome
check stopped it. **Selection and final evaluation requested zero games.** This
is an incomplete experiment, not a successful final comparison. No retry,
eligibility change, source repair, extra collection or replacement was performed.

[Frozen specification](ELIGIBILITY-COMPARISON-REPLACEMENT.md) ·
[Original failed attempt](ELIGIBILITY-COMPARISON-RESULTS.md) ·
[Ledger](../runs/eligibility-comparison-replacement-1/ledger.json) ·
[Partial audit](../runs/eligibility-comparison-replacement-review-1/partial-audit.json).

## Stop and outcome accounting

`training/legacy-b4-vs-v2`, local match **2** (zero-based), ended in an official
Endless Battle Clause tie after both remaining Pokémon were frozen. Both clients
reported a draw at their last public turn, **32**. The official end log reported
internal turn **33**. The room identity agrees; the turn equality check in
`trajectory_eligibility.natural_reward` raised `terminal_identity_mismatch`.

The pinned official `sim/battle.ts` increments the internal turn at line 1624,
checks the Endless Battle Clause before emitting the next turn at lines
1773–1785, and can return `tie()` at lines 1830–1832. This explains the observed
one-turn difference without requiring a substituted outcome. The source hash is
`1d413692d0ed518e992593c0644a5456ab5497cbf3baf2542e65d9fba8d054b1` under pinned
upstream commit `2f5b273925862ac242b419086c1e7a8868b51da1`.
**The frozen rule was not relaxed:** this episode remains rejected for terminal
reward, and the entire incomplete batch was not updated.

| Phase / arm | Planned | Cell-reserved | Requested / terminal rows | Pass frozen outcome check | Used for updates |
|---|---:|---:|---:|---:|---:|
| Training legacy | 432 | 240 | 219 / 219 | 218 | 197 |
| Training acceptance-v1 | 432 | 288 | 288 / 288 | 288 | 288 |
| Selection legacy | 180 | 0 | 0 / 0 | 0 | 0 |
| Selection acceptance-v1 | 180 | 0 | 0 / 0 | 0 | 0 |
| Final initialization | 288 | 0 | 0 / 0 | 0 | 0 |
| Final legacy | 288 | 0 | 0 / 0 | 0 | 0 |
| Final acceptance-v1 | 288 | 0 | 0 / 0 | 0 | 0 |
| **Total** | **2,088** | **528** | **507 / 507** | **506** | **485** |

The legacy arm excluded **19/216** episodes in its three complete batches for
unknown legacy commitments. Its next three games were withheld because their
batch stopped, including the rejected draw. The acceptance arm admitted all
288 episodes from its four complete batches. No missing/capped/failed episode
was converted into a reward. There were **1,581 never-requested games**: 357
training, 360 selection and 864 final; 21 of those occupied unused reserved cell
slots. No top-ups or borrowing occurred. Raw `report.json` preserves its 507
completed-row count; the separate audit records the one outcome-contract
rejection rather than overwriting the original accounting.

All requested games reached terminal records. Caps, invalid actions, timeouts,
client crashes, cancellations and missing requested battle records were zero.
There was **one blocking experiment-level validation failure**. The recorded
training results are descriptive, with unequal completed batches and no fresh
evaluation:

| Training arm / opponent | Raw W / L / D | Raw completed denominator |
|---|---:|---:|
| Legacy / V2 | 20 / 53 / 2 | 75 |
| Legacy / V5 | 13 / 57 / 2 | 72 |
| Legacy / historical c6 | 33 / 37 / 2 | 72 |
| Legacy total | 66 / 147 / 6 | 219 |
| Acceptance / V2 | 23 / 72 / 1 | 96 |
| Acceptance / V5 | 28 / 67 / 1 | 96 |
| Acceptance / historical c6 | 47 / 44 / 5 | 96 |
| Acceptance total | 98 / 183 / 7 | 288 |

One legacy/V2 draw is the rejected terminal-turn case. Removing it from the
verified-outcome denominator leaves legacy **66W/147L/5D over 218**. Neither
training table is a final-performance comparison, and the omitted batch was not
partially trained using its otherwise verified prefix.

## Retention on identical recorded episodes

Both rules were independently reconstructed on the **504 episodes from complete
batches**. The extra three games are reported separately, not retroactively
admitted or included in these retention comparisons.

| Generating arm | Legacy eligible episodes / steps | Acceptance eligible episodes / steps | Additional episodes / steps |
|---|---:|---:|---:|
| Legacy | 197 / 7,440 | 216 / 8,444 | 19 / 1,004 |
| Acceptance | 260 / 9,838 | 288 / 10,922 | 28 / 1,084 |
| **Total** | **457 / 17,278** | **504 / 19,366** | **47 / 2,088** |

Only the acceptance arm actually used its additional 28 episodes/1,084 decisions.
The other 19 remain excluded from the legacy arm's updates. Whole-episode
admission accounts for all steps in these episodes, not just the normalized turn.

For an exclusive case breakdown, the audit joins each added episode's **first
legacy unknown decision ID** to its acceptance-verified category. It does not
search ahead for a similar command or reinterpret the unknown suffix:

| First mismatch category | Legacy-generated additions | Acceptance-generated additions | Total |
|---|---:|---:|---:|
| Locked Wrap continuation | 9 | 18 | 27 |
| Locked Clamp continuation | 5 | 7 | 12 |
| Gen 1 fight normalization | 5 | 3 | 8 |
| **Total** | **19** | **28** | **47** |

Across both players in the complete cells, the audit also observed 155 locked
Wrap decisions, 54 locked Clamp, 2,395 fight normalizations, 757 locked Recharge,
and 175 exhausted-move/Struggle mappings. Semantic-ID rewrites were 56 Wrap,
23 Clamp and 80 fight; other normalized decisions need not rewrite an ID.
These are commitment/mapping observations, not proof every move executed.

Added episodes contained **14 wins, 31 losses and two draws** across both
generating arms. More retained data is not established as unbiased. Existing
prediction-label unknowns remain intact: **37,238/38,575** decision labels were
legacy-verified (96.534%); **1,337** unknown suffix labels were preserved. The
new trajectory eligibility evidence is separate from those legacy labels.

## Actual updates and behavior

The legacy arm saved c1–c3; acceptance saved c1–c4. All seven outcome-driven
updates reproduced exactly from their own frozen batch records, checkpoints and
assigned eligibility sets. No skipped update, nonfinite state, gradient clipping
or parameter projection occurred. Both used actor step **30×1** and value step
**0.1**, unchanged normalization and rewards. Audit reconstruction only computed
expected parameters for comparison; it did not save or apply another update.

| Arm / batch | Eligible / requested | Eligible steps | Mean training R | Actor delta L2 | Mean parent→child TV | Common-draw choices changed |
|---|---:|---:|---:|---:|---:|---:|
| Legacy 1 | 66 / 72 | 2,657 | −0.3030 | 0.083197 | 0.002731 | 0.667% |
| Legacy 2 | 65 / 72 | 2,556 | −0.3692 | 0.049361 | 0.001235 | 0.127% |
| Legacy 3 | 66 / 72 | 2,227 | −0.5152 | 0.056490 | 0.001129 | 0.163% |
| Acceptance 1 | 72 / 72 | 2,598 | −0.2500 | 0.062878 | 0.002100 | 0.308% |
| Acceptance 2 | 72 / 72 | 2,965 | −0.2361 | 0.049691 | 0.001164 | 0.169% |
| Acceptance 3 | 72 / 72 | 2,623 | −0.3889 | 0.103431 | 0.003613 | 0.877% |
| Acceptance 4 | 72 / 72 | 2,736 | −0.3056 | 0.068844 | 0.002250 | 0.439% |

TV is one-half the summed absolute action-probability differences on the same
original batch snapshots. Common draws use the recorded uniform variate and
unchanged right-CDF sampler. No counterfactual wins or matched engine trajectories
are inferred. Parent-to-child KL ranges from 0.00000653 to 0.00007066 nats;
mean entropy changes range from −0.003080 to +0.001015 nats. Greedy changes range
from 0.122% to 8.041%, which can reflect small changes breaking prior ties.
Full losses, value errors, gradients, parameter deltas, entropy and checkpoint
hashes are in the update and movement artifacts.

Latest available legacy c3 SHA-256:
`0770e9a2cfa71b01eda7d359bb3be59c320240a2664fd75d9acca481ae689d2a`.
Latest available acceptance c4:
`7f336ad9525fdbbd1a81c8f757b87f6f30322c3ef35ee26d5ce2f5e9d75ee96d`.
Neither is a selected checkpoint. The different trajectory samples and unequal
update counts prevent attributing the observed between-arm movement to eligibility
alone. Changed parameters establish actual learning updates, not improvement.

## Final performance and uncertainty

There are **zero final games and no selected checkpoints**. Acceptance-versus-
legacy and both initialization comparisons are unavailable, including the
predeclared block-bootstrap intervals. Historical win rates are not substituted.
No final-performance improvement or regression can be concluded. Even the
intended full run would represent one training-seed pair, fixed teams/opponents
and unmatched simulator randomness; it would not establish human or all-generation
strength. The premature stop adds unequal update counts and missing selection.

## Audit, budgets and resources

The harness stopped and closed its single-use ledger, retaining its partial
report and `verification.json` with `ok: false`. A separately timed **read-only
partial audit** used 140.845s of the unused 360s reporting allowance (300s internal
deadline), without reopening the stopped ledger. It verified:

- Sealed sampling/label/acceptance audits for all 21 complete cells; freshly
  replayed all 190 decisions in the partial cell. Total sampling evidence covers
  **38,575 decisions**. All partial-cell request/attempt/commitment linkage passed;
  one outcome check remains rejected.
- Both eligibility sets and all seven actual parameter updates, exact parent/
  child hashes, original snapshot use, schedules, provenance and fixed opponents.
- **507 distinct battle identities**, zero overlap with the 3,792 named retained
  identities; no selection/final artifacts or inputs to learning.
- Frozen source and **4,145 required input hashes**, original models and exclusions.
  All **5,086 attempt files** remained unchanged during the read-only audit.
- All recorded server/worker cleanup checks passed; no remaining loopback listener.

This partial audit passing does **not** change the experiment's incomplete status.
No equality check, eligibility condition or scientific setting was changed.

| Phase / check | Allocation | Actual seconds |
|---|---:|---:|
| Offline required-input check | within 120s reserve | 36.111 |
| Startup regressions | within 120s reserve | 2.221 external; 1.39 pytest |
| Live preflight / freeze | 100s | 35.371 |
| Training / updates / cell audits | 1,250s | 571.916 |
| Selection | 500s | not started |
| Final | 1,250s | not started |
| Harness partial reporting | 360s shared reporting reserve | 0.725 |
| Supplemental read-only partial audit | same reporting reserve | 140.845 |

Main process elapsed **608.558s** (external stopwatch 608.691s), with no deadline
overrun. The ledger conservatively charges the full 120s offline reserve, making
its recorded charge 728.558s. Supplemental audit time is reported separately;
combined charge before final closure is **869.403s**, not a rewritten ledger
clock. Read-only closure/aggregation records are retained separately and remain
within the reporting/cleanup reserves. No allocation was borrowed or expanded.

Final closure took 5.004s. Measured reporting/audit/closure time is **146.574s**
against 360s, and the conservative combined charge is **874.407s** against
3,600s. `final-preservation.json` verifies all 5,086 replacement files and all
106 original failed-attempt files unchanged; among the 323 baseline files, only
the intended README/STATUS links changed. `git diff --check` passed. No server
listener remained and every recorded owned-process cleanup check passed.

Measured collection resources: Python CPU **198.203s**, sampled managed-server
CPU **100.469s**, peak sampled Python RSS **337.84 MiB**, peak sampled managed-
server RSS **431.63 MiB**. These are collection windows, not full-workflow CPU
or RSS; optimizer/audit/preflight CPU was not comprehensively measured. The
attempt artifacts total **1,835,521,151 bytes** (about 1.84 GB). Wrapper warnings:
**378 known Wrap/Clamp annotations, zero unexpected warnings**. No paid service,
external ladder, policy tuning or additional game-collecting test was used.

## Commands and artifacts

The user's command had a missing separator before `.venv`; the verified local
Python path was used:

```powershell
. .\scripts\env.ps1
.\.venv\Scripts\python.exe -B -m pytest -q tests/test_eligibility_startup.py -m 'not integration' --junitxml=runs/eligibility-comparison-replacement-review-1/startup-tests.xml
.\.venv\Scripts\python.exe -B diagnostics/eligibility_compare.py --output runs/eligibility-comparison-replacement-1
.\.venv\Scripts\python.exe -B runs/eligibility-comparison-replacement-review-1/audit_partial.py
```

The 24 startup tests passed. The previously verified 523-test offline suite was
not rerun: its repaired source/test hashes still matched. No extra test games.
Git started clean at `5facf7e`; only new result documentation and status links
were edited after collection. No commit or push occurred.

- `runs/eligibility-comparison-replacement-1/`: immutable freeze, source snapshot,
  ledger, raw report, cell records, seven checkpoints, traceback and closure.
- `runs/eligibility-comparison-replacement-review-1/partial-audit.json`: audit
  result and its limits; `attempt-before-audit-hashes.json` lists exact files.
- `retention.json`, `additional-experience.json`, `updates.json`, `movement.json`,
  `partial-cell.json`, `battle-partitions.json`, `observed-summary.json` in that
  review directory: derived read-only accounting and comparisons.
- `readiness.json`, `startup-tests.xml`, `execution-time.json`, `audit-budget.json`
  and console logs in the review directory: actual checks, budget and failure.

Freeze SHA-256: `18e7ce7a6af8a54879195ebf83838f5c1ffa2f5803dbe38a503ecda0a6c51cd1`.
Configuration: `2e576d6d1eb5e862bc3cbf0ea369f1c2d1d5eeef3d742dc285e33db58054ffe3`.
Stopped ledger: `3f37d16e5ed88845a11ed3662741584d08224eca31fb3bf3496f1a4ca158a750`.
Raw report: `a2358f5cf227c784fe3ff49bd11208392e53811db2a8b9ef53d5e7a742044f32`.

The supported conclusion is **more verified eligible experience and actual
outcome-driven updates, without any final battle-performance conclusion**.
The exact remaining blocker is the frozen public-turn/internal-turn terminal
equality requirement for this Endless Battle Clause ending. This task neither
repairs that rule nor authorizes another experiment. All original failed attempts,
unknowns and V6's incomplete acceptance remain preserved.
