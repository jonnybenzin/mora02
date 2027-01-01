#!/usr/bin/env node
/* Writes plan.json beside the poems: when which poem is on air (see js/poetry.js, `schedule`).
 *
 *     poetry-plan.js [--show]
 *
 * Writes only when there is something new: a poem came or was taken back, or a template was changed
 * in the pixel studio. So it may run as often as one likes. --show prints the next hour. */
'use strict';
const fs = require('fs'), path = require('path');
const root = path.join(__dirname, '..'), A = require(path.join(root, 'apps/pilot/ui/js/poetry.js'));
const poems = process.env.POETRY_DIR || path.join(root, 'output/_default/script-bot/final/poetry');
const looksDir = process.env.POETRY_TEMPLATES || path.join(root, 'apps/pilot/ui/pixel');
const read = (f) => JSON.parse(fs.readFileSync(f, 'utf8'));
const maybe = (f) => { try { return read(f); } catch (e) { if (e.code !== 'ENOENT') throw e; return null; } };

const file = path.join(poems, 'plan.json'), old = maybe(file), names = read(path.join(poems, 'index.json'));   // no list is a fault, an empty one is silence
const records = {};
A.KINDS.forEach((k) => { const r = maybe(path.join(looksDir, `poetry-${k}.json`)); if (r) records[k] = r; });
const looks = A.lookOf(records), lens = {};
names.forEach((n) => { lens[n] = A.lengthOf(A.script(read(path.join(poems, n + '.json')), looks), looks); });

const same = old && JSON.stringify(old.looks) === JSON.stringify(looks) && JSON.stringify(old.names) === JSON.stringify(names);
let plan = old;
if (same) console.log('nothing new');
else {
  plan = Object.assign(A.schedule(names, lens, looks, old, Date.now()), { names });
  fs.writeFileSync(file + '.tmp', JSON.stringify(plan));
  fs.renameSync(file + '.tmp', file);   // whole or not at all: the page may read it at any moment
  console.log(`plan written: ${plan.slots.length} slots, ${Math.round(plan.slots.reduce((s, x) => s + x.ms, 0) / 60000)} minutes`);
}
if (process.argv.includes('--show') && plan.slots.length) {
  for (let t = Date.now(), end = t + 3600000; t < end;) {
    const on = A.locate(plan, t), s = plan.slots[on.i];
    console.log(new Date(on.start).toLocaleTimeString('de-DE'), s.name, read(path.join(poems, s.name + '.json')).title, s.fresh ? '(new)' : '');
    t = on.start + s.ms;
  }
}
