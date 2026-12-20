// Controlled differential check. Independent BattleStream input and channel-1 output.
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const root = process.argv[2];
const {TeamValidator, BattleStream, toID} = require(path.join(root,'dist/sim'));
const {extractChannelMessages} = require(path.join(root,'dist/sim/battle'));
const {evaluate, clear} = require('../scripts/planning-sim.cjs');
const validator = new TeamValidator('gen1ou');
const evs = {hp:252,atk:252,def:252,spa:252,spd:252,spe:252};
const input = JSON.parse(fs.readFileSync(0,'utf8'));
const results = {};
const invalid = [];
let tested = 0;

function combinations(species, ids, start=0, used=[]) {
  if (used.length === 4) {
    const issues = validator.validateTeam([{species,level:100,evs:{...evs},moves:[...used]}]);
    tested++;
    if (issues) invalid.push([species,used,issues]);
    return;
  }
  for (let k=start;k<ids.length;k++) combinations(species,ids,k+1,[...used,ids[k]]);
}

async function probe(name, world, action, menu) {
  const stream = new BattleStream({noCatch:true,keepAlive:true});
  const team = (mons,prefix) => mons.map((m,i)=>({species:m.species,level:100,
    name:prefix+m.slot,evs:{...evs},moves:[...m.moves]}));
  const commands = [
    '>start '+JSON.stringify({formatid:'gen1ou',strictChoices:true,seed:world.seed}),
    '>player p1 '+JSON.stringify({name:'Observer',team:team(world.own,'U')}),
    '>player p2 '+JSON.stringify({name:'Reply',team:team(world.foe,'R')}),
  ];
  await stream.write(commands.join('\n'));
  const b = stream.battle;
  for (const [side,party] of [[b.p1,world.own],[b.p2,world.foe]]) {
    party.forEach((p,i)=>{
      const m = side.pokemon[i];
      assert.equal(m.maxhp,p.max);
      if (p.hp < p.max) m.hp = p.hp;
      if (p.status !== 'healthy') {
        assert(m.setStatus(p.status));
        if (p.status === 'par') m.modifyStat('spe',.25);
      }
      for (const slot of m.moveSlots) if (p.empty.includes(slot.id)) slot.pp = 0;
    });
  }
  b.makeRequest('move');
  b.resetRNG([...world.seed]);
  const mark = b.log.length;
  const order = a => a.replace('switch:','switch ').replace('move:','move ').replace(/^engine:.+$/,'move 1');
  await stream.write('>p1 '+order(action)+'\n>p2 '+order(world.reply));
  let replacements = 0;
  if (!b.ended && b.requestState === 'switch') {
    const orders = b.sides.filter(s=>s.activeRequest.forceSwitch?.[0]).map(s=>'>'+s.id+' switch 2');
    replacements = orders.length;
    await stream.write(orders.join('\n'));
  }
  const actual = evaluate({op:'root',actions:[action],worlds:[world],menu,keep:false})[0];
  assert.equal(actual.replacements,replacements,name);
  if (b.ended) {
    assert.equal(actual.score,b.winner==='Observer'?1:b.winner==='Reply'?0:.5);
  } else {
    const expected = extractChannelMessages(b.log.slice(mark).join('\n'),[1])[1]
      .filter(line=>line.startsWith('|') && !line.startsWith('|t:|') && line !== '|');
    assert.deepEqual(actual.lines,expected,name);
    assert.deepEqual(actual.request.active,b.p1.activeRequest.active,name);
    for (const [i,p] of actual.request.side.pokemon.entries()) {
      const row = b.p1.activeRequest.side.pokemon[i];
      for (const [k,v] of Object.entries(p)) assert.deepEqual(v,row[k],name);
    }
    assert.equal(actual.turn,b.turn);
  }
  results[name] = {action,reply:world.reply,replacements,score:actual.score,
    lines:actual.lines, menu:actual.request?.active[0].moves.map(m=>toID(m.id))};
  clear();
  await stream.writeEnd();
}

(async()=>{
  for (const [species,ids] of Object.entries(input.sets)) combinations(species,ids);
  for (const row of input.cases) await probe(...row);
  process.stdout.write(JSON.stringify({tested,invalid,results}));
})().catch(e=>{console.error(e);process.exitCode=1;});
