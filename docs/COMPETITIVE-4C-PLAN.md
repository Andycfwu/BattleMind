# 4C | What is left in an opponent's move slots?

[Common protocol](COMPETITIVE-RESEARCH.md) · [Public-event extraction](HUMAN-SCALE.md) · [Value guidance](COMPETITIVE-4B-PLAN.md)

**Question.** Do public co-occurrences improve predictions of one uniformly drawn unrevealed move slot beyond public species frequencies? Does the associated change in threat estimates help choose an action? Possession, announcement and next-turn intent are three different targets.

## Source and split

Use the original [Metamon parsed replays](https://huggingface.co/datasets/jakegrigsby/metamon-parsed-replays/tree/7d82b873647dee35a62e7b63cd253e5d273cbe87), Jake Grigsby et al., [paper](https://arxiv.org/abs/2504.04395), [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/). Local noncommercial research. No new download or redistribution. Reconstruct the pinned 192 MiB slice and exact paired event stream. Retain one distinct corroborated public move set per actor per side per game, never merge opposite sides in mirrors. Drop unsupported decoder games, copy-risk views, invalid IDs, empty or oversized sets. Keep fit (5,973 games before filtering) and check (1,086) separate and exclude validation, original pilot and quarantined games. Never use raw player attributes or reconstructed private menus in the model. Record censoring. A full set of four distinct corroborated moves is a selected subset of active, long-lived Pokémon. Unobserved moves on partial records are unknown. Use partial records as evidence only for the moves actually seen.

## Model and pilot comparisons

At a snapshot, take the active opponent's public species and set R of distinct revealed moves. Drop engine waits. Abstain for ambiguous copies, incompatible reveals, no active, exhausted support or four known moves. Assume four distinct equipped slots as in the validated local pool. For each species, restrict to single-move support from the pinned Gen 1 OU validator on neutral synthetic sets. This eliminates individually impossible or prohibited moves without claiming joint legality. Enumerate the legal public catalog independently of the eight team files.

* **Global comparator.** Smooth global public occurrence counts with one unit per supported name and restrict to species-compatible names outside R.
* **Species comparator.** Use species-level occurrences of each remaining move plus 20 total prior counts distributed as the global comparator.
* **Conditional.** When R is nonempty, take occurrences of unobserved names on actor records containing all of R and shrink with 20 prior counts from the species comparator. At cold start the two coincide. No adjustment learned from development outcomes. Never penalize non-use as proof that a move is absent.
* Reserve 1% probability for unknowns and cap each named move at 1/(4−|R|), redistributing excess proportionally among remaining names and unknown. Abstention stays explicit. This is a marginal distribution. We do not sample independent moves and call them a complete legal set.

Offline truth comes from legal local sets **only for scoring**. Mask each subset of sizes 0–3 uniformly within reveal count and report each count equally per original slot. Report original, unchanged qualification sets and qualification sets absent from the original pack separately. No local pack is fitted. Both packs were used in development. Compare to the separate human check's fully revealed actor records with the same masking. These are censored public sequences. Also score the first snapshot for each visible active species and reveal count within each fresh game against the audited reference's static set. Ignore subsequent identical windows. Require monotonically increasing reveal sets and public availability before all inputs. Report eligibility, abstention, unseen target name frequency and support by reveal count. Never feed the scoring truth into the posterior or use later announcements as earlier evidence.

For hidden set H and probabilities p, compute mean −log p(m) over H with a 1e−12 floor, multiclass Brier 1+Σp²−2 mean_H p(m), and expected top-1/3/5 hit fraction |H ∩ top-k|/|H|. Calibration compares highest named probability to fractional hits in five bins with support. Report conditional minus species on the same examples. Pair all masks of a team in a team bootstrap (eight clusters, descriptive). Human aggregate checks and actual menu summaries are descriptive, with no turn-level inference.

## Live integration

Freeze `neural-value`, `neural-frequency` (species) and `neural-belief` (conditional). Nonordinary and unsupported requests retain Phase 4B handling. For each ordinary candidate, consider its recipient, either the switch-in or active. Threat is the expectation under p of .65 times capped neutral expected HP fraction plus .35 times the upper conditional KO probability from a supported incoming attack. Unsupported names and unknown mass contribute no modeled difference. Subtract up to .45 utility, scaling the expected threat by .9 × hidden-slot fraction × (1−V4 switch proxy). Discount an exposed stay when the acting move may KO first in neutral speed order. This is a stress assumption, not an opponent move-selection probability. Report evidence support, scores and counterfactual *choice* differences, never hypothetical wins.

Primary live comparison is conditional minus frequency. The disabled arm tests whether either assumption helps. Two balanced cycles per agent, seeds 4300, 4301, 576 total games versus V2/V5 across both packs. Predeclare the conditional integrated architecture for the protected final regardless of development ranking. The reserved final scores fresh games only. We do not select the most favorable agent after inspecting results.

## Scope at freeze

Risk abstains for visibly sleeping or frozen targets. Offline prediction still covers their moves. Global support counts all retained move occurrences. Species and conditional support count compatible remaining occurrences, not independent games. For comparisons on exactly the same menus, recompute both threat modes after each cell on each belief arm. Only its assigned mode acts live. Both modes share the Phase 4B value scores. We do not infer a turn's intended move from slot probabilities.

The detached [extra mechanical check](../diagnostics/check_hidden_tactics.py) covers all 2,016 supported neutral species/attack/recipient profiles for the 16 local species. Of these, 1,184 go beyond the original equipped combinations. Validate the evaluator on retained 4A observations before launch. The [fit extractor](../diagnostics/prepare_move_beliefs.py), engine validator and evaluation code are hashed. No check split, target team file or membership identifier is used at decision time.
