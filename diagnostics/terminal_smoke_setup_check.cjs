// Offline setup check only: zero client transport, committed turns or rewards.
const fs = require('node:fs'), path = require('node:path'), assert = require('node:assert/strict');
require('node:net').Server.prototype.listen = () => {throw Error('No server in setup check');};
const [engineArg, teamArg, setupArg, outputArg] = process.argv.slice(2);
const engine = path.resolve(engineArg), output = path.resolve(outputArg);
fs.mkdirSync(output);
process.env.BM_SCENARIO_ENGINE = engine;
process.env.BM_SCENARIO_SETUP_LOG = path.join(output, 'setup.json');
process.env.BM_SCENARIO_NAME = 'terminal_clause';
require(path.resolve(setupArg));
const {Battle, Teams, TeamValidator} = require(path.join(engine, 'dist/sim/index.js'));
const text = fs.readFileSync(teamArg, 'utf8');
assert(text.includes('EVs: 252 HP / 252 Atk / 252 Def / 252 SpA / 252 SpD / 252 Spe'));
const team = Teams.import(text);
assert.equal(new TeamValidator('gen1ou').validateTeam(team), null);
const b = new Battle({formatid:'gen1ou', seed:[1,2,3,4],
  p1:{name:'FixtureA',team}, p2:{name:'FixtureB',team}});
assert.equal(b.turn, 1); assert.equal(b.ended, false);
assert(b.sides.every(s => s.activeRequest && s.active[0].status === 'frz'));
assert.equal(b.inputLog.length, 3);
fs.writeFileSync(path.join(output, 'validation.json'), JSON.stringify({ok:true,
  public_turn:1, frozen_before_requests:true, committed_choices:0, live_coverage:false}));
b.destroy();
