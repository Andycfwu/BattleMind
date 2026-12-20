# Explaining BattleMind in an interview

[Campaign results](PHASE-3E-TO-4C-STATUS.md) · [Final comparison](COMPETITIVE-FINAL-RESULTS.md) · [System overview](PROJECT.md)

## The question worth opening with

**Can a policy be excellent at predicting a choice and still make bad decisions?** Yes. A neural ensemble reached 93% top-choice agreement with a mix of previous bots on ordinary validation menus, weighted by game then side. In its 96 games in the first benchmark it won just 37 against two local references. Those numbers measure different things. A model that copies behavior can faithfully repeat a bad trade.

**A 30-second project explanation.** I built a Gen 1 OU player that combines learned preferences with game mechanics, an estimate of future value and uncertainty about unrevealed moves. I froze it and compared it with the original neural model on the same balanced schedule. Over 960 local games against two reference policies, the new system raised game score from 40.21% to 56.35%. The main lesson was that better predictions only matter for play when they change a decision. Tactics showed a clear benefit. The incremental battle value of the other two layers is unresolved.

A good project story starts with an example. On turn 15 in [one 4A game](COMPETITIVE-4A-RESULTS.md), Gengar had 118/323 HP. The opponent's Tauros showed 19/100. The original model put 99.34% on Explosion and 0.66% on Thunderbolt. Both cleared the modeled knockout threshold, but Explosion sacrifices Gengar.

| What the agent compared | Explosion | Thunderbolt |
|---|---:|---:|
| Imitation preference | .99336 | .00663 |
| Neutral damage range on hit | 194–443 | 103–237 |
| Lower KO estimate if uninterrupted against a staying target | 255/256 | 255/256 |
| Tactical utility before prior | .565 | 1.302 |
| Utility + .42 × preference | .982 | **1.305** |

The player selected `move:thunderbolt`. The request mapped it to `/choose move 2|40`. The journal, engine input 36 and public move announcement agreed. A neutral speed tie, a switch or a miss can still spoil the plan. We cannot replay the unchosen branch and claim a saved game. To check the example locally, find `m0:a:r40` under `runs/competitive-3e-4c-1/4a/0-qualification-learned-score-neural-tactical/`.

## Draw this architecture

~~~mermaid
flowchart TD
  PS[Local official Showdown] -->|one player request and public history| S[Immutable DecisionSnapshot]
  S --> A[Legal menu and neural action prior]
  S --> T[Conditional damage and tactical utility]
  S --> V[Switch proxy and projected value changes]
  S --> H[Public move co-occurrences and incoming risk]
  A --> R[Rank legal actions]
  T --> R
  V --> R
  H --> R
  R -->|semantic ID| M[Resolve with current request mapping]
  M -->|submit to local server| PS
  M --> J[Separate per-player journals]
  PS -->|only after battle| E[Terminal and input evidence]
  J --> X[Offline audit]
  E --> X
  X --> D[Prediction metrics and game scores]
~~~

Follow [the request handler](../src/battlemind/runner.py) into [the adapter](../src/battlemind/adapter.py), [policy](../src/battlemind/competitive.py) and [guided decision](../src/battlemind/guided.py). The policy sees a frozen pre-decision value. Each actor receives its own team, revealed opponents, public history and the actual menu with legal switches. Unseen moves remain unknown. The runner retains the command mapping. A request ID belongs to one player. Never pair the two players by request ID alone.

## ML | Five questions with different labels

| Question | Supervision or assumption | What it can change |
|---|---|---|
| Which action would an earlier bot choose? | [3B](ACTION-NEURAL.md), verified local decisions | Initial legal preference |
| Which event is likely to be visible? | [3C.2](HUMAN-SCALE.md), public human events | Alternative priors compared in 3E, excluded from the final player |
| Is an opponent likely to switch? | [V4](MILESTONE4.md), verified voluntary switches with a genuine choice | Shrinks stay-based estimates |
| How often did the observer win from positions like this? | [Phase 2](VALUE-PHASE2.md), outright terminal outcomes | Bounded projected value changes |
| Which move might occupy a remaining slot? | [4C](COMPETITIVE-4C-PLAN.md), co-occurrence in public human records | Estimated risk to active or switch-in |

**Imitation.** The [actor](../src/battlemind/action_policy.py) shares a 32-unit Pokémon encoder across each team, pools reserves and scores actions with shared parameters. A switch receives its target's vector. The softmax denominator uses only the legal alternatives. Three networks with 114,673 parameters each average their probability vectors. Training used 5,694 ordinary decisions from 108 local games. Another 36 games supplied 1,966 validation choices. All turns and both perspectives stay together. Action log loss fell from .283 for the linear model to .260, but the paired interval included zero. A singleton is automatic. The base routes ambiguous, forced and engine choices explicitly to the heuristic when needed.

