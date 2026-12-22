# How BattleMind could learn beyond its teachers

[Roadmap](ML-SYSTEMS-ROADMAP.md) · [8E evidence](PHASE-8E-STATUS.md) · [Existing architecture](PHASE-8AB-METHOD.md)

**Decision.** Keep the local engine, legal menus, frozen players, data contracts and evaluation tools. Build one experimental learner alongside them only after testing whether choices the current player rejects have measurable upside. Keep tactical as the default. This review used retained decisions only. All future budgets below are proposals.

## Where the learning signal comes from

| Component | What it can teach | Where the evidence ends |
|---|---|---|
| [Action network](ACTION-NEURAL.md) and [tactics](../src/battlemind/tactics.py) | A legal imitation prior plus damage, recovery, status and switch preferences. Ordinary tactical scores add 0.42 times the learned prior. | A policy can clone a bad habit accurately. A good initialization is valuable even if it eventually loses authority. |
| [Human events](HUMAN-SCALE.md) | 7,760 retained replay pairs supply examples of different behavior. | Missing menus, unannounced actions and unknown player strength preclude treating all events as expert choices. Keep this as an optional prior. |
| [7D](PHASE-7D-STATUS.md) and [7F](PHASE-7F-STATUS.md) | Estimate the planner's relative preferences cheaply. | The expensive reference still shares the short horizon, beliefs and value assumptions. The ranker agreed with 7D on 942/960 decisions. Surpassing that teacher on game outcomes was never the training objective. |
| [8E](PHASE-8E-METHOD.md) | Real outcomes supervise position forecasts under the policies that reached them. | Two moves may lead to equally shifted forecasts. The leaf change altered 63/6,232 choices. Its live score difference was −1.56 points [−8.59, +4.69]. |
| [REINFORCE](REINFORCE-RESULTS.md) and [actor-step](ACTOR-STEP-RESULTS.md) | Actual exploration and terminal returns already allowed independent learning. | Twelve updates in the original run and six per arm in the step comparison did not establish gains. A larger update moved the policy more. It did not resolve which decision deserved credit. |

That last row matters. BattleMind has already tried giving a learner control. More freedom, bigger networks and a longer training run are separate hypotheses. Our first priority is to measure the **value of a disagreement**, including the possibility that the tactical player is right.

## New read-only analysis of control decisions

I inspected all eight 7D cells in the 8E panel. The denominator is 192 familiar games. A decision means a player-A request. The checks reproduced the logged winner of all 2,222 one-turn rankings. These are retrospective counts, with no independent outcome labels for alternative actions.

| Route or intervention | Observations | Interpretation |
|---|---:|---|
| Direct | 3,722 / 6,232 | 655 forced, 578 singleton and 199 engine requests. Do not count all bypasses as wasted learning opportunities. |
| Other direct reasons | 2,290 | 879 clear tactical margins, 544 disabled responses, 437 possible locks, 418 stage or volatile effects, 12 unsupported moves. Many gates protect simulator validity. |
| Deep | 288 | Separate search path. |
| One-turn | 2,222 | 4,651 of 15,139 legal action entries received a 7D estimate, about 31%. Prioritization can save compute or omit a strong choice. |
| Combined correction strictly prefers a challenger | 821 | Tactical favorite still chosen on 550, across 167 games. Even a tiny positive correction counts. On 188 of the 550 the best correction reached at least 0.10 preference units. |
| One-turn overrides | 271 | 132 decisions differ from the half-search control. These are different comparisons. Across all routes 388 decisions differ from tactical. |
| Remove final clipping on recorded candidates | 218 requests had clipping, zero winners changed | This leaves the earlier gate and shortlist intact. It says nothing about excluded candidates. |

[Gate](../src/battlemind/planning/worlds.py) skips a tactical margin above .60. [Allocation](../src/battlemind/planning/adaptive.py) starts with the top three and can drop third place. [Combination](../diagnostics/qvalue_probe.py) measures advantage relative to the favorite. [Live scoring](../diagnostics/live_search.py) adds the bounded correction to tactical preference. So the favorite needs no positive evidence to survive. The sample offers no proof that reducing its weight improves play.

<details><summary>Reproduce the central counts from the retained private decision logs, standard Python only</summary>

