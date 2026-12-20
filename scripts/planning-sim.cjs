// Detached official Gen 1 transitions for observer-sampled hypotheses only.
// The process accepts JSON on stdin. It has no connection to the local room.
'use strict';
const path = require('node:path');
const readline = require('node:readline');
const assert = require('node:assert/strict');
const root = process.argv[2];
const {Battle, TeamValidator, toID} = require(path.join(root, 'dist/sim'));
const {extractChannelMessages} = require(path.join(root, 'dist/sim/battle'));
const validator = new TeamValidator('gen1ou');
assert.equal(validator.gen, 1);
const legal = new Set();
const pending = new Map();
const evs = {hp:252, atk:252, def:252, spa:252, spd:252, spe:252};
const ivs = {hp:30, atk:30, def:30, spa:30, spd:30, spe:30};

function set(p, prefix) {
  const key = p.species + ':' + [...p.moves].sort().join(',');
  if (!legal.has(key)) {
    assert.equal(validator.validateTeam([{species:p.species, moves:[...p.moves],
      level:100, evs:{...evs}, ivs:{...ivs}}]), null, 'Illegal synthetic set ' + key);
    if (legal.size > 8192) legal.clear();
    legal.add(key);
  }
  return {species:p.species, name:prefix+p.slot, moves:[...p.moves],
    level:100, evs:{...evs}, ivs:{...ivs}};
}

function build(w) {
  for (const side of [w.own, w.foe]) {
    assert(side.length > 0 && side.length <= 6);
    assert.equal(new Set(side.map(p=>p.species)).size, side.length);
    assert.equal(new Set(side.map(p=>p.slot)).size, side.length);
  }
  const b = new Battle({formatid:'gen1ou', strictChoices:true, seed:[...w.seed],
    p1:{name:'Observer',team:w.own.map(p=>set(p,'U'))},
    p2:{name:'Reply',team:w.foe.map(p=>set(p,'R'))}});
  assert.equal(b.requestState,'move');
  b.turn = w.turn;
  for (const [s, party] of [[b.p1,w.own],[b.p2,w.foe]]) {
    for (const [i,p] of party.entries()) {
      const m = s.pokemon[i];
      assert.equal(m.maxhp,p.max);
      assert(p.hp > 0 && p.hp <= m.maxhp);
      m.sethp(p.hp);
      if (p.status !== 'healthy') {
        // One explicit hypothesis for unsupported duration and source fields.
        assert(['par','slp','frz','brn','psn'].includes(p.status));
        m.status = p.status;
        m.statusState = b.initEffectState({id:p.status,target:m,source:p.rest ? m : s.foe.active[0]});
        if (p.status === 'slp') m.statusState.time = m.statusState.startTime = p.sleep;
        if (p.status === 'par') m.modifyStat('spe',.25);
        if (p.status === 'brn') m.modifyStat('atk',.5);
      }
      for (const move of m.moveSlots) {
        if (p.empty.includes(move.id)) move.pp = 0;
      }
    }
  }
  b.makeRequest('move');
  // The chance draw applies at the decision boundary, independent of setup events.
  b.resetRNG([...w.seed]);
  return b;
}

function menu(side) {
  const req = side.activeRequest.active[0];
  const actions = new Map();
  req.moves.forEach((m,i) => {
    if (m.disabled || m.pp === 0) return;
    const id = toID(m.id);
    actions.set((['fight','recharge','struggle'].includes(id) ? 'engine:' : 'move:')+id,'move '+(i+1));
  });
  if (!req.trapped) {
    side.pokemon.forEach((p,i)=>{
      if (!p.isActive && p.hp) actions.set('switch:'+p.name.slice(1),'switch '+(i+1));
    });
  }
  return actions;
}

function step(b, own, reply) {
  const a = menu(b.p1), r = menu(b.p2);
  assert(a.has(own), 'Illegal detached candidate ' + own);
  assert(r.has(reply), 'Illegal hypothesized reply ' + reply);
  const mark = b.log.length;
  assert(b.choose('p1',a.get(own)));
  assert(b.choose('p2',r.get(reply)));
  // Follow the first living reserve in simulated party order for forced openings.
  // This rule is fixed before resolving either simultaneous choice.
  let replacements = 0;
  if (!b.ended && b.requestState === 'switch') {
    const orders = b.sides.filter(s=>s.activeRequest.forceSwitch?.[0]).map(s=>{
      const i = s.pokemon.findIndex(p=>p.hp && !p.isActive);
      assert(i > 0);
      return [s.id,'switch '+(i+1)];
    });
    replacements = orders.length;
    for (const [side,order] of orders) assert(b.choose(side,order));
  }
  if (b.ended) {
    assert(['Observer','Reply',''].includes(b.winner));
    return {score:b.winner === 'Observer' ? 1 : b.winner === 'Reply' ? 0 : .5, replacements};
  }
  assert.equal(b.requestState,'move');
  const lines = extractChannelMessages(b.log.slice(mark).join('\n'),[1])[1]
    .filter(line=>line.startsWith('|') && !line.startsWith('|t:|') && line !== '|');
  // Only the simulated observer's request and its channel are exported.
  const req = b.p1.activeRequest;
  return {score:null, replacements, lines, turn:b.turn, request:{active:req.active,side:{id:'p1',
    pokemon:req.side.pokemon.map(({ident,details,condition,active,moves})=>
      ({ident,details,condition,active,moves}))}}};
}

function clear() {
  for (const b of pending.values()) b.destroy();
  pending.clear();
}

function evaluate(msg) {
  if (msg.op === 'ready') return {gen:validator.gen, node:process.version, protocol:1};
  if (msg.op === 'root') {
    clear();
    assert(msg.worlds.length > 0 && msg.actions.length > 0 && msg.actions.length * msg.worlds.length <= 15);
    const rows = [];
    for (const w of msg.worlds) {
      for (const action of msg.actions) {
        const b = build(w);
        assert.deepEqual([...menu(b.p1).keys()].sort(),[...msg.menu].sort());
        const item = step(b,action,w.reply);
        if (msg.keep && !b.ended) pending.set(rows.length,b);
        else b.destroy();
        rows.push(item);
      }
    }
    return rows;
  }
  if (msg.op === 'expand') {
    assert(msg.edges.length <= 6);
    const rows = msg.edges.map(({index,action,replies})=>{
      const b = pending.get(index);
      assert(b, 'No pending synthetic continuation');
      // The opponent driver has a preordered preference, filtered by its synthetic menu.
      const legal = menu(b.p2);
      const reply = replies.find(mid=>legal.has(mid));
      assert(reply, 'Missing legal continuation response');
      pending.delete(index);
      const item = step(b,action,reply);
      b.destroy();
      return item;
    });
    if (!msg.more) clear();
    return rows;
  }
  throw Error('Unsupported detached operation');
}

if (require.main === module) {
  readline.createInterface({input:process.stdin,crlfDelay:Infinity}).on('line',line=>{
    try {
      const {id, ...msg} = JSON.parse(line);
      process.stdout.write(JSON.stringify({id,result:evaluate(msg)})+'\n');
    } catch (error) {
      clear();
      process.stdout.write(JSON.stringify({error:String(error.stack)})+'\n');
    }
  }).on('close',clear);
}
module.exports = {evaluate, clear};
