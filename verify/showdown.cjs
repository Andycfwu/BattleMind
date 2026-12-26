// Build time only. Decode an already completed, redacted public replay using
// the pinned PS client. No DOM, server, simulator, browser assets or player.
const vm = require("node:vm");
const fs = require("node:fs");
const {createHash} = require("node:crypto");
const assert = require("node:assert/strict");

const context = {location: {host: "localhost", protocol: "file:"}, $: {easing: {}}};
context.window = context.exports = context.self = context;
context.Config = {routes: {client: "localhost", root: "localhost"}, customcolors: {}};
vm.createContext(context);
for (const [filename, digest] of [
  [".local/viewer-assets/data.js", "5f2e380d931900bbdb362cbb4d9cc1527dee2191119e602b3a07a7909b18685c"],
  [".local/viewer-assets/renderer.js", "e8753729ab3c296a6c76ce35f6ce5baa930246f5faf68f1eda718a955324eddd"],
]) {
  const bytes = fs.readFileSync(filename);
  assert.equal(createHash("sha256").update(bytes).digest("hex"), digest);
  vm.runInContext(bytes.toString("utf8"), context, {filename});
}
const Battle = vm.runInContext("Battle", context);
const battle = new Battle({id: "battle-gen1ou-1", log: [], isReplay: true,
  paused: true, debug: true, autoresize: false});
battle.stepQueue = JSON.parse(fs.readFileSync(0, "utf8"));
const cues = [];
const remaining = [6, 6];
let sides = [null, null];
for (const [i, line] of battle.stepQueue.entries()) {
  battle.currentStep = i;
  battle.run(line);
  const [, kind, actor, move] = line.split("|");
  if (kind === "faint") remaining[Number(actor[1])-1]--;
  if (battle.turn < 1) continue;
  sides = [battle.p1, battle.p2].map((side, j) => {
    const p = side.active[0];
    if (!p) return {...sides[j], hp: 0, status: "fnt", remaining: remaining[j]};
    assert.equal(p.maxhp, 100);
    return {name: p.speciesForme, hp: p.hp, status: p.fainted ? "fnt" : p.status, remaining: remaining[j]};
  });
  cues.push({turn: battle.turn, kind, sides, move: kind === "move" ? move : undefined});
}
assert.deepEqual(remaining, [0, 3]);
process.stdout.write(JSON.stringify(cues));
