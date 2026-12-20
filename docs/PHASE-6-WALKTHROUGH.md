# Inside a Phase 6 decision

[Results](PHASE-6-STATUS.md) · [Model and search rules](PHASE-6-METHOD.md) · [Recorded example](phase6/spotlight.json) · [Roadmap](ML-SYSTEMS-ROADMAP.md)

## See it locally

From the existing BattleMind workspace, run the command below and open [the local replay](http://127.0.0.1:8766/). The default limit is 15 minutes. Ctrl+C stops it sooner.

~~~powershell
.\scripts\start-phase6.ps1
~~~

Pick **turn 7** and open **How Psychic was scored**. On a phone, use the shortcut under the timeline. **Next changed choice** cycles through turns 1, 2, 7 and 13. Turns 4, 5, 12, 29 and 30 have two requests each. Use the decision selector to inspect the second one. The animation seeks to a turn boundary, so selecting a later request on that turn changes only the explanation. The three colors distinguish a direct decision, a search that kept the original action and a search that changed it.

This example is a **loss** against Pressure. A public replay can show a prediction error and a ranking change without telling us whether a different action would have won. The [selection function](../diagnostics/phase6_spotlight.py) took the first verified, completed adaptive game in schedule order with a changed action, alignable public histories and full coverage from the existing local sprite pack. It did not filter on the winner. The first 245 assignments skipped comprise 195 missing one or more local sprites, 40 with no changed choice, nine unalignable projections and one cap. The game is `0-reserve3-pressure-plan-adaptive`, match index 5, in `runs/uncertainty-6-1/balance/untouched/`. It contains 37 player-A decisions on 32 turns, with 15 searches. No new games are required.

## Why choose Psychic over Sleep Powder?

1. **Read the legal menu.** Exeggutor faces Dragonite. The [adapter](../src/battlemind/adapter.py) freezes the observation before the player chooses. It has four moves and three switches here. The [neural and tactical player](../src/battlemind/competitive.py) scores Sleep Powder at 0.742546 and Psychic at 0.738589. These are ranking scores with no probability interpretation.
2. **Use only earlier public events.** The six prior opponent tokens are unable to act, status, attack, replacement, attack and status. Six padding tokens precede them. Four are usable action proxies. [The GRU](../src/battlemind/planning/sequence.py) encodes the ordered events. The frozen base gives switching 21.66%, calibration raises it to 24.51%, and the corrected GRU predicts 36.66%. Model disagreement is 0.01929. The GRU gets `4/7 × (1 − 4 × 0.01929) ≈ 52.73%` weight. Blending the two distributions gives **30.92%** for a switch. That is the forecast before applying a hypothetical legal menu.
3. **Look ahead selectively.** The 0.00396 tactical gap is small. Normalized entropy is 0.501, and the three networks disagree little. [The budget rule](../src/battlemind/planning/adaptive.py) gives this position a second step. The other five options trail too far to simulate. Two candidates × three hypothetical positions give six initial transitions. The [detached engine](../scripts/planning-sim.cjs) resolves those and six follow-ups. Paired candidates share the sampled opponent response in each world. No simulation sees the actual pending action or hidden team. The recorded computation took 23.05 ms for this one decision.
4. **Compare the branches.** The average backed score for Psychic is 0.121553 versus 0.111012 for Sleep Powder. In branches where Psychic does worse, count its shortfall. Else count zero. Averaging gives 0.008856. The penalty is `(0.10 + 0.25 × 0.501032) × 0.008856 ≈ 0.001995`. Subtract that from the value advantage, multiply by four and clip to ±0.60. The resulting bonus of about 0.03419 increases Psychic's ranking score to **0.772776**. Sleep Powder stays at 0.742546. The estimated game scores depend on the sampled worlds, policies and neural model.
5. **Check what happened.** The [runner](../src/battlemind/runner.py) resolves `move:psychic` against that request. The retained commitment matches. The public log shows Dragonite using Agility, followed by Psychic taking Dragonite down to 40/100. The model had put about **2.06%** on the [setup category](../src/battlemind/planning/models.py), which includes Agility. This confident miss is a good reason to check probability quality and playing strength separately. The viewer shows a selected action even if the engine never announces it. On turn 5, Golem chose Rock Slide and fainted before it could use it.

## What a reviewer can verify

The [FastAPI service](../src/battlemind/analysis_room.py) loads just one hash-checked postgame example and the pinned local assets. The [projection](../src/battlemind/planning/display.py) exports only public animation events and a small set of the viewed player's own score fields. Its ranking table contains intended choices after the match. No private opponent request, other player's journal, hypothetical team, model, training data, end log or hidden seed is available through the API.

The page requests a turn over one WebSocket on `127.0.0.1:8766`. Each response contains all the recorded decisions for that turn. One pending request and a latest-turn check keep quick seeks from swapping in a stale explanation. The service checks Host and Origin, limits simultaneous streams, rejects nonexistent turns and serves only preloaded allowlisted paths. `/api/metrics` reports display activity. No inference, game dispatch or optimizer happens on a view. The legacy demo and its selector have separate defaults.

A clean checkout needs the core environment, [locked API packages](../requirements-api.lock) in `.local/value-api` and the existing [viewer asset setup](ARTIFACTS.md). Setup downloads the small pinned official renderer closure and builds it with the local Showdown data. Playback is offline. It requires no model checkpoints, new battles, public account or historical game directory. Code and artwork credit remain with their respective owners. See the [V7 local-use notes](V7.md).

## A defensible interview explanation

“I trained a residual sequence model to improve an existing opponent forecast. When the model has little useful history or its ensemble disagrees, I shrink its weight. I compare legal alternatives under sampled opponent replies using a separate official simulator. That computation is bounded and every recorded decision is replayable. I test forecasting on identical positions and playing strength in separate, balanced matches. I can point to turns where the decision changed, including a loss where the model badly underestimated the actual reply.”

GRUs, temperature scaling, bootstrap intervals and the simulation engine are established methods and infrastructure. BattleMind's work includes constructing valid observer inputs and paired labels, controlling uncertainty and search effort, replaying decisions, measuring transfer, and linking the result to an inspectable recording. Historical cross-battle memory, self-play policy optimization and this supervised within-battle forecast are separate experiments.
