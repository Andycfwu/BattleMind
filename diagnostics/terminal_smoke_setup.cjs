// Isolated synthetic setup, after public turn 1 but before its first requests.
// Pinned engine mechanics, choice parsing and instrumentation are not replaced.
const fs = require('node:fs');
const path = require('node:path');
const root = process.env.BM_SCENARIO_ENGINE;
const output = process.env.BM_SCENARIO_SETUP_LOG;
if (!root || !output || process.env.BM_SCENARIO_NAME !== 'terminal_clause') {
  throw Error('Explicit terminal-smoke environment required');
}
const {Battle} = require(path.join(root, 'dist/sim/battle.js'));
const original = Battle.prototype.makeRequest;
let initialized = false;
Battle.prototype.makeRequest = function(type) {
  if (type === 'move') {
    if (initialized || this.turn !== 1 || this.gen !== 1 || this.format.id !== 'gen1ou') {
      throw Error('One first-request setup only; unexpected further request');
    }
    initialized = true;
    if (this.sides.some(s => s.pokemon.length !== 1 || s.pokemon[0].species.id !== 'alakazam')) {
      throw Error('Wrong terminal fixture team');
    }
    if (this.log.filter(l => l.startsWith('|turn|')).join() !== '|turn|1') {
      throw Error('Expected public turn one before setup');
    }
    for (const side of this.sides) {
      if (!side.active[0].setStatus('frz')) throw Error('Freeze setup failed');
    }
    fs.writeFileSync(output, JSON.stringify({schema:'bm-terminal-smoke-setup-1',
      synthetic_setup:true, applied_before_first_request:true, public_turn:1,
      statuses:this.sides.map(s => s.active[0].status), expected_internal_terminal:2})+'\n', {flag:'wx'});
  }
  return original.call(this, type);
};
