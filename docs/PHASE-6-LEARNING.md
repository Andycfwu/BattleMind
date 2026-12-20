# Phase 6 | Training and decision controls

[Methods](PHASE-6-METHOD.md) · [Final test](PHASE-6-STATUS.md) · [Aggregate curves and costs](phase6/engineering.json) · [Replay](PHASE-6-WALKTHROUGH.md)

## Why add history?

The Phase 5 model used the visible matchup but overpredicted switching on its reserved opponents. Two opponents can reach similar positions through different sequences. A short ordered list of prior public events might help distinguish a player that keeps attacking from one that pivots. We trained a network to adjust the old predictions. We also trained one without that sequence and tested the sequence network with its history erased.

The extra sequence state resets on every call. A turn without an announcement is an explicit unknown. A forced switch has a separate token. A move followed by a replacement in the same turn is ambiguous. The policy cannot access account names, opponents' private options, hidden lineups, pending choices, outcomes or simulator random seeds. It sees only the observer's immutable snapshot. No memory moves from game to game.

## Training population

The [offline join](../diagnostics/phase6_data.py) checks each snapshot and command before reading a target. The [pairing rule](../diagnostics/phase5_data.py) requires reciprocal observer IDs and snapshot hashes, verified adjacent engine choices in the same completed match and turn, and proof the opponent could choose between a voluntary switch and a move. This last fact is available only for labeling. It is unknown to the live predictor. Consequently the study estimates reply quality on the subset with supported intentions. It cannot establish the same error rate on missing, forced or uncertain choices.

| Source | Fit games | Validation | Calibration | Excluded games | Paired targets across splits |
|---|---:|---:|---:|---:|---:|
| Phase 5 fit | 191 | 0 | 0 | 1 | 10,062 |
| Phase 5 anchors | 96 | 24 | 24 | 0 | 5,148 |
| Phase 5 selection | 384 | 96 | 96 | 0 | 33,080 |
| Phase 6 development | 192 | 48 | 48 | 0 | 13,938 |
| Total | 863 | 168 | 168 | 1 | 62,228 |

One Phase 5 fit game retains its original terminal quarantine. All eligible base-fit games stay in fit because the original model had access to that pool. The remaining data split by four-game team and side blocks with both perspectives kept together. Neither Phase 5 transfer nor Phase 5 final contributed examples. The fresh development games used the tactical policy against Tempo, Pivot, switch-moderate and max-base-power. Its 195 wins, 92 losses and one draw describe that data source only.

## What the networks learned

The [CPU trainer](../diagnostics/phase6_fit.py) used 45,749 fit targets, 7,781 validation targets and 8,698 calibration targets. Fit has equal game weight, divided across represented sides and then decisions. The [GRU](../src/battlemind/planning/sequence.py) reads the preceding twelve public turns in order. The 16-unit last hidden state and 61 position features feed a small network. It adds a bounded correction to eight frozen reply logits. The control uses the same position features without the recurrent part. The state already includes recent switch flags.

Each seed ran 12 epochs with AdamW, learning rate .002, weight decay .001, batches of 512 and a norm limit of 1. The response network has 4,248 trainable parameters per seed, the state network 2,248. All six networks started at zero correction. There were 6,480 supervised optimizer steps across the six models. The old action, value and reply networks remained frozen. The highest pre-clip gradient norm was .495 and no step hit the bound.

| Model | Seed | First epoch validation loss | Best validation loss | Epoch |
|---|---:|---:|---:|---:|
| State | 61 | .76867 | .69784 | 11 |
| State | 62 | .77133 | .69580 | 12 |
| State | 63 | .76981 | .69900 | 12 |
| GRU | 61 | .75854 | .67981 | 12 |
| GRU | 62 | .76515 | .68481 | 12 |
| GRU | 63 | .76550 | .68334 | 12 |

All three GRUs selected the last allowed epoch. We have no evidence that they converged. The GRU also has more parameters than the state control. Blanking the history of the trained GRU holds capacity fixed, but creates a context that is atypical late in a game.

We used a separate calibration split for 77 combinations of temperature and switch offset per model. The frozen base selected 1.5 and −.25. Both corrections selected 1.125 and zero. Calibration-split log losses were .79846 for unmodified Phase 5, .74594 for recalibration alone, .68807 for the state control, .66793 for the GRU and .69394 for the cautious blend. These data selected settings. Only the separate [final test](PHASE-6-STATUS.md) measures transfer. The predictors round-tripped through strict JSON with identical calibration outputs.

## What changed the decisions?

[Qualification](../diagnostics/phase6_verify.py) sampled 64 player-A requests per development cell from the first four games, evenly spaced. On these same 768 requests, all three search players searched 314 times. The other 454 decisions went directly to tactics. Changing the request ID in 60 examples per player left the decisions unchanged.

| Player | Simulated transitions | Second steps | Choices changed from tactics | p50 / p95 / p99 ms | Decisions per policy second |
|---|---:|---:|---:|---|---:|
| Phase 5 tree | 4,635 | 1,812 | 63 | 1.77 / 27.38 / 30.52 | 96.0 |
| Calibrated tree | 4,631 | 1,808 | 59 | 1.77 / 27.25 / 30.24 | 96.1 |
| Adaptive | 2,107 | 262 | 65 | 1.67 / 19.52 / 25.57 | 181.0 |

On these requests adaptive used **54.5% fewer simulated transitions** than the old tree. It searched 108 positions with the light budget, 159 with broad and 47 with deep. The adaptive choices differed from the old tree on 23 requests. Removing only the downside penalty changed zero choices. Restoring full branching changed 20. Replacing the blend with the calibrated base while retaining the original uncertainty signal for budget and risk changed six. These contrasts overlap and cannot be added. They measure behavior on recorded states, not changes in game outcomes. The live comparison includes calibration alone and the complete adaptive player. It does not separately estimate the causal win-rate impact of each term.

The detached engine checks covered 35,236 supported four-move combinations and 13 short probes including forced replacement, Wrap, Clamp, Hyper Beam, Struggle, status and terminal branches. These checks concern the approximate states sent to the official simulator. They cannot validate an unobserved team, prove that a sampled position was the true one or establish that a move would have won.
