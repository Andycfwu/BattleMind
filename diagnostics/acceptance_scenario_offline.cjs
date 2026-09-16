// Original-engine setup/parse checks ONLY. No network, no opponent choice, no
// committed turn or terminal result. Each invocation constructs one test Battle.
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
require('node:net').Server.prototype.listen = () => { throw new Error('Offline: no server'); };
const [engineArg, specArg, name, outputArg] = process.argv.slice(2);
const engine=path.resolve(engineArg), output=path.resolve(outputArg);
const spec=JSON.parse(fs.readFileSync(specArg));
const c=spec.cases.find(c => c.name === name);
assert(c);
fs.mkdirSync(output);
process.env.BM_SCENARIO_ENGINE=engine;
process.env.BM_SCENARIO_SETUP_LOG=path.join(output,'setup.json');
process.env.BM_SCENARIO_NAME=name;
for (const k of Object.keys(process.env)) if (k.startsWith('BATTLEMIND_ACCEPTANCE_')) delete process.env[k];
require(path.resolve('diagnostics/acceptance_scenario_setup_v2.cjs'));
const {Battle,Teams,TeamValidator}=require(path.join(engine,'dist/sim/index.js'));
const teams=[c.subject_team,c.other_team].map(t => Teams.import(t));
for (const team of teams) assert.equal(new TeamValidator('gen1ou').validateTeam(team),null);
const battle=new Battle({formatid:'gen1ou',seed:[1,2,3,4],strictChoices:false,
  p1:{name:'Subject',team:teams[0]},p2:{name:'Other',team:teams[1]}});
const p1=battle.p1, p2=battle.p2;
assert.equal(battle.turn,1);
const requests=JSON.parse(JSON.stringify([p1.activeRequest,p2.activeRequest]));
assert(requests.every(r => r.active && !r.wait));
const initialInputLog=JSON.stringify(battle.inputLog);
const parsed=battle.choose('p1','move 1');
assert.equal(parsed,true);
const choice=p1.getChoice();
const actionView=() => p1.choice.actions.map(a => ({kind:a.choice,move_id:a.moveid,
  move_slot:a.moveSlot ?? null,target_location:a.targetLoc ?? null}));
const acceptedActions=actionView();
if (c.normalized) assert.equal(choice,c.normalized);
const r=requests[0].active[0];
if (['wrap','clamp','fight'].includes(name)) {
  assert.equal(r.maybeLocked,true);
  assert.equal(r.moves.length,2);
  assert.equal(r.moves[0].id,c.sampled.split(':')[1]);
  assert.equal(p1.choice.cantUndo,true);
}
if (name==='struggle') {
  assert(battle.p1.active[0].moveSlots.every(m => m.pp===0));
  assert.deepEqual(r.moves.map(m => m.id),['struggle']);
}
const steps=[{operation:'move 1',accepted:parsed,choice,actions:acceptedActions}];
if (name==='replace_cancel') {
  const first=p1.choice;
  assert.equal(battle.choose('p1','move 2'),true);
  assert.notEqual(p1.choice,first);assert.equal(p1.getChoice(),'move recover');
  steps.push({operation:'move 2',choice:p1.getChoice(),object_replaced:true});
  const second=p1.choice;
  battle.undoChoice('p1');
  assert.notEqual(p1.choice,second);assert.equal(p1.choice.actions.length,0);
  steps.push({operation:'undo',choice:p1.getChoice(),object_cancelled:true});
  assert.equal(battle.choose('p1','move 1'),true);
  steps.push({operation:'move 1',choice:p1.getChoice()});
}
// Both held requests have distinct, persistent side identities. No room rqid is
// fabricated as live evidence; its stale gate remains covered by separate stubs.
assert.equal(requests[0].side.id,'p1');assert.equal(requests[1].side.id,'p2');
assert.equal(p2.choice.actions.length,0);
assert.equal(JSON.stringify(battle.inputLog),initialInputLog);
assert.equal(battle.turn,1);assert.equal(battle.ended,false);
const result={schema:'bm-normalization-offline-setup-1',case:name,passed:true,
  source:'pinned original engine, same test-only preload as replacement',
  requests,steps,first_normalized:choice,acceptedActions,
  turn:battle.turn,opponent_choice_submitted:false,committed_turns:0,terminal_outcomes:0,
  live_transport_verified:false,room_request_linkage_verified:false};
fs.writeFileSync(path.join(output,'result.json'),JSON.stringify(result,null,2));
battle.destroy();
console.log(JSON.stringify({case:name,passed:true,normalized:choice,offline_only:true,committed_turns:0}));