**Tactics.** [Damage profiles](../src/battlemind/damage.py) enumerate 39 integer rolls for a normal and a critical hit. Mix by base-speed critical threshold and accuracy. Preserve the Gen 1 type split, integer order and special cases. Under a neutral level-100 max-investment assumption Tauros has 353 HP. A display of 19/100 is consistent with 64–67 HP under that assumption. Even the minimum modeled Thunderbolt roll clears 67. The actual opponent's HP and effective stats remain hidden. The code never writes those estimates into the observation. Boosts, trapping, paralysis, screens and interruptions limit reliability. [Tests](../tests/test_tactics.py) invert the HP display, check immunities and guard critical boundaries. Detached official engine probes covered 2,448 distinct neutral profiles. This covers a specific calculation under specified conditions, far short of a complete battle simulator.

**Why the mix works.** In ordinary supported positions, [utility](../src/battlemind/tactics.py) includes useful damage, a knockout bonus, recharge or sacrifice costs, recovery, status, switch pressure and risk. The .42 prior coefficient limits how far imitation can override tactical evidence. Special menus with supported replacements or impaired waits can rely on utility alone. Unsupported tactical menus keep the base route. The final player uses

~~~text
tactical score = utility + 0.42 × imitation preference
total score    = tactical score + bounded value adjustment − hidden threat cost
choice         = first maximum in legal request order
~~~

The weights displayed by the guided agent come from a temperature-.25 softmax of scores for inspection. Selection is deterministic. A weight of .8 is neither a sampled likelihood of play nor an 80% chance of winning.

**Value.** Cloning the live simulator would copy private data. Instead, [the one-step approximation](../src/battlemind/projection.py) edits copies of 40 visible features. It splits supported hits into a KO and average nonlethal damage, approximates recovery and compares a switch under pressure with one without. One CPU batch evaluates these variants and the current position. For each of three frozen networks, sum each supported branch's probability times its value change. Unknown destinations and unsupported effects contribute zero change. Scale the mean by twice the estimated stay probability, divide by one plus four times the across-network standard deviation, and clip to ±.24. Disagreement is a caution signal. Projection errors can be shared by all models.

The value model learned from 72 games. Material alone beat it on log loss in three early comparisons. It can also double-count damage already scored by tactics. A projected position may retain the old menu and history or omit a replacement. Good predictions on actual positions do not validate the ordering of imagined successors.

