// The poetry page's plan, offline:  node tests/ui/test_poetry_plan.js
'use strict';
const A = require('../../apps/pilot/ui/js/poetry.js');
let failed = 0;
const check = (what, ok, more) => { if (!ok) failed++; console.log(`[ ${ok ? ' ok ' : 'FAIL'} ] ${what}${ok ? '' : '  ' + JSON.stringify(more)}`); };
const MIN = 60000, H = 60 * MIN, T = 1.8e12;
const lens = new Proxy({}, { get: () => 6 * MIN });
const list = (p) => p.slots.map((s) => s.name).join(' ');
const at = (p, t) => p.slots[A.locate(p, t).i].name;
const down = (n) => Array.from({ length: n }, (_, i) => 'p' + String(100 + n - i));   // the newest first

let p = A.schedule(['c', 'b', 'a'], lens, {}, null, T);
check('the first plan: the newest, then back', list(p) === 'c b a' && at(p, T) === 'c' && at(p, T + 7 * MIN) === 'b', list(p));
check('it goes round when nothing new comes', at(p, T + 18 * MIN) === 'c' && at(p, T + 5 * 18 * MIN + 13 * MIN) === 'a' && A.locate(p, T + 19 * MIN).start === T + 18 * MIN);
let q = A.schedule(['d', 'c', 'b', 'a'], lens, {}, p, T + 8 * MIN);
check('what is on air ends in peace, then the new one, then the archive goes on', list(q) === 'b d a c b' && q.slots[0].at === T + 6 * MIN && q.slots[1].at === T + 12 * MIN, list(q));
check('the round after that begins with the new one', at(q, T + 36 * MIN) === 'd', at(q, T + 36 * MIN));
q = A.schedule(['d', 'c', 'b', 'a'], lens, {}, p, T + 11.5 * MIN);
check('what starts within a minute stays too', list(q) === 'b a d c b a', list(q));
q = A.schedule(['c', 'a'], lens, {}, p, T + 8 * MIN);
check('a poem taken back while on air is gone at once', q.slots[0].at === T + 8 * MIN && !list(q).includes('b'), list(q));

// a day and more with hundreds of poems, a new one every hour
let names = down(200), plan = A.schedule(names, lens, {}, null, T), seen = {}, late = 0, holes = 0;
for (let h = 1; h <= 30; h++) {
  names = down(200 + h); const now = T + h * H + 1234;
  const next = A.schedule(names, lens, {}, plan, now), a = A.locate(plan, now), b = A.locate(next, now);
  if (plan.slots[a.i].name !== next.slots[b.i].name || a.start !== b.start) holes++;
  const first = next.slots.find((s) => s.name === names[0]);
  late = Math.max(late, first.at - now);
  next.slots.forEach((s, i) => { if (i && s.at !== next.slots[i - 1].at + next.slots[i - 1].ms) holes++; });
  for (let t = now; t < now + H; t += 3 * MIN) seen[at(next, t)] = 1;
  plan = next;
}
check('changing the plan never cuts what is on air', holes === 0, holes);
check('a new poem starts within one poem and a minute', late <= 7 * MIN, late / MIN);
check('the archive moves on: all 230 poems were on air', Object.keys(seen).length === 230, Object.keys(seen).length);
check('without a plan a new poem comes next', A.next(['d', 'c', 'b', 'a'], 'b', 'c') === 'd' && A.next(['d', 'c', 'b', 'a'], 'd', 'd') === 'c' && A.next(['c', 'b', 'a'], 'a', 'c') === 'c');
console.log(failed ? `\n${failed} failed` : '\nall passed');
process.exit(failed ? 1 : 0);
