# Phase 7E | Learn which candidate should rank first

[7D evidence](PHASE-7D-STATUS.md) · [Original one-turn search experiment](PHASE-7C-PLAN.md)

One bounded offline Gen 1 OU experiment in `runs/ranking-7e-1`, with no new games or default changes. Test whether training for relative preference improves the final decision against the same 48-draw model of play. Predeclare controls, units and tests before fitting.

## ML · 60%

Reuse the exact pinned 7D feature rows and action targets (1,722 fit and 334 validation positions). Reconstruct the tactical scores T from the corresponding frozen observer request and verify the tactical shortlist, feature matrix and split. Never use opponent choices, hidden information, match results or recorded chosen actions as targets. The 12 simulated outcomes per action were already generated for 7D. Let Y be that stored one-turn risk-adjusted value and t the tactical leader.

- Teacher preference score is T(a) + clip(4 × (Y(a) − Y(t)), −.60, .60). For every unordered pair i,j of real candidates the soft label is sigmoid((teacher_i − teacher_j)/.10). Near ties have low confidence. Equal scores mean 50/50. A .10 score lead implies about 73% preference. This scale is fixed in advance, with no claim of calibrated win probabilities.
- Use RankNet-style binary cross-entropy on the predicted pairwise margin divided by .10. The training score is T(a) + 4 × (f(a) − f(t)). Leave predicted margins unclipped during training to avoid zero gradients beyond the cap. Average over pairs within position and then positions within game. Padding has no effect. The raw network levels have no absolute value interpretation.
- Same shared 134→64→32→1 SiLU architecture, features and initialization as 7D. AdamW, seed 7413, 24 epochs, batch 64, step .002, decay .001, norm cap 1. Select earliest minimum game-weighted validation pair loss. Freeze JSON and check a strict reload before evaluation. No learning on evaluation positions.
- Apply exactly the 7D decision rule. Average sampled utility with f(a) − f(t) equally, multiply by four and clip at ±.60 before tactical addition. Leave unsearched scores and tie order alone. Run original sampled search, half search, frozen 7D blend and 7E blend independently in rotating order. Half search multiplies sampled utility by .5 before clipping. No decision changes on direct or deep routes. The 7D vs 7E comparison changes the training objective and the associated validation criterion only.

## Systems · 40%

Check cumulative 7B–D inventories, source and weights. After freezing, use the separate 360-game tactical panel with the 7D hash ordering and exclusion process, also excluding all 7D evaluation content. Up to four distinct remaining player A requests per game regardless of target, outcome or gate. No content repeated across partitions after removing request ID. Games are familiar and prior studies saw other positions in them. No new-opponent inference. Require at least 200 represented one-turn games and 75 represented blocks to consider advancement.

One CPU thread and one sequential detached worker. No server. At most 1,440 requests per arm, 15 transitions and two seconds per decision. Require identical underlying planner traces for every arm, legal actions, unchanged frozen parameters, and repeat every 31st request with altered request ID. Stop on audit, numerical, cleanup or budget failure. Single fresh output. Stop dispatch at 840 seconds from entry with 60 seconds for shutdown and reporting. Charge reference and repeat transitions separately. No retries.

Compute the independent 7C reference only after all choices are locked, with 48 fresh draws per shortlisted candidate. Primary metric is reference regret (maximum reference score minus the selected action's reference score). Secondary measures are top-choice agreement and pairwise accuracy on the shortlist (half credit for ties on either side). Include raw disagreements, reference half agreement, p50/p95/p99 CPU latency, and a descriptive close-decision slice with tactical top-two gap ≤.10. Report results for light/broad positions only and coverage across all routes.

Average positions per represented game. Draw 5,000 paired bootstrap samples of four-game blocks within pack and opponent, seed 7314, and repeat with common pair draws across opponents. To recommend advancing require negative upper paired 95% regret differences against **all three** controls, no lower game-weighted top agreement against any, one-turn p95 ≤120% of sampled, support and integrity checks. These are engineering criteria for considering further evaluation. No live win-rate inference.
