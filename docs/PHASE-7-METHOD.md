# Phase 7 | How to explain the switch model

[Plan and stop criteria](PHASE-7-PLAN.md) · [Development results](PHASE-7-STATUS.md) · [Roadmap](ML-SYSTEMS-ROADMAP.md)

## What does the prediction mean?

At an ordinary request, imagine two questions. **Will the opponent switch?** If so, did the observer already see the replacement? If the opponent stays, what kind of move did they choose? The first question has two outcomes. The follow-up has two possible switch types or six possible move families.

We can only label the first question reliably for a subset of requests. The observer must have a frozen pre-decision snapshot. Both players must have verified, adjacent commitments on the same turn of a verified completed game. The opponent must have had a genuine choice between a move and a switch. The [offline label join](../diagnostics/phase7_data.py) can check these facts after the game. The policy cannot. This is a forecast conditional on a real choice being available. Applying it in search when that condition is unknown is an approximation.

## What information does the network use?

- The original [61 features](../src/battlemind/planning/models.py) describe the visible position, including our own moves. HP stays at the precision supplied by the engine. A displayed stage does not determine an effective stat.
- [24 extra inputs](../src/battlemind/planning/switching.py) include turn bands, entrances, counts and recent event types from the preceding 12 public turns, visible bench alternatives and how much attack pressure the **other side has seen from our current active**. For example, a player deciding whether to switch away from us may not know about our strongest attack until we reveal it.
- A public event is a proxy. A replacement after a faint, an interrupted turn, an unannounced action and an ambiguous lock are distinct from a visible voluntary switch. Prior exposure includes only earlier announcements by the current own slot. The estimated pressure on a revealed reserve uses the existing neutral profile, never a private opponent moveset. Unseen alternatives have no fabricated matchup score. A healthy-looking reserve might still be unavailable.
- No username, bot identity, run ID, outcome, private availability flag, target or postgame evidence enters the network. Nothing carries into another game. The state control retains the original two recent switch flags and zeroes all 24 new features. It tests the extra information as a group.

## How does it learn?

Each network maps 85 inputs through 32 and 16 SiLU hidden units to a single logit. Three independently seeded networks form each ensemble. The optimizer minimizes binary cross-entropy. Each game gets equal weight, then each represented observer in a game and each of their eligible decisions. A long game cannot dominate simply by producing more examples. The [trainer](../diagnostics/phase7_fit.py) keeps the epoch with the lowest validation loss per seed, averages logits and chooses temperature and offset on separate calibration games. The state and public networks use identical splits and optimization settings. No gameplay rewards or reinforcement learning are involved.

Let q be the old eight-way forecast and s the calibrated probability of a voluntary switch. The [factorization](../src/battlemind/planning/switching.py) computes

~~~text
p(i) = s       × q(i) / sum(q[0:2])   for a known or newly revealed switch
p(i) = (1 − s) × q(i) / sum(q[2:8])   for a move
~~~

The two switch types keep their old relative odds. So do the six move families. If the old prediction has 12% known and 8% new switches, it favors a known destination 60 to 40. A new switch estimate of 5% yields 3% and 2%, leaving 95% for moves. This is arithmetic, not a measured game. Zero branch mass is an error. The head limits finite probabilities to [0.000001, 0.999999].

Holding the conditional distributions fixed has a useful implication. Before tiny numeric safety floors, the change in eight-way log loss equals the change in binary log loss for the same target. The joint-loss check catches a tradeoff with Brier score. It does not independently establish that the system got better at distinguishing attacks from recovery.

## How does the experiment isolate the effect?

The [panel worker](../diagnostics/phase7_panel.py) runs **the same tactical observer** against five references. The candidate never controls those games. The new [replay check](../diagnostics/phase7_replay.py) compares two searches on exactly the same original observer snapshots. Each receives its own call to the tactical player, the same official detached engine, the same public priors and the same deterministic world sampling scheme. Only the switch probability at the root changes. In particular the compute budget and downside cost still use the original Phase 6 entropy and disagreement. The selected leaf can change, as can the number of useful continuations within the cap.

There are three ways that a better forecast can have little playing effect. Search bypasses unsupported positions. The synthetic menu can mask out response families. Even a different root distribution can produce the same two or three sampled replies, or fail to overturn a clear action ranking. A difference between sampled reply histograms proves a difference in samples. Equal histograms alone do not prove that each hypothetical world got the same reply.

The [portable comparison](../diagnostics/phase7_results.py) operates on sums of game means for four-game team/side blocks. It resamples those blocks together across every variant. A second estimate groups the same team pair across opponents. These intervals describe a fixed panel with shared rosters. No independent human, unseen-team or new-opponent claim follows from these games.
