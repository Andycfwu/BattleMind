# Predicting wins from visible Gen 1 battle positions

Stage 1 of the [roadmap](ML-SYSTEMS-ROADMAP.md) is complete for the retained
V4 data. The question is how often the observing side eventually wins under
the recorded policies. A draw counts as a non-win. This differs from the
existing reinforcement learner's signed win/draw/loss reward.

## How the data becomes a prediction

1. [value_data.py](../src/battlemind/value_data.py) checks V4 file digests,
   observer snapshot hashes, commitment coverage and natural outcomes. It
   rejects incompatible records. Both sides of a match stay together.
2. Only a frozen observation enters the encoder. Its 31 numbers cover visible
   HP and missingness, team counts, sleep/freeze, active status, displayed
   boosts, turn and legal options. Unrevealed opponents are counted separately.
   The target comes from the verified outcome after the battle. The encoder
   never sees a winner, remaining game length, private opponent request or ID.
3. [value_network.py](../src/battlemind/value_network.py) fits a linear score
   and a neural score with two hidden layers. A sigmoid converts each score
   into a probability. Binary cross-entropy penalizes confident mistakes.
   AdamW updates the weights using gradients from training battles only.
4. Each battle gets equal weight, divided equally between sides and then among
   their decisions. We select the lowest validation loss and check identical
   validation logits after reloading JSON weights before loading the test set.

## Retrospective results

The original split contains 108 training battles (7,183 observations), 36
validation battles (2,416) and 288 test battles (20,620). No new games were
collected. One CPU thread, PyTorch 2.10.0+cpu, seed 42. The pipeline measured
20.43 seconds from entering run through evaluation, excluding import and final
report writing.

| Model | Parameters | Selected epoch | Test log loss ↓ | Brier ↓ |
|---|---:|---:|---:|---:|
| Training win frequency | 1 | — | .6930 | .2499 |
| Logistic regression | 32 | 120 | .5739 | .1941 |
| Neural network | 1,569 | 119 | .4847 | .1612 |

The paired whole-battle bootstrap 95% interval for neural minus linear log
loss was −.1176 to −.0614. For Brier it was −.0436 to −.0231. These describe
the fixed sample and omit training-seed variability. Early, middle and late
neural log losses were .5994, .4254 and .4030. Only 175 games reached turn 26.
Phase summaries restrict and renormalize the original observation weights.
In the highest probability bin, mean prediction was 89.8% and weighted win
frequency was 90.5% across 3,911 observations from 287 games.

The test games were held out from this fit but previously analyzed for V4.
The linear model selected the final allowed epoch, so its convergence remains
uncertain. The next check should use development data to compare against a
converged linear baseline and a material-only model. This experiment does
not establish stronger play or generalization to humans or unseen teams.

## Local use

Requires the retained V4 development and acceptance directories, project
environment and optional CPU dependencies. From the project root in PowerShell,
use a fresh target for installation if the local dependency directory is absent.

```powershell
.\.venv\Scripts\python.exe -m pip install --only-binary=:all: --target .local/value-deps -r requirements-value.lock
$env:PYTHONPATH = ".local/value-deps"
.\.venv\Scripts\python.exe -B -m pytest -q tests/test_value_network.py
.\.venv\Scripts\python.exe -B -m battlemind.value_network --output runs/value-network-FRESH
```

The original run used the CPU index with torch==2.10.0+cpu and recorded the
resolved packages in the optional lock. The original output is
`runs/value-network-1`. See `report.json` for metrics, calibration and hashes,
`training.json` for epoch histories, `partitions.json` for battle membership,
`inputs.json` for source data digests and `neural.json` and `linear.json` for
weights. To score an existing frozen snapshot in Python use
`predict(restore(Path("runs/value-network-1/neural.json")), snapshot)` from
`battlemind.value_network`. No live agent or historical checkpoint changed.
