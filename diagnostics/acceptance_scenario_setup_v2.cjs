// Test-only initialization, loaded with NODE_OPTIONS in an owned local server.
// No choice/transport/instrumentation/mechanics method is replaced. After the
// first request boundary this wrapper delegates without touching battle state.
const fs = require('node:fs');
const path = require('node:path');
const root = process.env.BM_SCENARIO_ENGINE;
const output = process.env.BM_SCENARIO_SETUP_LOG;
const name = process.env.BM_SCENARIO_NAME;
if (!root || !output || !['wrap', 'clamp', 'fight', 'struggle', 'stale', 'replace_cancel'].includes(name)) {
  throw new Error('Explicit isolated scenario environment required');
}
const {Battle} = require(path.join(root, 'dist/sim/battle.js'));
const original = Battle.prototype.makeRequest;
const initialized = new WeakSet();
let count = 0;
Battle.prototype.makeRequest = function (type) {
  if (type === 'move' && !initialized.has(this)) {
    if (++count !== 1 || this.turn !== 1 || this.gen !== 1 || this.format.id !== 'gen1ou') {
      throw new Error('Scenario setup is single-use, first Gen 1 OU request only');
    }
    initialized.add(this);
    this.resetRNG([1, 2, 3, 4]);
    // Find the subject by its setup team, never by an account name. This identity
    // is setup-only and is not passed to client policies.
    const subjectSpecies = {wrap:'dragonite', clamp:'cloyster', fight:'rhydon',
      struggle:'alakazam', stale:'alakazam', replace_cancel:'alakazam'}[name];
    const subject = this.sides.flatMap(s => s.active).find(p => p.species.id === subjectSpecies);
    if (!subject) throw new Error('Unexpected scenario teams');
    const foe = subject.foes()[0];
    if (['wrap', 'clamp', 'fight'].includes(name)) {
      const attacker = name === 'fight' ? foe : subject;
      const defender = name === 'fight' ? subject : foe;
      const move = this.dex.moves.get(name === 'clamp' ? 'clamp' : 'wrap');
      if (!attacker.moveSlots.some(m => m.id === move.id)) throw new Error('Lock move absent');
      this.lastDamage = 1;
      if (!attacker.addVolatile('partialtrappinglock', attacker, move)) throw new Error('Lock setup failed');
      // Source: gen1/conditions.ts onStart/onDisableMove. Model an established
      // third selection in a five-turn lock; no battle is played to search for it.
      const lock = attacker.volatiles.partialtrappinglock;
      lock.duration = 3; lock.totalDuration = 5; lock.damage = 1;
      attacker.side.lastSelectedMove = move.id;
      attacker.side.lastSelectedMoveSlot = attacker.moveSlots.findIndex(m => m.id === move.id);
      attacker.lastMove = move; attacker.lastMoveTargetLoc = 1;
      if (name === 'fight') defender.volatiles.partiallytrapped.maybeLocked = true;
      this.runEvent('DisableMove', attacker);
      this.runEvent('DisableMove', defender);
    } else if (name === 'struggle') {
      // Official tests also manipulate moveSlots PP directly; request generation
      // and chooseMove's no-enabled-moves branch remain the pinned implementation.
      for (const slot of subject.moveSlots) slot.pp = 0;
    }
    fs.writeFileSync(output, JSON.stringify({schema:'bm-scenario-setup-1', name,
      turn:this.turn, subject_side:subject.side.id, subject_species:subject.species.id,
      seed:[1,2,3,4], setup_only:true, applied_before_first_request:true,
      pp:subject.moveSlots.map(m => ({id:m.id,pp:m.pp})),
      maybeLocked:subject.maybeLocked,
      lock:subject.getSemiLockedMove() || null,
      partiallyTrapped:!!subject.volatiles.partiallytrapped}) + '\n', {flag:'wx'});
  }
  return original.call(this, type);
};
