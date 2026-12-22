# 9B.1 | Zero-battle qualification

Preserve the [failed 9B allocation](PHASE-9B-STATUS.md). Test a single
bounded startup window before preparing a new strategy study.

Use `python -B -m diagnostics.readiness9b.probe` once in the reviewed
environment. The fresh `runs/readiness-9b1-1` records source pins, engine
versions, lifecycle traces, log hashes and a stopped ledger. Allow 48
sequential fresh starts within 180 seconds including verification and
teardown. Keep 15 seconds for cleanup and closure. Before a start require
another full 20 seconds available. Never retry. No players, games, training
or detached simulations. Stop on the first failure.

Require all 48 processes to bind 127.0.0.1 port 8000 under the expected PID.
Each must pass two separate open, Showdown challenge and clean close checks
inside a **single** 20-second startup window. No proxies or redirects. Record
durations and failures, never challenge contents. Verify the listener and
process exit after each instance. No server crashes, stray listeners, extra
starts or missing traces. Any violation blocks the new allocation.

48 goes beyond the prior failure at startup 33. A passing series shows
functional readiness in this environment. It cannot guarantee reliability
under battle load across 256 cells or identify the exact past stall.
