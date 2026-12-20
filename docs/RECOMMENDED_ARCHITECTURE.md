# A Gen 1 OU policy that learns which action to take

Research recommendation, 18 December 2026. No implementation, external data
ingestion, live games or training in this audit. See the [component decisions](ARCHITECTURE_COMPARISON.md),
[source audit](METAMON_RESEARCH_AUDIT.md) and [evaluation plan](BENCHMARKING_STRATEGY.md).

## The most important architectural change

Build an independent, compact **policy over the actual legal menu**. Use
external demonstrations as a possible source of preferences, with explicit
uncertainty about what was possible and what the player intended. Use a frozen
Metamon agent as an opponent first. Add computation at decision time only if
an experiment identifies decisions it improves.

The [current value experiment](VALUE-PHASE2.md) estimates the chance of an
outright win from a position under the mix of players that generated it.
Every action has the same input to that model at decision time. Adding that
value to all logits changes nothing. Appending the historical action to the
input would estimate outcomes associated with the behavior policy's choices.
Unobserved alternatives still lack labels. For example, switching a healthy
Chansey into a predicted special attack and keeping a paralyzed active in
play can occur in different situations. Their average outcomes need not
indicate which choice is best in a new situation. Even accurate prediction of
the winner late in a game can coexist with poor turn-one play.

BattleMind already scores variable legal menus in [reinforce.py](../src/battlemind/reinforce.py).
Reuse its action semantics as a baseline. The [actor-step result](ACTOR-STEP-RESULTS.md)
showed parameter movement without demonstrated strength gain. The next
experiment should change the source and density of supervision before buying
more simulated games. Leave historical policies and loaders frozen.

## Proposed boundary

| Path | Input and output | Constraint |
|---|---|---|
| Live BattleMind policy | [DecisionSnapshot](../src/battlemind/schema.py) → structured features → per-candidate logits → semantic ID | Keep [Policy.choose](../src/battlemind/policies.py) and [request resolution](../src/battlemind/adapter.py). The client alone handles the current command and request ID. |
| Offline local examples | Own frozen snapshot and separately verified choice → supervised example | Preserve exact request mask, commitment status and provenance. Keep terminal evidence in a separate table. Preserve [existing exclusions](TRAJECTORY-ELIGIBILITY.md). |
| Offline external examples | Chronological public prefix → next supported public event, or independently established reconstructed choice | Separate schema and loss. Never fabricate a private request or promote a public event to a verified choice. |
| External opponent | Separate pinned environment, own local client → its own order | Same loopback official engine. Freeze automatic downloads, reject unreviewed fallback paths, count invalid actions. A native opponent with a richer visible representation is an external system comparison. |
| Reporting | Sealed decision records and post-game evidence → metrics and sanitized recorded explanations | No call back into either policy. Reuse the [spectator boundary](V7.md). Keep raw external logs, private evidence and checkpoints off HTTP routes. |

### Smallest useful model

1. **Control.** Fit a regularized linear softmax model over action features
   and explicit state–action interactions on previously authorized development
   records only, subject to the existing eligibility contracts. A state-only
   additive term cancels in softmax. Exclude single-option rows from the
   learning metric. Keep forced replacements as their own decision class.
   Imitating an old bot checks the machinery and sets a floor for fidelity.
   It is a poor primary route to surpassing that bot.
