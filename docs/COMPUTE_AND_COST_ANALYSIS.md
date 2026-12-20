# Compute, storage and spending decision

**Spend $0 on cloud for the next round.** There is a real RTX 3080 in this session. The immediate bottlenecks are information, software compatibility and disk headroom. The existing CPU is quite adequate for the first comparison. This audit measured the environment and read existing reports. No new training, server timing or GPU performance test ran.

## What the machine actually exposes

| Read-only inspection | Observation | Implication |
|---|---|---|
| Windows CIM CPU and OS | Windows 11 Home x64, i7-11700KF, 8 physical / 16 logical, 39.9 GiB visible RAM, about 22.8 GiB free at sampling | Good for streaming features, one simulator and small model fitting. Avoid millions of Python objects in RAM. |
| NVIDIA-SMI | GeForce RTX 3080, WDDM, **10,240 MiB**, 1,743 MiB used at one sample, driver 617.24 reporting CUDA 13.4 capability | Matches the described desktop. If used elsewhere, remeasure. This is the 10 GiB variant. Display load fluctuates. Budget about 7 GiB peak for initial runs. The driver number does not establish an installed toolkit. |
| Project venv with optional paths | Python 3.14.3, poke-env 0.16.1, torch 2.10.0+cpu, torch.version.cuda = None, torch.cuda.is_available() = False | All published local value timings are CPU. Changing a device flag cannot enable this wheel. |
| Get-PSDrive | C had about 45.5 GB or 42.4 GiB free. Temp maps to the same space. Repository is under OneDrive. | Set explicit download, extraction, scratch and output limits outside synced source. Check free space again before every approved download. Git ignore does not disable file syncing. |
| Dot-sourced scripts/env.ps1 and node --version | v24.22.1, [pin](../configs/versions.json) v24.19.0 | Restore reviewed runtime resolution before any live work. The [guard](../src/battlemind/environment.py) compares exact versions. |

