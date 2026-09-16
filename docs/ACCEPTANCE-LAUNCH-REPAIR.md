# Scenario preload launch repair

2026-09-12. Launch repair and zero-battle readiness passed. No normalization
scenario, training, eligibility change, commit or push was performed.

## Cause and fix

The scenario harness placed a quoted Windows path in NODE_OPTIONS. Node's own
option tokenizer consumed its backslash separators; shell quoting was not the
relevant layer. The existing offline helper required the file directly, while
ordinary readiness omitted the scenario environment.

`diagnostics/acceptance_launch.py` serializes the absolute preload path with
forward slashes inside double quotes. Windows Node accepts this form, including
spaces. Unsupported quote/control characters are rejected. Like the prior
isolated harness, it deliberately replaces inherited NODE_OPTIONS. Other environment
fields remain unchanged. NODE_OPTIONS is retained because descendants must inherit
the scenario preload; the production LocalServer launcher is unchanged.

The replacement harness uses the same environment builder for preflight and
instances. Preflight now checks both original and instrumented engines with the
scenario preload, before collection. Node proves actual preload execution through
its require cache; an existing/resolvable file alone is insufficient. The owned
readiness worker uses the same LocalServer executable, entry point, working
directory and inherited environment as scenarios. It creates no battle clients.
The new helper and readiness source are included in per-instance integrity inputs.

Original setup code, fixture/config bytes, engine builds, policies, models and
historical run outputs were not changed. The existing replacement preparation
freeze correctly becomes stale after a harness edit: it must not be bypassed or
rewritten. Any future authorized scenario suite needs a new specification and
preparation freeze; neither consumed suite is resumed by this repair.

## Actual checks

- 33 focused tests passed, including real Node reproduction of the old Windows
  failure and corrected loading from a directory/file containing spaces.
- 429 offline tests passed; 14 integrations excluded (16.85 seconds).
- Two sequential zero-battle startup checks passed, original and instrumented,
  in 12.807 seconds total against a 120-second bound. Both returned challstr,
  bound only to loopback, and left no owned processes/listeners.
- Both require-cache markers identify the actual unchanged scenario preload.
- No scenario setup output was emitted: no battle was instantiated.
- `git diff --check` passed. Most scenario files predated this repair as untracked
  work; that work was preserved except for the scoped replacement-harness edit.

Commands (from project root):

```powershell
. .\scripts\env.ps1
.\.venv\Scripts\python.exe -B -m pytest -q tests/test_acceptance_launch.py tests/test_acceptance_scenarios_replacement.py
.\.venv\Scripts\python.exe -B -m diagnostics.acceptance_launch --output runs/acceptance-launch-repair-20260912
.\.venv\Scripts\python.exe -B -m pytest -q -m 'not integration'
```

The diagnostic output path above is already used and must not be reused.
`runs/acceptance-launch-repair-20260912/verification.json` records times and
zero requested games/scenarios. Each engine subdirectory contains the preload
marker, server log, worker process record, lifecycle and cleanup evidence.

This establishes scenario-preload serialization and server startup only. It does
not establish Wrap/Clamp rewrites, fight normalization, Struggle or rejection/
replacement linkage through battle transport. Historical exclusions stay unchanged.