**Hidden moves.** We reused [Metamon](https://arxiv.org/abs/2504.04395) public evidence from a [pinned, noncommercial dataset](https://huggingface.co/datasets/jakegrigsby/metamon-parsed-replays/tree/7d82b873647dee35a62e7b63cd253e5d273cbe87) under [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/). The earlier 7,760 paired replays contained 726,323 corroborated events. Only the fit partition contributed to [the new aggregate model](../diagnostics/prepare_move_beliefs.py), giving 62,452 records of publicly revealed move sets. Rarely used moves and Pokémon knocked out early are underrepresented. No human identity or pretrained Metamon policy enters play.

[Start from species frequencies](../src/battlemind/move_belief.py), remove announced names and check candidates against the official single-move support catalog. Favor names observed alongside the revealed set, with 20 prior counts to soften sparse estimates. Reserve at least 1% for unknowns. With three empty slots a given name can fill at most one, so its probability for a uniformly drawn slot cannot exceed ⅓. This marginal is different from the probability of having a move somewhere or using it next. We do not sample fictional private teams.

### A real close call

At `4c/0-original-learned-score-neural-belief`, `m2:a:r13`, Alakazam was at 224/313. Starmie had shown Surf and was paralyzed. Here are the top two candidates at the final comparison stage.

| Stage | Recover | Switch to Chansey |
|---|---:|---:|
| 3B preference | .000010 | .992082 |
| Tactical score | .469174 | .555089 |
| Value adjustment | +.077662 | −.021378 |
| With value | .546836 | .533712 |
| With value and species frequency risk | .506363 | **.507020** |
| With value and conditional risk | **.517276** | .516642 |

The last two rows are alternative penalties on the same value scores. Only conditional ran live. Recover was committed and announced. The margins show why changing a probability usually has little effect. Among 15,428 supported 4C menus, changing only how the hidden slots were estimated changed the choice nine times. Even on 11,963 menus with a reveal the rate was just .075%. The model knows more about potential threats than it can use. Most stay actions receive the same cost. That cancels when ranking them against one another.

## Systems | Explain why a reviewer can trust the result

1. **Separate authority from inference.** Showdown owns the rules and legal requests. The player sees a snapshot. The [runner](../src/battlemind/runner.py) resolves a semantic ID against that request and writes per-player journals. Never give the other journal, outcome, checkpoint path, team assignment or simulator seed to a policy.
2. **Separate intention, commitment and execution.** After play, [the recorder](../src/battlemind/labels.py) matches each side's command to its exact next engine input. A mismatch makes the suffix unknown. A chosen attack can be stopped before announcement. A move announcement alone does not prove a hit. The [terminal audit](../src/battlemind/terminal_evidence.py) addresses a different question, whether to count a result.
3. **Replay the decision.** Load only compatible weights and frozen observations, rebuild the entire score trace and legal command, compare with the recorded choice and detect tampering. [Tests](../tests/test_projection.py) cover frozen weights and projected features. [Chronology checks](../tests/test_belief_evaluation.py) reject a future event. A verified replay reproduces an action. Showdown's independent randomness prevents a claim about repeating the match.
4. **Protect the experiment.** The [budget supervisor](../diagnostics/competitive_budget.py) locks the ledger, charges a slot before dispatch, monitors time and process-tree resources and preserves failures. The [driver](../src/battlemind/comparison.py) checks 24-game cells and hashes both the source and outputs. The [cross-check](../diagnostics/campaign_audit.py) compares actual engine hashes, manifest plus match indices, roles, seeds and counts across phases. All model files and underlying data stay local.
5. **Keep failures visible.** A double freeze in 4B reached the turn limit. Shutdown could race the final room leave. We kept the cap unscored, preserved the failed job, added a bounded callback drain, re-audited all 432 existing slots and ran only 144 untouched slots. [The repair](COMPETITIVE-4B-CLEANUP.md) is specific to that development failure. No retry or final restart.

A useful implementation detail for an SWE interview is that inference runs in process. One CPU thread and one batched evaluation of hypothetical features avoid network serialization in the decision path. The [FastAPI service](VALUE-PHASE2.md) separately benchmarks position inference. Policy-call latency includes encoding and selection, excludes transport, simulator, logging and offline verification. Peak process-tree RSS can double-count shared pages and miss brief peaks.

## How to defend the statistics

Each four-team pack gives six unordered pairs. For every pair reverse both team assignments and challenger positions, then check actual seats. That gives 24 games. The final crosses two packs, two opponents, two policies and five fresh cycles. A game is scored 1, ½ or 0 for win, draw or loss. A cap has no score. Compare the two policies' scores within each opponent and pack, then weight all four groups equally.

[Resample](../src/battlemind/comparison_stats.py) corresponding four-game blocks in both arms, within each group, 10,000 times. The 2.5th and 97.5th percentiles describe the uncertainty of the difference under this schedule. Correspondence means the same assignments. The simulator can roll different hits or misses. A long game is one outcome even if it contributes hundreds of neural predictions. Repeated use of the same teams and related opponents limits external validity. Show the leave-one-pair-out range as a sensitivity check. Never claim the interval measures uncertainty over all human strategies.

| Interview challenge | Defensible answer |
|---|---|
| Why not train a much larger network? | 108 local imitation games and 72 position-training games offer limited independent supervision. The main observed failures involved ignoring known consequences. Conditional mechanics made those consequences testable without more labels. |
| Why not imitate the humans directly? | A selected action can be blocked before announcement. Copy effects can reveal a move the Pokémon never equipped. The original private alternatives are incomplete. We used observable events and move co-occurrences with explicit targets. |
| Why not simulate every possible reply? | A live state copy exposes hidden information. Independently generated private states would need validated joint distributions and a compute budget. The single-step approximation has a much narrower claim. |
| What is the biggest ML limitation? | We can label observed positions and matchups. We do not have unbiased action values for the alternatives a policy never tried. |
| Why can a stronger predictor fail to win? | It may improve predictions only for irrelevant actions. Even meaningful score changes must exceed the margin between the two highest options before play changes. |
| What would falsify the strength claim? | A failure to reproduce a gain over the frozen control under a fresh, balanced benchmark would undermine transfer. The current result is conditional on the panel. |

## Attribution and ownership

Official [Showdown](https://github.com/smogon/pokemon-showdown/tree/2f5b273925862ac242b419086c1e7a8868b51da1) resolves battles, [poke-env](https://github.com/hsahovic/poke-env/tree/a8810dae2cd1ef10fb74700e0a3cb3b10d1d3b25) provides the client and static tables, and PyTorch and NumPy provide numerical tools. Softmax imitation, value regression, count smoothing, ensembling and block resampling are established techniques. BattleMind's work is the observer and command boundary, data filters and verification, menu encoding, model comparisons, conditional mechanics adapter, uncertainty-aware scoring, decision replay, budgeted schedule and causal limits placed on the results. No claim of inventing those statistical methods or achieving a public rating.

## What to put on a résumé

Use the first bullet and choose a second for the role. Be ready to defend each number from the [aggregate blocks](COMPETITIVE-FINAL-RESULTS.md), [campaign audit](PHASE-3E-TO-4C-STATUS.md) or [development evidence](COMPETITIVE-4C-RESULTS.md).

* Built a PyTorch Gen 1 battle agent combining neural action ranking with engine-validated tactics, improving draw-adjusted score by **16.15 percentage points** over a frozen neural baseline in a balanced **960-game** local evaluation.
* ML focus — Modeled unrevealed move slots from **62,452** public move-set observations, reducing log loss from **1.712 to 1.637** across 12,995 eligible local reveal windows versus species frequencies.
* Systems focus — Engineered a bounded evaluation pipeline with per-player journals, hash-checked artifacts and deterministic replay of **118,769** neural decisions. Measured **3.29 ms p95** CPU policy latency for the integrated agent.

Practice explaining the two decisions above without referring to code. Then walk from `Agent.act` to `decide` to `resolve_action`, and explain exactly which data first becomes available **after** play. If you can also explain the cap and why the strongest-looking development arm did not replace the frozen final candidate, you can defend the research and the engineering together.
