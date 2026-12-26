# BattleMind interactive replay

[Open the demo](https://andycfwu.github.io/BattleMind/) · [Read the study](https://github.com/Andycfwu/BattleMind/blob/1c58ac688748febc55b7c70cb5655cda7d1b697a/docs/PHASE-6-STATUS.md) · [Inspect the recording](https://github.com/Andycfwu/BattleMind/blob/1c58ac688748febc55b7c70cb5655cda7d1b697a/docs/phase6/spotlight.json)

The static player starts on turn 7. Pick an action or switch to AI analysis, then play the turn. Use the arrow keys to seek, Space to pause outside a control, and the list icon for the public log through the current event. **From start** runs all 32 turns. The numbered shortcuts mark the four choices that search changed. Add `?embed=1` to the URL to display only the player.

Enable **Pause for your pick at key decisions** before selecting **From start** to try turns 1, 2, 7 and 13. Your picks stay in the browser and never change the recorded result.

This silent screen recording shows the [Pokémon Showdown replay client](https://github.com/smogon/pokemon-showdown-client/tree/afa9d4ae645923e42fc8f587080c6bf3d13de2fc) playing the published battle protocol. The analysis follows the video clock through 37 decisions and 128 events. The viewer captured one opening still per turn before either player acted. Side 1 is BattleMind. Side 2 is Pressure. Pokémon artwork belongs to its respective owners. [Project credits](https://github.com/Andycfwu/BattleMind/blob/main/docs/ATTRIBUTION.md).

The 1280 × 720 MP4 has 3,698 frames at 25 fps. Its SHA-256 is `292c30d0949900a0f1827e033bd27066d16b326aae344f8b766903a7c9114cc6`. Frame numbers in cues.js correspond to this recording. The page contains no model, account client, private logs or battle service.

## Verify the release

Open index.html directly to play offline from this branch. To check the player from this branch with Playwright and Chromium, run either command. DEMO_TEST_PW and DEMO_CHROMIUM optionally point to an installed Playwright module and Chromium executable.

~~~sh
node verify/check_site.cjs
node verify/check_site.cjs https://andycfwu.github.io/BattleMind/
~~~

The browser check covers all 32 opening positions, 37 decisions, 128 events, the four guided stops, the benchmark, continuous playback, pause, seek and the mobile embed.

To reproduce the analysis, use a separate prepared BattleMind checkout at `1c58ac688748febc55b7c70cb5655cda7d1b697a` with its pinned Python environment, Node bundle and [local viewer build](https://github.com/Andycfwu/BattleMind/blob/main/docs/V7.md). Copy build.py, build_site.py and showdown.cjs from verify/ into docs/demo/ and record.js into docs/demo/site/ in that checkout. Run from its root in PowerShell.

~~~powershell
. .\scripts\env.ps1
.\.venv\Scripts\python.exe -B docs/demo/build_site.py --check
.\.venv\Scripts\python.exe -B -m diagnostics.phase6_results
~~~

The first check hashes the inputs, decodes the projection, checks turn alignment and decision arithmetic, rebuilds aggregate statistics, then compares record.js byte for byte. Omit --check to regenerate only record.js. build.py supplies the validators and reports used by build_site.py. No battles or training are required.
