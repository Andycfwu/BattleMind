// Offline only. Time the unchanged worker's local functions on retained synthetic worlds.
'use strict';
const {readFileSync} = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const {performance} = require('node:perf_hooks');
const {createHash} = require('node:crypto');
const file = path.resolve('scripts/planning-sim.cjs');
const source = readFileSync(file);
assert.equal(createHash('sha256').update(source).digest('hex'),
  'baedf57d7fbf06ec75c3a2242b689f3a2f935775112ff3b95bfd39d182dae269');
const folder = path.resolve('runs/sim-capture-9a2-1');
const manifest = JSON.parse(readFileSync(path.join(folder,'manifest.json')));
const times = {build:0, step:0, decode:0, encode:0, evaluate:0};
function timed(fn,key) {
  return (...args) => {
    const start = performance.now();
    const result = fn(...args);
    times[key] += performance.now()-start;
    return result;
  };
}
// Expose timers only in this diagnostic process. Never edit or replace the installed worker.
process.argv[2] = path.resolve('.local/pokemon-showdown');
const local = {exports:{}};
new Function('require','module','timed',source.toString()+
  '\nbuild = timed(build,"build"); step = timed(step,"step");')(require,local,timed);
const evaluate = timed(local.exports.evaluate,'evaluate');
const decode = timed(JSON.parse,'decode'), encode = timed(JSON.stringify,'encode');
let nodes = 0;
for (const cell of manifest.blocks) {
  const bytes = readFileSync(path.join(folder,cell.name));
  assert.equal(createHash('sha256').update(bytes).digest('hex'),cell.sha);
  for (const line of bytes.toString().trim().split(/\r?\n/)) {
    const [request,expected] = JSON.parse(line);
    const result = evaluate(decode(JSON.stringify(request)));
    assert.deepEqual(JSON.parse(encode(result)),expected);
    nodes += result.length;
  }
  local.exports.clear();
}
assert.equal(nodes,17719);
process.stdout.write(JSON.stringify({nodes,ms:times}));
