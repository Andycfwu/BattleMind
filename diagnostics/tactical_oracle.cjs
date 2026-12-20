// Offline oracle for neutral Gen 1 damage. No players, turns, requests or outcomes.
// stdin: [[sourceID, targetID, moveID], ...]. Both roll arrays are PER HIT, in
// order 217..255. accuracy_n is null when immunity precedes the accuracy gate.
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const root = process.argv[2];
assert(path.isAbsolute(root), 'Pass the absolute path to the pinned Showdown checkout');
const rows = JSON.parse(fs.readFileSync(0, 'utf8').replace(/^\uFEFF/, ''));
assert(Array.isArray(rows));
const {Battle, Side} = require(path.join(root, 'dist/sim/index.js'));
const battle = new Battle({formatid: 'gen1ou'});
assert.equal(battle.gen, 1);
const forbidden = () => { throw Error('Live battle operations forbidden in tactical oracle'); };
battle.start = battle.setPlayer = battle.makeRequest = battle.choose = forbidden;

function fixture(index, species, move) {
  const entry = battle.dex.species.get(species);
  assert(entry.exists && entry.gen === 1 && entry.id === species, 'Expected Gen 1 species ID');
  // Side creates its own synthetic Pokemon. No team file or live set is accessed.
  const side = new Side('Fixture', battle, index, [{
    species, level: 100, moves: [move], gender: 'N',
    evs: {hp: 252, atk: 252, def: 252, spa: 252, spd: 252, spe: 252},
    ivs: {hp: 30, atk: 30, def: 30, spa: 30, spd: 30, spe: 30},
  }]);
  battle.sides[index] = side;
  side.active[0] = side.pokemon[0];
  side.active[0].isActive = true;
  return side;
}

function accuracy(source, target, move) {
  // Reproduce useMoveInner's default for status moves, retaining explicit
  // exceptions such as Thunder Wave. Stop before damage or secondary effects.
  move.ignoreImmunity ??= move.category === 'Status';
  const defender = move.target === 'self' ? source : target;
  const stop = Symbol('accuracy measured');
  let threshold = null;
  battle.randomChance = (n, d) => {
    assert.equal(d, 256);
    threshold = n;
    throw stop;
  };
  const original = battle.actions.moveHit;
  battle.actions.moveHit = () => {
    assert.equal(move.accuracy, true);
    threshold = 256;
    throw stop;
  };
  try {
    const result = battle.actions.tryMoveHit(defender, source, move);
    assert.equal(result, false);
    assert.equal(defender.runImmunity(move), false, 'Unsupported pre-accuracy failure');
  } catch (err) {
    if (err !== stop) throw err;
  } finally {
    battle.actions.moveHit = original;
  }
  return threshold;
}

function probe(row) {
  assert(Array.isArray(row) && row.length === 3 && row.every(id => typeof id === 'string'));
  const [source, target, move] = row;
  const info = battle.dex.moves.get(move);
  assert(info.exists && info.gen === 1 && info.id === move, 'Expected Gen 1 move ID');
  assert(!info.ohko && !info.damageCallback && !info.basePowerCallback,
    'Variable or special damage is outside this neutral oracle');
  const left = fixture(0, source, move);
  const right = fixture(1, target, 'rest');
  left.foe = right;
  right.foe = left;
  const a = left.active[0], b = right.active[0];
  let crit = null;
  function rolls(critical) {
    if (info.category === 'Status') return Array(39).fill(0);
    battle.randomChance = (n, d) => {
      assert.equal(d, 256);
      if (crit !== null) assert.equal(n, crit);
      crit = n;
      return critical;
    };
    return Array.from({length: 39}, (_, i) => {
      battle.random = (lo, hi) => {
        assert.equal(lo, 217);
        assert.equal(hi, 256);
        return 217 + i;
      };
      // getDamage mutates active move flags when a hit is critical.
      const active = battle.dex.getActiveMove(move);
      const damage = battle.actions.getDamage(a, b, active, true);
      if (damage === false) {
        assert.equal(b.runImmunity(active), false);
        return 0;
      }
      assert(Number.isInteger(damage) && damage >= 0);
      return damage;
    });
  }
  const normal = rolls(false), critical = rolls(true);
  const accuracy_n = accuracy(a, b, battle.dex.getActiveMove(move));
  if (crit === null) assert.deepEqual(critical, normal);
  if (accuracy_n === null) assert(normal.every(d => d === 0));
  assert(!battle.started && battle.turn === 0 && !left.activeRequest && !right.activeRequest);
  const result = {source, target, move, normal, critical, crit_n: crit ?? 0, accuracy_n,
    source_hp: a.maxhp, target_hp: b.maxhp};
  // Even an immune target can enqueue a self-KO. Never resolve the queue.
  battle.faintQueue.length = 0;
  battle.log.length = 0;
  for (const side of battle.sides) side.destroy();
  battle.sides.fill(null);
  return result;
}

try {
  process.stdout.write(JSON.stringify(rows.map(probe)));
} finally {
  battle.destroy();
}