```python
from collections import Counter
from pathlib import Path
import json

c, games = Counter(), set()
files = sorted(Path("runs/endgame-8e-1/panel").glob("*-search-7d/decisions.jsonl"))
assert len(files) == 8
for path in files:
    with path.open(encoding="utf-8") as rows:
        for line in rows:
            d = json.loads(line)
            if d["player"] != "a":
                continue
            q = d["policy_evaluation"]
            assert q["method"] == "search-7d"
            t, s, z = q["planning"], q["tactical_scores"], d["chosen_action"]
            a, b = t["tactical"], q["budget"]
            c[t["gate"] or b] += 1
            c["changed"] += a != z
            if b not in ("light", "broad"):
                continue
            m, v = t["backed"], q["action_values"]
            assert next(iter(m)) == a == max(s, key=s.get)
            risk = .1 + .25 * q["signal"]["entropy"]
            u = {k: 2 * (m[k] - m[a] - risk * q["downside"][k] + v[k] - v[a])
                 for k in list(m)[1:]}
            def pick(limit):
                return max(s, key=lambda k: s[k] + max(-limit, min(limit, u.get(k, 0))))
            assert pick(.6) == z
            c["one"] += 1
            c["legal"] += len(d["legal_mapping"])
            c["estimated"] += len(v)
            c["pref"] += max(u.values()) > 0
            c["one_change"] += a != z
            c["half_change"] += q["half_choice"] != z
            c["clipped"] += max(map(abs, u.values())) > .6
            c["unclip_change"] += pick(float("inf")) != z
            if max(u.values()) > 0 and z == a:
                games.add((path, d["match"]))
                c["retained"] += 1
                c["strong"] += max(u.values()) >= .10
assert c["one"] == 2222
print(c, len(games))
```

</details>

## Proposed learning architecture

Use a **randomized one-decision intervention** with the current frozen player as the continuation policy. This is a small experiment in policy improvement. It asks whether changing one decision helps when both sides keep playing afterward. It avoids blaming every earlier action equally for a loss. It also gives noisier evidence per game than many supervised labels. Measure that tradeoff before building a trainer.

1. **Choose a position without hindsight.** Start fresh local games. At the first qualifying ordinary decision, freeze the observer snapshot. Choose the comparison type before collection. Start with 7D versus a rejected challenger. Separately sample an alternative outside the shortlist on supported menus with at least four options. Give every eligible outside action known positive probability. Keep those two populations separate. Keep engine, forced, locked and uncertain requests on the original routes.
2. **Randomize exactly once.** Define the ordered pair before a fair coin selects the action. Store the proposal probability, random draw, conditional selection probability, distribution, request and checkpoint hash. Continue with frozen 7D after that turn. Opponents use their own ordinary observations. No paired simulator randomness, hidden roster or privileged critic. Keep games with no qualifying opportunity in coverage accounting.
3. **Use the official terminal result.** After audit, assign 1, .5 or 0 for a natural win, draw or loss. Use a frozen, validated trajectory contract. Preserve unknown suffixes, caps and exclusions. Account separately by assignment and check worst-case bounds because dropping failures can break randomization. No training rewards for incomplete games. Verify the [terminal smoke blocker](ELIGIBILITY-TERMINAL-SMOKE-RESULTS.md) before relying on any affected live path. An earlier [dry run](TRAJECTORY-ELIGIBILITY-RESULTS.md) does not certify this path.
4. **Estimate alternative advantage.** For snapshot x and frozen pair (a, b), let Z=1 mean that alternative b was chosen. Let R be terminal points and m a frozen baseline from development only. For assignment probability p, the contrast target is (Z−p)(R−m)/(p(1−p)). Under independent assignment and valid complete follow-up its conditional expectation is the difference in expected points b minus a for that pair. With p=.5 and m=.5 a win on b gives +1, a win on a gives −1. A single observation proves little. Evaluate randomized group means first. Conditioning on a proposed pair differs from estimating a policy over all legal actions. Broader evaluation needs proposal support and appropriate weighting.
5. **Learn only when supported.** Fit a regularized linear difference scorer first, using differences of action features and interactions with visible game state. Use [action_features.py](../src/battlemind/action_features.py) and explicit unknowns. Fit on whole training games. Select a conservative abstention threshold on validation groups. Compare with always keep, always switch to the challenger and a simple rule. Evaluate held-out policy value with logged assignment probabilities and report effective support. Never train a classifier that calls the winning move optimal. Do not extrapolate to untested pairs.
6. **Verify actual play.** First test a frozen policy allowed just one deviation at the same trigger. If it wins, test repeated interventions separately. Their state distribution changes. Later rounds can freeze the improved player for future continuations. Multiple coordinated changes may be required for sacrifices or setup. One-decision trials can miss those strategies entirely.

