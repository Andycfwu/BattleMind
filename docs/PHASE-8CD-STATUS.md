# Phase 8C/D | Transfer and loss review

[Frozen plan](PHASE-8CD-PLAN.md) · [Prior experiment](PHASE-8AB-STATUS.md) · [Schedule](phase8cd/schedule.json) · [Results](phase8cd/metrics.json) · [Hashes](phase8cd/sources.json)

**Keep tactical as the default.** Both policies went 28–20 under the primary test on new rosters against new bots. All 384 games scored. The 7D network frequently pushed close calls toward Thunder Wave, with evidence both for and against those decisions. We have no demonstrated competitive gain and no grounds for a blanket penalty. Neither player was retrained or tuned.

![Matched differences in score and 95% intervals](phase8cd/transfer.svg)

## ML · 60%

### 8C | What transferred?

Each row compares separate games against common rivals. W/L/D counts are from BattleMind's perspective. Score is wins plus half draws divided by scored games. The primary test required a five-point advantage with positive lower interval and worst-case bound. It missed that criterion.

| Teams / opponents | Tactical W/L/D | 7D W/L/D | 7D minus tactical (pp) | Paired 95% interval (pp) |
|---|---:|---:|---:|---:|
| Familiar / familiar | 24/23/1 | 27/20/1 | +6.25 | −16.67 to +20.83 |
| Familiar / new | 32/16/0 | 32/16/0 | 0 | −18.75 to +16.67 |
| New / familiar | 28/20/0 | 24/24/0 | −8.33 | −29.17 to +8.33 |
| **New / new** | 28/20/0 | 28/20/0 | **0** | **−14.58 to +14.58** |
| Total | 112/79/1 | 111/80/1 | −0.52 | −8.33 to +7.29 |

Overall win rates were 58.33% tactical and 57.81% 7D. Scores were 58.59% and 58.07%. Relative to familiar/familiar, changing only teams moved the advantage −14.58 points, changing only opponents −6.25 and changing both −6.25. All three shift intervals span zero. The fresh pack shares familiar species and sets. Each roster overlaps by at most four species with any of 60 older project rosters. This tests new lineups and new scripts, with both sides drawing from the same pack. It does not establish equivalence, human strength or transfer to a broad population.

| Rival | Tactical W/L/D | 7D W/L/D | Voluntary switches | Status moves |
|---|---:|---:|---:|---:|
| Tempo | 23/24/1 | 24/24/0 | 0/1,972 | 286/1,972 |
| Pivot | 29/19/0 | 27/20/1 | 84/2,441 | 240/2,441 |
| Finisher (new) | 34/14/0 | 37/11/0 | 0/1,525 | 0/1,525 |
| Relay (new) | 26/22/0 | 23/25/0 | 89/2,149 | 247/2,149 |

[Finisher](../diagnostics/transfer_panel.py) favors damage and knockouts. Relay also considers healing, status, setup and rotating to reduce revealed danger. The last two columns pool both candidates' opponents on paired, verified move-or-switch choices. Status counts use the planning classifier for direct sleep/paralysis. Finisher behaved distinctly. Relay and Pivot overlap substantially. The 7D gains against Finisher disappeared against Relay. The small panel cannot isolate which rival behavior caused this.

[Scoring](../diagnostics/transfer_results.py) resamples six unordered pairs per pack 10,000 times with seed 8301. It keeps sides, assignments, opponents and arms together, drawing independently across packs. The rosters overlap within each pack. Treat intervals as descriptive. Simulator randomness was unmatched. Earlier results are separate.

### 8D | Why Thunder Wave?

The half-search comparator uses the same searched states as 7D. Its correction to each tactical score is four times half the sampled advantage, clipped to ±0.60. 7D adds half the network's predicted advantage inside that calculation before scaling and clipping. Both advantages use the tactical leader as the anchor. The [7D training target](PHASE-7D-PLAN.md) approximates short simulated continuations. Search and network share assumptions and can reinforce the same error. Half search is a shadow comparison in 8C. The live control is tactical.