Preserve the existing [CPU lock](../requirements-value.lock). Use a separate pinned CUDA environment only after a CPU baseline. Confirm supported wheels via [PyTorch](https://pytorch.org/get-started/locally/), record device capabilities, dtype, determinism, peak allocated **and reserved** bytes, driver, library and kernel versions. Test prediction parity before mixed precision. For Metamon prefer an isolated Linux environment with GPU visibility, possibly WSL2 after verifying both CUDA and loopback routing. Never map an insecure Showdown port externally. Start with file-based offline interchange. No Linux or CUDA functionality beyond the driver was verified here.

## Local cost anchors

- [Phase 2 report](../runs/value-phase2-1/report.json) recorded 22.62 s including data checks, 27 small network fits, linear comparison and reporting. Those models consume tiny feature matrices. This is no benchmark of sequence learning.
- [HTTP report](../runs/value-api-benchmark-2/report.json) gives 2.31/2.93 ms p50/p95 at batch one and concurrency one, 4,460 positions/s at batch 16 and four requests in flight, with p95 **22.09 ms** and roughly 262 MiB RSS. [Client](../scripts/benchmark-value.py) reuses a tiny working set. A single player cannot batch 16 future decisions. Test a new actor in process first.
- [Actor-step ledger](../runs/actor-step-acceptance/ledger.json) has 2,088 games, 1,264 process seconds including 209.5 s reporting/audit, 3.625 GB at ledger accounting. [REINFORCE](../runs/reinforce-main/ledger.json) took 853 s for 1,656 requests. That implies 0.52–0.61 s/request amortized under old local conditions, about 1.74 MB/game at actor-step logging density. Extrapolating 10,000 similar games means ~1.4–1.7 hours and ~17 GB. One million would take ~6–7 days and ~1.74 TB. These are scale illustrations, **not** budgets or predictions for a slower opponent.
- A 60-decision game with an additional 20 ms serial overhead at each decision adds 1.2 s if entirely on the critical path. Measure blocked time, per-side inference and engine latency independently. [Preparation](TERMINAL-PREPARATION-TIMING.md) varied 11.55–60.99 s across two samples. Keep cold/warm startup separate from gameplay. A faster GPU will not fix tree traversal, hashing or Node startup.

## What would fit on disk?

Sizes are exact remote bytes at inspection for specified individual files, not extracted sizes. No bulk transfer. Check the [download logic](https://github.com/UT-Austin-RPL/metamon/blob/0a00a759c9a4382a2877088d828302ec294a05a5/metamon/data/download.py) before use. Whole archives, cached copies and expanded trees can temporarily coexist.

| Source | Bytes | Decision |
|---|---:|---|
| [Parsed replays v6](https://huggingface.co/datasets/jakegrigsby/metamon-parsed-replays/tree/v6) gen1ou.tar.gz | 1,259,848,040 | Only candidate human archive for a first parsed-data pilot. LFS SHA-256 d8d1ac27e7ff3ca822e150a48bf99c064e3bb19011e5d12345dc82ad54b9e3c3. Stream validated members into bounded samples, do not unpack wholesale. |
| [Raw replays](https://huggingface.co/datasets/jakegrigsby/metamon-raw-replays) all formats | 5,699,542,013 card download | Cleaner public chronology if use permitted. 46 Parquet shards, not a Gen 1-only file. Filter with explicit byte caps. |
| [Teams v5](https://huggingface.co/datasets/jakegrigsby/metamon-teams/tree/v5) competitive / general / high Gen 1 | 2,381 / 2,391,606 / 694,893 | Tiny, permission and validator compatibility still matter. |
| [PAC base](https://huggingface.co/datasets/jakegrigsby/metamon-parsed-pile/tree/main/pac-base) Gen 1 + index | 44,661,442,241 + 1,342,865,408 | Exceeds current free disk even before scratch. |
| [Exploratory](https://huggingface.co/datasets/jakegrigsby/metamon-parsed-pile/tree/main/pac-exploratory) Gen 1 + index | 13,426,954,877 + 434,241,536 | Fits compressed. Defer until measured benefit, rights and space for expansion. |
| [Tauros](https://huggingface.co/datasets/jakegrigsby/metamon-parsed-pile/tree/main/pac-tauros) Gen 1 + index | 50,193,285,268 + 1,313,251,328 | Does not fit. |
| [Minikazam e40](https://huggingface.co/jakegrigsby/metamon/tree/main/minikazam/ckpts/policy_weights) / [TaurosV0 e62](https://huggingface.co/jakegrigsby/metamon/tree/main/tauros-v0/ckpts/policy_weights) | 19,100,777 / 248,463,331 | Select a single checkpoint and dependencies. Avoid snapshot downloads of every epoch. |
| [Kakuna e34](https://huggingface.co/jakegrigsby/metamon/tree/main/kakuna/ckpts/policy_weights) / [SyntheticRLV2 e48](https://huggingface.co/jakegrigsby/metamon/tree/main/synthetic-rl-v2/ckpts/policy_weights) | 571,581,627 / 803,724,162 | Optional references. Checkpoint file size alone understates runtime memory. |

Reserve at least 20 GiB free on C as a planning margin. Limit a future human pilot to 4 GiB combined raw, intermediate and outputs with a hard stop, independent of environment installation. Measure compression and member counts first. Keep historical evidence intact. At 1 Gbit/s effective throughput 1.26 GB is approximately 10 s of transfer, or 101 s at 100 Mbit/s, before decompression, parsing and checks. A gzip tar does not give cheap random access.

## Model budgets and duration estimates

A rough lower bound is 4 bytes/parameter for FP32 weights, 2 with half precision. A common FP32 Adam training layout uses about 16 bytes/parameter for weights, gradients and two moments. Mixed precision, master copies, critics, activations, token embeddings, sequence caches, temporary tensors, compilation and allocator overhead can dominate. Figures below are design envelopes, not measured requirements.

| Workload | FP32 weights / training state, decimal | Local feasibility and estimated working target |
|---|---|---|
| 0.1–2M student, shared move/switch scorer | 0.4–8 MB / 1.6–32 MB | CPU first, or target 1–3 GiB CUDA including runtime. Train from scratch locally. |
| 4.7M Minikazam GRU | 19 / 75 MB | Inference plausible on CPU or GPU. Try 1–4 GiB small-batch fine-tuning only after native parity. [Two GRU layers, length 64](https://github.com/UT-Austin-RPL/metamon/blob/0a00a759c9a4382a2877088d828302ec294a05a5/metamon/rl/configs/models/minikazam.gin). |
| ~15M small transformer or ~62M TaurosV0 | 60–248 / 240–992 MB | Single-policy inference plausible within 2–6 GiB. Small model fine-tuning plausible. Tauros training with full encoder, long context and multiple critics is unverified. Start frozen or head-only under 7 GiB and stop on excess. |
| 142–200M Kakuna / historical large model | 568–800 MB / 2.27–3.2 GB | Weight storage fits. Batch-one inference worth a compatibility test only. Full fine-tuning might exceed 10 GiB. Multiple simultaneous teachers or full retraining are poor first investments. |

[Tauros config](https://huggingface.co/jakegrigsby/metamon/blob/main/tauros-v0/config.txt) uses grouped encoding, length 128 and FlashAttention. [AMAGO](https://github.com/UT-Austin-RPL/amago/blob/v3.4.0/amago/nets/transformer.py) asserts the FlashAttention dependency. [Upstream](https://github.com/Dao-AILab/flash-attention#installation-and-features) supports Ampere with appropriate CUDA but flags Windows build uncertainty. A substitute attention kernel would require explicit fidelity tests and different labeling. A GRU avoids this particular kernel requirement.

**Time model.** Use processed positions × passes / measured sustained positions per second, counting padding, then add feature extraction, validation and I/O. For budgeting only, at an assumed 1k–10k useful positions/s a compact model seeing 100k positions for 10 passes takes ~1.7–17 min per seed. At 1M positions, ~17 min–2.8 h. A teacher scoring 100k positions once at 20–200/s takes ~8–83 min. A recurrent fine-tune at 200–2,000/s on 1M positions for three passes takes ~25 min–4.2 h. These are sensitivity scenarios, no claims of achieved throughput. Require a bounded 200-step steady-state pilot plus warmup, synchronized GPU times and peak memory before forecasting. Include preprocessing time and all failed trials.

The [paper appendix](https://arxiv.org/html/2504.04395v2) describes eight A5000s and at least one million gradient steps per model. Even 0.1 s/step on one device implies ~28 hours for 1M steps without matching global batch. Do not promise comparable training. A student distilled from a large teacher saves deployment cost but inherits substantial upstream training compute.

## Buying compute

Prefer local experiments. As an illustration, [Runpod listed](https://www.runpod.io/pricing) an A40 48 GB at $0.59/hour during this review. Four to 24 allocated hours would cost $2.36–14.16 for GPU rental alone, before storage, setup, idle time, transfer and availability differences. This is neither a quote nor an assumption that research workloads can be uploaded. Consider only after a measured VRAM block survives smaller batches, frozen encoders and on-disk feature caching, and after explicit authorization and data-rights review. No cloud account or spend is needed to demonstrate the project.