**Example.** In [8D](PHASE-8CD-STATUS.md), a 15-HP Tauros switched to Jolteon against Cloyster. Another estimate preferred Hyper Beam. The original log cannot settle the argument. On fresh comparable choices we could randomize staying versus switching and count how often preserving Tauros actually helps through the end of the game. This is a design example, not a reason to tune on that battle.

## New roadmap — 60% ML and 40% systems

Each row is independently gated. Effort is estimated focused developer days. No new collection, training or access to external services is authorized by this document.

| Phase | ML · 60% | Systems · 40% | Exit decision |
|---|---|---|---|
| **8F · Feasibility** (2–3 days) | On retained development games, predefine the two triggers above. Measure first-hit coverage, opponent concentration, option diversity and variance. Simulate null, harmful and known-benefit policies. | Build a read-only report over observer journals and a synthetic assignment test. Verify legal menus, record hashes, group by battle and team pair, benchmark trigger latency. | Recover injected effects without false gains under the null. Publish minimum detectable benefit and total cost. Narrow the hypothesis or stop if unaffordable. No new games. |
| **9A · Randomized pilot** (3–5 days) | Start with one preselected trigger. Test assignment balance and usable signal. Do not select a model on pilot wins. | Separate experiment driver using the existing runner and unchanged opponent. Validate terminal handling first. Proposed ceiling 192 games in eight balanced blocks, including live checks. | Require reproducible assignment, zero unexplained actions, audited follow-up, no systematic differential exclusions and a credible sample budget. Otherwise stop. Pilot is development only. |
| **9B · Learn one override** (4–7 days) | With separately approved data, fit the difference scorer. Estimate held-out gain by pack and opponent. Include an independent outside-shortlist stratum before claiming discovery outside 7D. | Versioned JSON fit, support checks, immutable inference, observer isolation, disjoint fit/selection cohorts and assignment replay. | Advance only with positive held-out evidence over keep and a benefit over a constant override. If a constant rule suffices, prefer it. If noisy, report inconclusive. |
| **9C · Fresh competition** (3–5 days) | Primary comparison against unchanged 7D. Tactical is the practical reference. Freeze opponents, roles, budgets and promotion threshold. | Fresh, balanced four-game team-pair blocks. Reserve genuinely new rosters and rival policies before development. Record cost, p95 latency, coverage and failure bounds. | Promote only with a practically meaningful gain and positive lower interval against the intended incumbent on fresh data. Require evidence against tactical before changing defaults. |
| **9D · Conditional strategy research** (1–2 weeks) | If a single override helps, test repeated decisions then archived self-play. If coordination appears necessary, specify a separate short sequence experiment with a fixed continuation. | Freeze each generation, cap opponent pool, retain previous versions, test forgetting and publish three observer-only decision traces. | Require fresh gain across opponents and seeds. Stop if the improvement disappears or the cost dominates. |

### Cost and failure criteria

With 192 games and 100% coverage, a balanced two-arm win comparison near 50% has a rough independent-game 95% half-width of 14 points. At 80% coverage it is about 16 points. For a five-point effect, a two-sided 5% test at 80% power needs roughly 3,136 qualifying games total under the same simple assumptions. At 80% coverage that is about 3,920 starts. At [8E's](PHASE-8E-STATUS.md) observed 471.75 collection seconds per 384 games, that would be about 80 minutes of collection alone. A one-turn intervention could easily matter less than five points. Separate selection and confirmation cost more. These are planning approximations. Shared rosters, attrition and support by subgroup demand a schedule simulation and whole-pair uncertainty analysis. GPU upgrades will not fix low signal per game.

Keep concurrency one, pinned Showdown on loopback, fresh ledgers and separate wall, game and cleanup reserves. Do not spend the pilot if 8F cannot justify the downstream cost. A lower-cost fallback is to screen alternatives using simulated continuations on observer-derived worlds, validate predictions against a small randomized panel and label the results model-dependent. The [current bridge](../src/battlemind/planning/bridge.py) projects only a short horizon. Long faithful continuations require independent validation.

**Defer** a larger transformer, unrestricted removal of gates, new replay downloads, cloud infrastructure and another learning-rate sweep. Human initialization can become useful if candidate diversity is demonstrably poor. The next portfolio deliverable is a reproducible experiment showing where decisions change, how selection bias is handled, how much evidence a gain requires and where the policy abstains. A transparent negative result still answers a real engineering question.