| 7D requests | [8B](phase8cd/8B.json) | [8C](phase8cd/8C.json) |
|---|---:|---:|
| All decisions / one-turn model calls | 3,583 / 1,342 | 5,935 / 2,200 |
| Thunder Wave legal / shortlisted for model | 1,453 / 226 | 2,111 / 289 |
| Strictly highest sampled / network value on that shortlist | 155 / 183 | 227 / 259 |
| Tactical / half / learned choices of Thunder Wave on all requests | 69 / 88 / 130 | 121 / 158 / 196 |
| Changes vs half / added Thunder Wave / displaced Thunder Wave | 82 / 42 / 0 | 112 / 38 / 0 |
| Added cases where sampled advantage also favored it / tied | 39 / 2 | 35 / 1 |
| Added announcements / immediately observed paralysis | 38 / 38 | 33 / 32 |
| Added never announced / prevented or engine wait | 3 / 1 | 5 / 0 |

**Two separate mechanisms.** The learned margin favored Thunder Wave over the displaced action on all 38 fresh additions, averaging +0.0901 in model units. The sampled margin averaged +0.0789. All 38 visible targets were healthy and non-Ground. It displaced Surf 15 times, Thunderbolt 12, Ice Beam 7, healing 3 and a switch once. A conservative public confirmation requires the very next recorded event after a verified own announcement to show opposing paralysis on the same turn before another request. One announcement lacked that confirmation. No unannounced choice is called a hit.

The [per-game review](phase8cd/8C-games.json) uncovered **40 more selections against a statused opponent**, all in the same 198-turn win against Relay (dev1 match 4, turns 108–191). Slowbro accounted for 30 and Chansey 10. None of those menus offered a positive-base-power move. All 40 matched half search. Other legal options included switches. This illustrates how one long game can distort move counts. We did not establish that a particular alternative would have ended it sooner.

**One close call.** In dev1 against Relay, match 2, request 13, Slowbro faced Zapdos. Tactical scores put Surf at .6894 and Thunder Wave at .5462. The small search favored Thunder Wave by .0407, leaving it .0619 behind Surf after the half correction. The learned margin of .0782 pushed Thunder Wave to .7840. The larger reference favored Surf. Zapdos used Thunderbolt first and Thunder Wave was never announced. Changing the selected move need not change the battle.

### Which losses deserve attention?

[8B game rows](phase8cd/8B-games.json) and [8C game rows](phase8cd/8C-games.json) include every 7D game. In these files `a` means 7D won, `b` means its opponent won. Late means the last five requests. Rates below describe visited states. Winning and losing games can reach different states and last different amounts of time.

| Signal | 8B losses | 8C losses | 8C wins |
|---|---:|---:|---:|
| Any change vs half | 20/40 | 32/80 | 43/111 |
| Any late change | 2/40 | 2/80 | 3/111 |
| Any added Thunder Wave | 13/40 | 11/80 | 22/111 |
| Passed estimated finish / opportunities | 9/153 | 6/278 | 7/508 |
| Passed eligible low-HP heal / opportunities | 43/106 | 53/132 | 109/170 |
| First end-of-turn numerical edge belonged to 7D | 17/40 | 44/80 | 84/111 |
| Ever ahead by at least two before terminal turn | 4/40 | 18/80 | 79/111 |

The finish screen requires an available non-sacrifice attack with full tactic reliability and neutral estimated knockout lower bound ≥.85. It cannot guarantee a knockout. No Thunder Wave passed such an opportunity. No 8C correction changed whether one was taken. Half and learned choices agreed throughout 48/80 losses. Among 2,674 losing decisions, 1,013 reached the one-turn model. The network has limited reach. The [full counts](phase8cd/8C.json) preserve forced, locked, automatic, unsupported and deep routes.

**Exploratory follow-up.** [Lead accounting](../diagnostics/review_endgames.py) nets public faints per turn and omits the terminal turn. Seven 7D losses reached a three-Pokémon lead, six on new rosters. In transfer versus Tempo match 8, turn 18, the four survivors included sleeping Starmie, frozen Gengar, paralyzed Zapdos at about 3% HP and Kangaskhan at about 15%. The numerical lead overstated their ability to fight. Nine of the 18 losses with two-member leads had no learned override. Test whether value forecasts are overconfident in damaged or disabled leads before changing scores. Use separate games to assess calibration and fresh battles for any later strength claim.

### Did more simulation agree?

The [offline review](../diagnostics/loss_review.py) verified the saved small-search trace then ran the frozen 7F reference on the original observer snapshot. Each candidate received 48 hypothetical replies. Regret is the best reference score minus the chosen one's score. Lower is better. Split stability means two 24-reply halves chose the same leader. No live actions changed.

