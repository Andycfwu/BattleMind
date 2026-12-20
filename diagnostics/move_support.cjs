// Offline public Gen 1 OU support, independent of BattleMind's team pool.
// A pass means a single named move is legal on this synthetic spread. It says
// nothing about joint legality, usage, equipped moves, remaining PP or requests.
'use strict';
const assert = require('node:assert/strict');
const path = require('node:path');

const root = process.argv[2];
assert(path.isAbsolute(root), 'Expected the absolute path to the pinned Showdown checkout');
const {TeamValidator} = require(path.join(root, 'dist/sim/index.js'));
const validator = new TeamValidator('gen1ou');
assert.equal(validator.gen, 1);
assert.equal(validator.format.id, 'gen1ou');

// Match prepare_move_beliefs.py's public vocabulary. Mewtwo and Mew are
// Uber. Copied moves and transformations cannot identify original slots.
const excluded = new Set([
  'metronome', 'mimic', 'mirrormove', 'transform', 'nomove', 'struggle', 'fight', 'recharge',
  'dig', 'fly', 'guillotine', 'horndrill', 'fissure', 'doubleteam', 'minimize',
]);
const species = validator.dex.species.all()
  .filter(s => s.num >= 1 && s.num <= 149 && !s.forme && s.id !== 'ditto')
  .map(s => s.id).sort();
assert.equal(new Set(species).size, 148, 'Unexpected Gen 1 OU species catalog');
const candidates = validator.dex.moves.all()
  .filter(m => m.num >= 1 && m.num <= 164 && !excluded.has(m.id))
  .map(m => m.id).sort();

const moves = {};
for (const id of species) {
  // Validation can mutate its inputs, so use a fresh set for each combination.
  moves[id] = candidates.filter(move => validator.validateTeam([{
    species: id, level: 100, moves: [move],
    evs: {hp: 252, atk: 252, def: 252, spa: 252, spd: 252, spe: 252},
    ivs: {hp: 30, atk: 30, def: 30, spa: 30, spd: 30, spe: 30},
  }]) === null);
  assert(moves[id].length, `No legal named move found for ${id}`);
}
process.stdout.write(JSON.stringify({version: 'gen1ou-single-move-support-1', moves}));
