# BattleMind interactive replay

[Open the demo](https://andycfwu.github.io/BattleMind/) · [Read the study](https://github.com/Andycfwu/BattleMind/blob/1c58ac688748febc55b7c70cb5655cda7d1b697a/docs/PHASE-6-STATUS.md) · [Inspect the recording](https://github.com/Andycfwu/BattleMind/blob/1c58ac688748febc55b7c70cb5655cda7d1b697a/docs/phase6/spotlight.json)

The static player starts on turn 7. Pick an action or switch to AI analysis, then play the turn. Use the arrow keys to seek, Space to pause outside a control, and the list icon for the public log through the current event. **From start** runs all 32 turns. The numbered shortcuts mark the four choices that search changed. Add `?embed=1` to the URL to display only the player.

The [Pokémon Showdown replay client](https://github.com/smogon/pokemon-showdown-client/tree/afa9d4ae645923e42fc8f587080c6bf3d13de2fc) reads the published protocol at build time. Its public HP, status and active names are checked against each turn opening. The browser draws original graphics and reads 37 postgame decisions plus 128 events. Playback duration and effects are illustrative. Decisions do not change the recorded result. The site collects no choices and contains no account client, model, battle service, private logs or third-party graphics. [Project credits](https://github.com/Andycfwu/BattleMind/blob/main/docs/ATTRIBUTION.md).

## Verify the release

The gh-pages branch has the six browser files at its root and the verification code under `verify/`. Open index.html directly to use the player offline. There is no install step for playback.

To reproduce the data, use a separate prepared BattleMind checkout at `1c58ac688748febc55b7c70cb5655cda7d1b697a` with its pinned Python environment, Node bundle and [local viewer build](https://github.com/Andycfwu/BattleMind/blob/main/docs/V7.md). Copy the four verification scripts into docs/demo/ and the six browser files into docs/demo/site/ in that checkout. Run from its root in PowerShell.

~~~powershell
. .\scripts\env.ps1
.\.venv\Scripts\python.exe -B docs/demo/build_site.py --check
.\.venv\Scripts\python.exe -B -m diagnostics.phase6_results
node docs/demo/check_site.cjs
~~~

The first check hashes the inputs, decodes the projection, checks turn alignment and decision arithmetic, rebuilds aggregate statistics, then compares record.js byte for byte. Omit --check to regenerate only record.js. build.py supplies the validators and reports used by build_site.py. No battles or training are required.

The browser check requires Playwright with Chromium. DEMO_TEST_PW and DEMO_CHROMIUM optionally point to an installed Playwright module and Chromium executable. Pass the published URL as the final argument to check the live site. It compares all events and decisions with the local data and exercises input, forecast, pause, result, spoiler boundaries, the benchmark and responsive layouts.
