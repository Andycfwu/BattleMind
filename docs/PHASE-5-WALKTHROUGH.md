# How a Phase 5 decision works

[Results](PHASE-5-STATUS.md) · [Code path](../src/battlemind/planning/search.py) · [Assumptions](PHASE-5-SEARCH.md)

## Five questions the agent can answer

1. **Which actions can I send?** The [adapter](../src/battlemind/adapter.py) freezes the player's request and maps semantic IDs to that request's commands. A live switch slot and an opponent reveal index have different meanings. The real menu remains authoritative.
2. **Which actions are worth considering?** The [original actor](../src/battlemind/action_policy.py) scores the legal menu. The [tactical reranker](../src/battlemind/tactics.py) combines this preference with damage profiles, knockouts, trades, status, healing and switch risk. It shortlists at most three candidates. When the lead exceeds the maximum possible adjustment, skipping simulation saves work without changing the choice. Unsupported states also keep the tactical result.
3. **How might the other player respond?** The [new classifier](../src/battlemind/planning/models.py) gives probability to eight reply categories. The local [sampler](../src/battlemind/planning/worlds.py) hypothesizes hidden sets and builds a possible response menu for each. It removes impossible categories in that sample and assigns the remaining mass to individual options. In the flat control, every represented class gets the same mass. A sampled opponent action stays fixed across our simultaneous alternatives.
4. **What happens next?** An isolated [pipe](../src/battlemind/planning/bridge.py) sends these synthetic states to [a separate copy of Showdown's rules](../scripts/planning-sim.cjs). A hypothetical knockout may trigger a fixed replacement. The return message contains only a simulated terminal score or that player's next request and observer-channel events. The real battle is never cloned. The value network sees the resulting observation with the same field definitions used at training.
5. **Should this change my action?** For each candidate average the leaf values across hypotheses. Call the tactical leader A. A candidate B receives an adjustment of four times its value advantage over A, limited to ±0.60. A stays at its original score. Take the largest adjusted score, preserving request order on ties. Before submission the adapter resolves that semantic choice against the unchanged live request. The recorded normalized preferences are for inspection. Play is greedy.

## A turn you can defend in an interview

Take the first changed choice in the sealed schedule, selected by order without consulting its outcome. Full-health Jynx (333/333) faced Gengar (100/100 on the public scale) with no moves yet revealed. The imitation player gave Blizzard 44.17% preference and a switch into slot 4 another 40.82%. The tactical model valued Psychic against Gengar. The tree chose Lovely Kiss.

| Option | Imitation preference | Tactical score | First-step mean | After backup | Final score |
|---|---:|---:|---:|---:|---:|
| Psychic | 14.82% | 1.04548 | .56262 | .54827 | 1.04548 |
| Lovely Kiss | 0.16% | .98552 | .61065 | .59589 | **1.17598** |
| Blizzard | 44.17% | .68712 | .55457 | .55457 | .71231 |

The classifier assigned 70.31% to a direct attack, 16.09% to a status move and 12.94% to a switch to an unseen reserve. The planner sampled Thunderbolt twice and Hypnosis once. These are hypothetical replies. A small Monte Carlo sample can miss entire categories. It compared all three of our actions in each of the three worlds. It spent its six second steps on Psychic and Lovely Kiss. The two-step backup reduced both estimates, leaving Lovely Kiss ahead.

Lovely Kiss started .05996 tactical units behind Psychic. The added preference was 4 × (.59589 − .54827), about .19046, comfortably inside the .60 cap. It overtook Psychic. Numeric action scores may exceed one. They are ranking utilities. The backed estimates are on a 0–1 scale and inherit the assumptions of the sampled worlds.

The legal mapping produced `/choose move 1|2` for request 2. Offline evidence verified commitment to `move lovelykiss` and a public move announcement. An announcement alone does not establish a hit. The first step already changed the choice. This example cannot attribute a win to the second step or say how another move would have played out.

Reproduction pointer in `runs/planning-5-1/final/0-test1-gen1-heuristic-plan-tree/` is `decisions.jsonl`, ID `m0:a:r2`, snapshot SHA-256 `0c57569623af695127d35876f48d0dff37792102a23b58119c8fc3cb4d6c755f`. The [cross-check](../diagnostics/phase5_verify.py) also records this example in `checks-verify.json` under `phases.final.search.plan-tree.first_change`.

## What the tree adds

One-step search compares up to three candidates across five hypotheses. The tree initially uses three hypotheses, then spends up to six extra transitions extending selected branches by one turn. Both have a ceiling of 15 joint turns. Values indicate which branches look promising. The prior-weighted exploration bonus gives less-visited alternatives a chance.

A second step costs a first-step sample. If opponent behavior or hidden sets are misspecified, an extra turn can compound the error. The same observed continuation gets the same player action across worlds. The opponent driver follows a fixed preference order filtered by its synthetic menu. No recursive game solving or online optimization runs during a match.

### When a deeper look reverses a choice

In the same game, the first reversal after a second step happened on turn 3. Jynx had 241/333 HP. The opposing Starmie showed 85/100 HP and had revealed no moves. The three hypotheses sampled Blizzard, Thunderbolt and Psychic. The tactical player favored Snorlax. With only the first step, the tree preferred Exeggutor.

| Candidate | Tactical | First-step value | Score after first step | Backed value | Final score |
|---|---:|---:|---:|---:|---:|
| Snorlax, slot 5 | .49464 | .63251 | .49464 | .71005 | **.49464** |
| Exeggutor, slot 4 | .46944 | .67744 | **.64912** | .67744 | .33898 |
| Blizzard | .40170 | .65644 | .49741 | .65196 | .16932 |

The tree considered two possible continuations after bringing in Snorlax. Its rollout player chose Self-Destruct in both. In the three Exeggutor continuations it chose Explosion once and Mega Drain twice. The remaining expansion switched to Snorlax after Blizzard. To reproduce the Snorlax update, start from the mean of three first-step worlds. Replace 65% of each expanded world's original value with its second-step value. The third world stays unchanged.

~~~text
.632515 + .65 × ((.797696 − .688623) + (.797696 − .548897)) / 3 ≈ .710054
~~~

The higher reference value pushed Exeggutor's score below Snorlax. The engine committed `switch 5` and the observer saw Snorlax enter at 523/523. The hypothetical Self-Destruct choices were internal continuations, never orders sent on this turn. A reversal shows the depth affected the ranking. It doesn't tell us whether the switch was optimal.

The retained decision is `m0:a:r6` in the same cell, command `/choose switch 5|6`, snapshot SHA-256 `5682ba86e5dd361c497ed2b258a5b84a8d29d3df6dc5ec8338ac21815d3d7664`. This compares the first and second steps of the same tree, holding its initial samples fixed.

## How the networks learn

The supervised unit is an observer's pre-decision position. The scalar network estimates the eventual game score under the collected mixture. The eight-way network predicts the other player's intended action class when the offline label is supported. It learns attacks, trades, healing, status, setup, other, and switches into either already-revealed or unseen reserves. A verified command may be interrupted before any public announcement.

All decisions from a game and all four games sharing its scheduling block go to the same split. Examples are weighted so long games do not dominate. The [fit](../diagnostics/phase5_fit.py) selects epochs and temperature on validation, then freezes the weights. Seeing the eventual winner as a training label is necessary for the value model. Feeding it to either model at decision time would invalidate the experiment.

The new scalar target gives a draw half credit. The older Phase 2 network predicted an outright win. Comparing their losses across datasets and targets would mix two changes. Phase 5 instead measures full and reduced models on the same rows with the same objective.

## What could go wrong

* **Sampling error.** Three or five possible worlds are a small sample. Shared synthetic randomness makes candidate differences easier to inspect but has no effect on the real room's randomness.
* **Hidden state.** A plausible moveset may be wrong even if every move is legal. Gen 1 effective stats, PP, lock states and status counters may be uncertain. The [gate](../src/battlemind/planning/worlds.py) excludes several hard cases. Remaining approximations are part of the method.
* **Value error.** The network observed play under a particular mix of bots. A legal leaf reached by a new strategy may be rare or missing in those examples. Maximizing noisy estimates can select unusually optimistic errors. A lower validation loss alone does not show better decisions.
* **Evaluation leakage.** Holding out only individual turns would leak related positions. Repeatedly adjusting policies on test games would turn the benchmark into development data. The score comparison uses separate roster packs and a frozen choice.
* **Selection bias.** The reply target requires a genuine choice and verified commitments. A live player cannot see that private eligibility flag. Conditional accuracy can look different from prediction quality across all decisions.

## Where the engineering contribution lives

Showdown implements transitions, poke-env transports requests and PyTorch supplies neural layers and AdamW. Sampling uncertain states, averaging outcomes and PUCT-style allocation are established techniques. BattleMind owns the observation and command contracts, the inference-to-simulation boundary, reply labels, choice trace, intervention controls, deterministic replay and balanced experiment. The interview question worth answering is whether the extra computation buys enough better decisions to justify its cost.

## A defensible résumé description

* Trained CPU PyTorch ensembles on 1,786 games to estimate position value and opponent responses, reducing held-out log loss by 6.6% and 9.4% versus linear baselines.
* Built a Python/Node search pipeline that simulates up to 15 joint turns per decision and audited 315,478 recorded decisions across 3,600 local games. Measured 26 ms p95 decision latency for the tree.

Be ready to explain why the 62.43% score includes half credit for draws and why the +3.32-point margin over tactics remains uncertain. The most revealing failure was the [switch calibration gap](PHASE-5-MODELS.md#where-the-reply-model-breaks-down) against unfamiliar policies.
