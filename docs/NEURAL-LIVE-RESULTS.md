# Phase 3D.1 | live verification passed

[Plan](NEURAL-LIVE-PLAN.md) · [Single-use driver](../diagnostics/neural_live.py) · [Report](../runs/phase3d1-live-1/result.json) · [Freeze](../runs/phase3d1-live-1/freeze.json) · [Digests](../runs/phase3d1-live-1/hashes.json)

Phase 3D commit 319d07451b7bc8aa7578d0e5709996131ca92500. Original pinned local Showdown, legacy terminal checks, Gen 1 OU, qualification teams 1 and 3 against frozen Gen1HeuristicAgent. Four scheduled, started, completed and verified per arm. Each team appeared in each actual seat once per arm. Single concurrent game. No new training or tuning.

| Agent | W/L/D | Turns | Neural-side requests | Ordinary model / V2 fallback / sole option | Changed ordinary choices vs same-state base |
|---|---:|---:|---:|---:|---:|
| neural-3b | 1/3/0 | 91 | 110 | 86 / 17 / 7 | 0/86 |
| neural-count | 1/2/1 | 102 | 121 | 97 / 19 / 5 | 2/97 |
| neural-history | 0/4/0 | 126 | 146 | 116 / 22 / 8 | 4/116 |

### What changed in live play

The history arm faced Exeggutor with Gengar on turn 11 of match 0 (m0:a:r28). The base preferred Mega Drain (39.06%) over switching to Chansey (20.50%). After the history adjustment the scores normalized to 26.57% and 33.51% respectively. The client sent /choose switch 3|28, the engine committed it and the switch was observed. These are relative ranking weights. The other three changes occurred in the same 59-turn game, so the four changes provide little independent evidence.

In count match 1 on turn 11 (m1:a:r26), the prior changed a switch to Jynx into Psychic. The engine committed Psychic, but a critical Blizzard from Tauros knocked out Exeggutor before it moved. Jynx then entered as a forced replacement. This illustrates exactly why a model of public events can miss real choices. The draw in count match 2 came from a turn-20 Self-Destruct KO of both remaining Snorlax and an official tie.

All 377 neural-side probability vectors and choices reproduced on replay. Their commitments included 268 move choices, 37 voluntary switches, 58 forced replacements and 14 engine actions. Across both players all 748 decisions joined to one submitted record each and matched end-log commitments. Zero unknown commitments. Of those records 64 actions were not announced and 50 were prevented or engine waits. Announcement alone does not prove successful execution. No separate acceptance instrumentation was used.

### Systems checks

All 12 normal terminals verified. Zero invalid actions, warnings, crashes, timeouts, cancellations, caps or retries. Different local server lifetimes reused room names. All 12 run-manifest SHA-256 plus match-index identities and all 12 engine-record hashes were distinct. Do not join on room name alone. The managed servers closed after each block and no Showdown process or port 8000 listener remained.

Driver elapsed 34.30 s including hashes, excluding interpreter startup/imports and subsequent independent checks. Managed runner windows totaled 14.89 s. Peak sampled Python RSS was 406.3 MiB and server RSS 426.3 MiB. All 95 inventory files verified. Report SHA-256 6587b3abcb9899e9874e78543e56456aebc756fb81767b680156a019e18018bf. Retained local evidence remains ignored.

~~~powershell
. .\scripts\env.ps1
$env:PYTHONPATH=".local/event-deps;.local/value-api;.local/value-deps"
.\.venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider tests/test_competitive.py tests/test_player_boundary.py tests/test_reporting.py tests/test_labels.py
.\.venv\Scripts\python.exe -B diagnostics/neural_live.py
~~~

31 offline tests passed. The live allocation is consumed. The four losses for history are a negative observation. The small sample, shared team pair, single familiar opponent and unmatched engine randomness prevent a ranking. Neither live transport success nor a modified action establishes a win benefit. A larger comparison needs its own budget and unchanged controls.
