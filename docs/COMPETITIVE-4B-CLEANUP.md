# 4B | Development shutdown repair and the six untouched cells

This is an addendum to the [original plan](COMPETITIVE-4B-PLAN.md), under the user's development defect allowance. The original job stopped on an adapter exception during cell 18's audit. Preserve its directory, failure, logs and the stopped ledger snapshot. At stop 432 of 576 requests had been made, 431 games completed, one hit the cap, 408 results were through the full audit and 23 awaited review. No final games used.

## Evidence and cause

In `4b/1-original-learned-score-neural-3b`, match index 16, both actives were frozen. All 608 intentions were verified. Turn 301 tripped the existing 300-turn guard. The engine recorded a forfeit, both callbacks recorded the cleanup result, then player A logged `ConnectionClosedOK` with code 1000 on both halves. No more submissions. This game stays truncated, with null winner and no credit. The following seven games had already finished by the post-cell audit.

In installed poke-env 0.16.1, `player/player.py` lines 368–383 call the terminal callback before awaiting the final room leave. `ps_client/ps_client.py` lines 233–234 and 259–263 close the socket separately from message tasks. The old comparison cleanup sent forfeits and started socket shutdown without waiting for those tasks. That order permits the observed race. The event alone cannot prove the precise failed send.

## Narrow repair

For a comparison cap, send a single successful cleanup forfeit and give both callbacks and in-flight handlers two seconds to drain before closing. A real failure stays fatal. No new adapter exception is accepted. Recheck the original inventory `c74de6b724a37833a20e5f39ed54cedefbca0209de0a45b472394fd3bfa083c4` and ledger snapshot `1fed187b03730ea1d5e3181ac5ffef1444a331a68b58487b7b9c5d16c76b1a23`. Isolate only the pinned post-terminal close for auditing the **other** games. Replay every earlier decision and verify the exact 432-slot prefix, 17 previous reports, original configuration, frozen artifacts and unchanged policy sources before launching any server. No change to training exclusions or outcome criteria.

Use a new single-use `4b-balance` directory, never reopen the failed run for writing. Only the six original yet-unrequested qualification cells of cycle 1 are eligible, in the same reversed order and with the same opposing seats, seed 4201, teams, controls and utilities. The 144 slots and 1,200 second job limit come out of the existing 4B reservation. No new or replayed slots. Capture both inventories and report a single development comparison, with the interruption and missing-score bounds explicit. The matched value vs tactical contrast does not include the capped control. Other controls may have incomplete denominators. Stop if any check fails. No general restart facility.

~~~powershell
. .\scripts\env.ps1
.\.venv\Scripts\python.exe -B diagnostics/competitive_budget.py 4b balance 1200
~~~

Use the Python paths and CPU thread limits in the [shared protocol](COMPETITIVE-RESEARCH.md).