| Changed roots | Reference preferred learned / half | Stable subset preferred learned / half | Mean regret half → learned |
|---|---:|---:|---:|
| 8B all | 43 / 39 | 39 / 34 | .0719 → .0590 |
| 8B added Thunder Wave | 25 / 17 | 22 / 14 | .0683 → .0398 |
| 8C all | 56 / 56 | 47 / 47 | .0741 → .0573 |
| 8C added Thunder Wave | 23 / 15 | 21 / 10 | .0731 → .0363 |
| 8C other changes | 33 / 41 | 26 / 37 | .0746 → .0680 |
| 8C changes in losses | 21 / 23 | 17 / 17 | .0773 → .0523 |

Every change fit under the predeclared limit. One hash-selected unchanged root per loss yielded reference agreement on 37/40 earlier and 76/80 fresh roots. Repeated positions and shared forecasts limit independence. Agreement measures short-horizon model consistency. It cannot establish counterfactual wins.

The largest stable disagreement among changes in fresh losses occurred in transfer versus Tempo, match 19, turn 10. Tauros had 15/353 HP against Cloyster at a displayed 60/100. Half search narrowly preferred Hyper Beam. 7D switched to Jolteon, who took Blizzard and fell from 333 to 219 HP. The reference favored Hyper Beam by .3785. It provides a concrete case for reviewing switch costs, without claiming the attack would have won.

## Systems · 40%

- [Supervisor](../diagnostics/transfer_budget.py) and [worker](../diagnostics/transfer_collect.py) used Python 3.14.3, Node 24.19.0, poke-env 0.16.1 and Showdown `2f5b273925862ac242b419086c1e7a8868b51da1`. Local 127.0.0.1 only, concurrency one. All eight teams validated. Frozen code, weights and schedule, 4,606 archived parity checks, 16 audited cells, 24 balanced games each. Checked disjointness against 10,776 previous competitive games and older identities.
- 384 requested, completed and scored, two draws. Zero caps, missing, quarantined, invalid, failed or retried games. 84 recognized annotation warnings. Of 23,282 attempts, 74 unknown labels remain in two dev1/Pivot tactical games (matches 8 and 10, suffixes 25 and 49 after Wrap). We preserved those unknowns. Their verified terminal scores remain valid. No training.
- Collection and audits took 372.87 of 1,800 seconds, sampled CPU 359.09 seconds, peak process-tree RSS 1.28 GiB, 478,428,115 bytes before closure. Tactical p50/p95/p99 was 1.75/2.54/3.00 ms and 7D 2.30/24.18/33.15 ms. Search used 16,481 transitions. These are observed local costs. Both candidates had the same deadline but used different compute.
- The separate offline review took 65.79 of 600 seconds, 122 earlier and 192 fresh roots, 12,240 and 20,592 hypothetical transitions. Checks covered input hashes before and after, original score replay, role balance, terminal classifications, worker exit and closed port. No extra games.
- Private outputs are `runs/transfer-8cd-1/ledger.json`, `panel/` underneath it and `runs/loss-review-8d-1/{inputs,8B-roots,8C-roots,complete}.json`. [Source and export hashes](phase8cd/sources.json) bind the portable summaries. Local source manifests also include pre-existing unrelated workspace files. Full private replay requires the retained inputs.

### Reproduce the comparison without collecting games

~~~powershell
. .\scripts\env.ps1
$env:PYTHONPATH=".local/event-deps;.local/value-api;.local/value-deps"
$env:PYTHONUTF8='1'
$env:OMP_NUM_THREADS='1'
$env:OPENBLAS_NUM_THREADS='1'
.\.venv\Scripts\python.exe -B -m diagnostics.transfer_results
.\.venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider tests/test_transfer_panel.py tests/test_loss_patterns.py tests/test_live_search.py
.\.venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider -m "not integration" --tb=short -rs
~~~

The score command uses NumPy and the de-identified schedule. Tests passed 16 focused and 878 offline. One historical 4B prerequisites check skipped, 14 integrations deselected, one Starlette/AnyIO deprecation warning. The consumed commands used the same environment and interpreter with `-B -m diagnostics.transfer_budget`, `-B -u -m diagnostics.loss_review` and `-B -m diagnostics.review_endgames`. Preserve the outputs and single-use guards.