2. **Candidate.** Share one small encoder across team members. Represent the
   two active Pokémon separately, pool own and revealed opposing reserves
   separately, and include unknown counts, exposure masks, HP fractions with
   precision flags, displayed boosts, status and revealed moves.
   A [Deep Sets](https://arxiv.org/abs/1703.06114) design avoids depending on
   arbitrary slot order. Never treat an unseen reserve as fainted. Preserve
   meaningful chronology in a separate public-history channel. Initially
   compare no history with the last few public events. Add recurrence or a
   short Transformer only if errors cluster around sequence-dependent choices.
3. **Score once per legal action.** A shared two-layer network takes the
   context, action description and interactions. For moves use identity,
   nominal accuracy, power, type matchup, recovery, status, setup and recoil
   effects where known. For a switch, encode that own target and its matchup.
   Supply an explicit engine-action kind. Keep IDs for lookup, never as
   arbitrary ranks. Use a masked softmax over the request in one vectorized pass.
   An engine action can coexist with switches. Only a singleton has probability
   one by construction. Fail on duplicate IDs, empty menus or nonfinite scores.
4. **Size.** Start around 0.1–1M trainable parameters with 64–128-wide layers
   as a design budget. Measure actual sizes, resident memory and **single**
   decision latency including feature extraction. Compare a larger model
   only if learning curves, held-out errors and resource measurements justify
   it. Keep live inference in process. Use the existing API as a separate
   demonstration and load-test surface. Its [value throughput](VALUE-PHASE2.md)
   cannot predict throughput for a new policy or full games.
5. **Audit.** Store ordered IDs, logits, selected ID, sampler or tie rule,
   model and feature digests and the policy-visible snapshot before sending.
   Test permutation equivariance of scores, remapping IDs with slots, and
   invariance to changed hidden facts, later events and account metadata.
   Present the actual top alternatives, score margins and observed inputs.
   A policy probability is a preference. It is neither a forecast of winning
   after that move nor an explanation of causality.

## Where external data fits

**Pilot the label contract first.** Inspect a small, predeclared, licensed
Gen 1 OU sample after approval. Compare the public raw prefix and matched
parsed side by game ID wherever possible. The [parser](https://github.com/UT-Austin-RPL/metamon/blob/0a00a759c9a4382a2877088d828302ec294a05a5/metamon/backend/replay_parser/backward.py#L247-L297)
fills the observer's own side from a reconstructed team and prioritizes
observed moves, using choice evidence when present for an absent move. A human
knew their own team. A reconstruction informed by later events can still be
wrong and can encode which moves the player happened to use. The [saved output](https://github.com/UT-Austin-RPL/metamon/blob/0a00a759c9a4382a2877088d828302ec294a05a5/metamon/backend/replay_parser/parse_replays.py#L149-L166)
does not preserve all the provenance needed to distinguish these cases.

Use the same battle cutoff for both players. Compute features at the **start
of the decision**, before either simultaneous action is revealed, including
for the slower attacker. Handle a replacement request as a separate boundary.
Truncate the raw log there and check the features against the full-log prefix
projection. Mutate future switches, attacks and winner and require identical
features. Hash canonical battle content to find duplicates. Reject ambiguous
pairing. Discard chat, usernames and ratings from model inputs.

| Evidence available | Permitted pilot target | Main error to measure |
|---|---|---|
| Public actions and a safe prefix only | Predict the next visible move ID or switch-in species from the public perspective of the acting side. Use a fixed event vocabulary, with separate forced/unknown handling. | Omitted actions are correlated with KOs, status, locks and move order. Report missingness by context. A public action model has no private team menu. |
| Reconstructed menus and aligned targets | Optional approximate behavior cloning experiment, independently tagged and compared with prefix-only training. Use only a reviewed subset with auditable feature provenance. | Missing or spurious options, action coverage by category, changes under hindsight tests. Drop this arm if provenance cannot be recovered. |
| Local request and verified choices | Exact-menu cross-entropy on eligible actions, with equal battle weighting. | Narrow behavior, selection bias from exclusions, policies overrepresented in training. |
| Frozen, compatible teacher on identical inputs | Optional soft targets over unambiguously mapped legal actions. | Teacher mismatch, incompatible states and labels, false resource savings from ignoring teacher inference and pretraining. |

For the public-only pilot, learn a prior over announced events. At deployment,
derive the same public fields from the observer snapshot, coarsening own HP to a
supported common precision or dropping it from this channel if parity is uncertain.
Map a legal move to its normalized move name and a legal switch to that own
reserve's species. Score the local menu with
`local_logit(s,a) + λ × log(max(ε, public_prior(event(a) | prefix)))`.
Use a fixed finite floor, a validation-only weight and a zero-weight control.
If the request contains an unsupported option, disable the entire optional prior
for that request and record why. Never suppress a legal option based on a
public label. This is a **ranking feature**. Its normalization over legal
options cannot recover the demonstrator's private policy. Compare against a
simple public frequency prior and report how often the added signal changes a
choice. If transfer is poor, try richer observer-only supervision before
scaling up this corpus.

[Metamon's index mapping](https://github.com/UT-Austin-RPL/metamon/blob/0a00a759c9a4382a2877088d828302ec294a05a5/metamon/interface.py#L666-L791)
uses sorted moves and eligible switch species. Its offline mask is approximate.
Fight and Struggle can alias several move indices. Never copy index 4 to
BattleMind slot 4. Distillation needs a documented semantic mapping, including
handling of ties and missing moves. Only aggregate teacher mass when the
teacher's **full** deterministic mapping to the target distribution has been
verified. Otherwise exclude that example. This does not change the sampled-ID
log probability in an on-policy trajectory. The [wrapper](https://github.com/UT-Austin-RPL/metamon/blob/0a00a759c9a4382a2877088d828302ec294a05a5/metamon/env/wrappers.py#L343-L446)
can substitute a random order and save the agent's index. A file with
states and actions alone cannot prove request-bound acceptance. This is a
source-level risk, not evidence that a specific historical row failed.

## Competing paths and decision gates

| Direction | Value and cost | Decision |
|---|---|---|
| Human imitation | Dense supervision, inexpensive after conversion. Players vary and policy errors change later states, a [known imitation problem](https://proceedings.mlr.press/v15/ross11a.html). | First external experiment. Stop scaling on poor provenance, weak coverage or failure to transfer to fresh games. |
| [Policy distillation](https://arxiv.org/abs/1511.06295) or fine-tuning | Soft targets can convey preferences among plausible alternatives. Teacher queries require the correct observation, historical context and mapping. Fine-tuning inherits a second stack. | Evaluate a frozen [Minikazam](https://github.com/UT-Austin-RPL/metamon/blob/0a00a759c9a4382a2877088d828302ec294a05a5/metamon/rl/pretrained.py#L639-L663) then [TaurosV0](https://github.com/UT-Austin-RPL/metamon/blob/0a00a759c9a4382a2877088d828302ec294a05a5/metamon/rl/pretrained.py#L1279-L1296) if compatible. Compare distillation to equal-data imitation only after proving a teacher advantage. Reserve fine-tuning for a separate upper-bound experiment. |
| Offline RL | [IQL](https://arxiv.org/abs/2110.06169) estimates values on observed actions and extracts a policy through advantage weighting. [CQL](https://arxiv.org/abs/2006.04779) penalizes overly optimistic values. Neither can reconstruct missing actions or terminals. | Choose one later, preferably a small discrete IQL adaptation, only with complete trajectories, behavior diversity and a cloning control. Avoid treating replay gaps as single transitions. |
| Online RL and self-play | [PPO](https://arxiv.org/abs/1707.06347) can optimize actual terminal results after an imitation warm start. Local rollout cost, noisy credit and opponent drift dominate. | Later compare frozen initialization to a trained actor against fixed and archived opponents. Freeze each batch, keep observer-only critic and verified terminal rewards. Track forgetting via cross-play. Defer population training until repeated cycling appears. |
| Opponent and belief models | Distinguish voluntary-switch intent, next public event, and possible hidden sets. A switch probability alone says little about a destination or move. | Use train-only smoothed set frequencies conditioned on reveals, allow unseen alternatives, validate against withheld genuine local targets offline. Ablate the policy with and without the same belief input. Keep V6-style repeated-session adaptation out of the primary unfamiliar-opponent test. |
| Damage and one-turn planning | [Smogon's Gen 1/2 calculator](https://github.com/smogon/damage-calc/blob/0e9ac23b56db87c1ec688a192560b985632fce94/calc/src/mechanics/gen12.ts) can suggest conditional damage ranges. Hidden stats, critical hits, boosts and trapping need separate handling. | First test approximate damage features against the simpler type baseline and pinned Showdown fixtures. Preserve uncertainty. A damage range cannot serve as a full transition model. |
| Expectimax, MCTS or learned dynamics | Simultaneous choices and chance expand the tree rapidly. A planner needs consistent hypothetical states and an evaluator trained for its leaf distribution. | Permit shallow, fixed-budget experiments only after state reconstruction tests. Avoid deep search or a learned simulator until it beats the direct policy per unit time. |

## Search has a high burden of proof

For example, six legal actions, four candidate opponent replies, eight
hypothetical sets and four random outcomes already mean **768 one-turn
branches**. At an illustrative 100 ms deadline that leaves about 130 μs per
branch including setup and evaluation. Batch leaf calls in process and test
end-to-end timing before expanding the tree. At the root, average over the
same inferred hidden situations for each candidate and over a distribution
of simultaneous replies that cannot see our current choice. A robust
alternative solves a simultaneous payoff matrix over those replies. Sequential
minimax that lets the opponent see our chosen move solves a different game.
Avoid optimizing a separate follow-up for each invisible world as if the true
one were revealed. Group indistinguishable public histories.

Only hypothetical states constructed from allowed evidence belong in planning.
Never clone a live server's private battle or RNG. Require differential tests
for ordinary turns, forced replacement, status, lock, recharge, Wrap, Clamp,
Struggle and terminal clauses. Uncovered positions must follow the already
validated direct policy under an explicit, logged gate. Keep official
Showdown as the sole match authority. [pkmn/engine](https://github.com/pkmn/engine/blob/1945d7b2e0d3c09e128dead281b15875f4468b00/README.md)
benchmarks against a **patched** simulator. Its low-level API and compatibility
mode do not establish parity with BattleMind's pin.

## Evidence that should change engineering priorities

- The [2025 paper, §5.4](https://arxiv.org/html/2504.04395v1) reports a
  search-free win over an earlier Foul Play in Gen 1 on the paper's team
  distribution. The [2026 PokéAgent report, Appendix E](https://arxiv.org/html/2603.15563v2)
  describes Gen 1 champion PA-Agent mixing human data with six rounds of
  inter-model data **and selecting teams**. Its [published configuration](https://github.com/PolarisShi/pokeagent/blob/e9ea43ac8e35244dd12a0a42d2e9d72b11c4d3ee/metamon/rl/configs/models/synthetic_multitaskagent_big.gin)
  uses a Transformer and multiple critics. Gen 1 finalist 4thLesson reports
  roughly 1.3–1.4M samples after additional collection. These are useful
  recipes, poor estimates of individual component effects or student budgets.
- Gen 9 winner Foul Play offers a genuine search alternative. Its
  [set sampling](https://github.com/pmariglia/foul-play/blob/8f541f80f91f960603673796559f796b10ccf0fb/fp/search/standard_battles.py#L226-L317)
  builds hypothetical opponents and its [search](https://github.com/pmariglia/foul-play/blob/8f541f80f91f960603673796559f796b10ccf0fb/fp/search/main.py)
  combines weighted visit fractions. The [Rust engine](https://github.com/pmariglia/poke-engine/blob/f7b147f13637ceecc1b0d1e9172ec232af4d45d0/Cargo.toml)
  has a Gen 1 feature. Test it as a separate opponent only after local-only
  operation, generation build, team inputs, time budget and dependencies pass.
  Review [Foul Play's GPLv3](https://github.com/pmariglia/foul-play/blob/8f541f80f91f960603673796559f796b10ccf0fb/LICENSE)
  separately from [poke-engine's MIT license](https://github.com/pmariglia/poke-engine/blob/f7b147f13637ceecc1b0d1e9172ec232af4d45d0/LICENSE).
- [Al Mamun et al., December 2026 preprint, §V](https://arxiv.org/html/2612.08749v1)
  report a +9.8 percentage point main effect for a root prior versus +3.8
  inside search at three seconds in **Gen 4 OU**. They also find hindsight
  greatly inflated a leaf predictor's offline advantage. Several components
  changed in the losing bundle. Neither causal attribution to leakage alone
  nor a Gen 1 effect follows. Test where the model is used.
- [VGC-Bench](https://arxiv.org/abs/2506.10326v3) and [Li's December 2026
  preprint](https://arxiv.org/abs/2612.12357v1) concern doubles. Their evidence
  motivates separating team familiarity, replay popularity and exposure during
  RL. The move spaces and team-preview systems do not transfer directly.
- [Implicit Strategic Optimization, §5 and Appendix D](https://arxiv.org/html/2602.08041v1)
  studies prediction-aware learning including Gen 1. Its language-model
  comparisons do not establish superiority over a matched specialist policy.
  The added reward-model stack is premature here.

**Most defensible research question.** Under a fixed CPU latency and training
budget, how much does a public-only human action prior add to a compact Gen 1
legal-action policy across unfamiliar teams, compared with local supervision
alone and a frequency prior? Report the data discarded, altered decisions,
strength and cost together. A smaller deployed student can still depend on
expensive teacher training. Keep those claims separate. The independent work
is the information boundary, measured transfer, calibrated routing and fair
evaluation. Novelty and competitive standing require evidence.
