# 4A | Conditional Gen 1 tactics

[Plan and source review](COMPETITIVE-4A-PLAN.md) · [Damage profiles](../src/battlemind/damage.py) · [Utility](../src/battlemind/tactics.py) · [Policy](../src/battlemind/guided.py)

**Tactical minus 3B was +21.88 score points, 95% block interval [+12.50,+31.25].** Both cycles finished, 48 matched four-game blocks per arm. The V2 original/qualification differences were +20.83/+31.25 points and V5 +19.79/+15.63. This clears the five-point margin on this development panel. The experiment changes a group of rules together. We cannot attribute the effect to damage alone, predict a human rating or assume unseen-team transfer.

| Arm | W/L/D of 192 | Score | Win % [Wilson 95%] | V2 | V5 | Original | Qualification | Mean turns | p50 / p95 / p99 ms |
|---|---|---:|---|---|---|---|---|---:|---|
| 3B | 71/118/3 | 37.76% | 36.98 [30.47,44.00] | 36/58/2 | 35/60/1 | 41/52/3 | 30/66/0 | 37.45 | 1.51 / 2.04 / 2.41 |
| Tactical | 114/77/1 | 59.64% | 59.38 [52.31,66.07] | 62/34/0 | 52/43/1 | 62/34/0 | 52/43/1 | 37.09 | 1.67 / 2.31 / 2.86 |

## Decision quality

* The detached [oracle](../diagnostics/tactical_oracle.cjs) checked 79 species/move pairs × 16 targets, including 432 status rows. No mismatch in 1,264 cases for neutral HP, ordered single-hit 39-roll arrays for normal and critical attacks, critical thresholds and accuracy gates. No game started. These checks do not certify secondary effects, modified stats, multihit count probabilities or response modeling.
* On all **same 3E snapshots**, 3B would pass up 534/1,945 non-sacrifice finishing attacks with conditional low KO bound ≥.85. The tactical scorer passed 96. It changed 3,870/12,617 decisions including 3,097 ordinary choices. These indicators use its own assumptions. They cannot establish causal gains.
* In live 4A tactical play 1,963/7,873 decisions differed from base, 1,628/6,402 ordinary. Of 989 finishing opportunities on those menus, 3B would pass 216, tactical passed 41. In `4a/0-qualification-learned-score-neural-tactical`, decision `m0:a:r40`, Gengar preferred Thunderbolt (1.305) over Explosion (.982), reversing the clone. The attack's conditional low KO bound was 255/256. That excludes switching and interruption.
* Tactical passed 751 requests through unchanged (559 singletons, 130 forced, 62 engine). It switched on 320/6,402 ordinary requests versus 557/6,357. Disabled stays with awake alternatives were 12/140 versus 247/332, including 3B's frozen Rhydon waiting against Tauros in `0-original-gen1-heuristic-neural-3b`, `m0:a:r20`. Different trajectories affect these denominators.
* For 11,221/42,882 scored tactical entries there was no supported revealed threat. 5,602 entries carried reduced reliability. The player can waste turns, ignore a dangerous hidden move, or sacrifice a useful reserve. It makes no claim of knowing live stats, PP on hidden moves, exact sleep counters or the consequences of a full turn.

## Checks and artifacts

All 384 requests completed and scored. All 31,837 commitments matched, all 15,921 neural decisions and tactical traces replayed. The 1,781 inventory entries rehashed, 288 earlier identities disjoint. No invalid actions, unknown labels, warnings, caps, quarantines, timeouts, crashes or cancellations. No remaining port 8000 listener or Showdown processes. The live job took 284.43 s, 252.31 sampled CPU s, peak process-tree RSS 1,034 MiB and 829.5 MiB on disk. Policy time was 10.91 s vs 12.16 s (6.64 vs 9.42 points per inference second). Total phase 377.16 s. No GPU training.

After 3E, tightened pre-dispatch accounting, explicitly separated scored and raw draws, checked cleanup even on caps, and required corroboration before quarantining clause records. The 3E evidence had none of these failures. Prior records are unchanged. The overview score in JSON pools completed records. Primary contrasts average scores equally over the four fixed strata. They coincide with complete play.

Under `runs/competitive-3e-4c-1/` the following SHA-256s identify the evidence.

| Artifact | Digest |
|---|---|
| oracle1.json | `52e6f86700cc3d6806ed013fa743a0691ae6039ceaa2419e60cc8ce9ea9a8838` |
| 3e-menus.json | `310ae02f5e2eb25b95d8c81b04024086e66d93f01dd444da89b6518f7e645613` |
| 4a/freeze.json | `b8259ac77534a5aa631bdc6338bb49e2b85ff9f2bd921b10fdfbc5bfe06803f7` |
| 4a/metrics.json | `706e982fc386354f270b81155163a3656a86670b6f6fafe35b9958841e38f452` |
| 4a/hashes.json | `ca03018516b8a6ee8db86d91e9452b752684e188c69f2a53eaf327a11df8df11` |

The following are recorded invocations after the [shared environment](COMPETITIVE-RESEARCH.md), with fresh names required. The consumed collection cannot be repeated. 50 focused checks, then 691 offline tests passed with 14 integration tests deselected and one existing deprecation.

~~~powershell
. .\scripts\env.ps1
$py = ".\.venv\Scripts\python.exe"
& $py -B diagnostics/competitive_budget.py 4a oracle1 180 diagnostics/check_tactical.py --output runs/competitive-3e-4c-1/oracle1.json
& $py -B diagnostics/competitive_budget.py 4a focused 300 -m pytest -q -p no:cacheprovider -m "not integration" --tb=short tests/test_tactics.py tests/test_comparison.py tests/test_competitive.py tests/test_player_boundary.py
& $py -B diagnostics/competitive_budget.py 4a menus 400 diagnostics/decision_review.py --phase 3e --output runs/competitive-3e-4c-1/3e-menus.json
& $py -B diagnostics/competitive_budget.py 4a offline 360 -m pytest -q -p no:cacheprovider -m "not integration" --tb=short
& $py -B diagnostics/competitive_budget.py 4a collect 2700
& $py -B diagnostics/competitive_budget.py 4a report 200 diagnostics/competition_summary.py 4a
~~~
