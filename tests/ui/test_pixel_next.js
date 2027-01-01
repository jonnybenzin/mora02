// The copy of the pixel engine (js/pixel-motion-next.js): the old is untouched, the new arrives.
//     node tests/ui/test_pixel_next.js
const fs = require('fs'), path = require('path'), ui = path.join(__dirname, '../../apps/pilot/ui');
const O = require(ui + '/js/pixel-motion.js'), N = require(ui + '/js/pixel-motion-next.js');
let failed = 0;
const check = (what, ok, more) => { if (!ok) failed++; console.log(`[ ${ok ? ' ok ' : 'FAIL'} ] ${what}${ok ? '' : '  ' + JSON.stringify(more)}`); };
const sheetsOf = (P, d) => d.frames.map((f) => P.sheetFromCells(d.grid.W, d.grid.H, f.rows.flatMap((r, y) => [...r].flatMap((c, x) => (c === '.' || c === ' ' ? [] : [[x, y, c === '#' ? 0 : parseInt(c, 36) || 0]]))), f.name));
const records = JSON.parse(fs.readFileSync(ui + '/pixel/index.json')).animations.map((n) => JSON.parse(fs.readFileSync(`${ui}/pixel/${n}.json`)));

const bad = [];
for (const d of records) for (const loop of [true, false]) {
  if (d.frames.length < 2) continue;
  const films = [O, N].map((P) => P.sequence(sheetsOf(P, d), { ...d.motion, times: d.frames }, loop));
  for (let i = 0; i <= 12; i++) if (JSON.stringify(O.at(films[0], films[0].total * i / 12)) !== JSON.stringify(N.at(films[1], films[1].total * i / 12))) { bad.push(d.name); break; }
}
check(`${records.length} saved animations look the same in the copy`, !bad.length, bad);

const A = N.sheetFromText('MORA'), B = N.sheetFromText('POEM'), C = N.sheetFromText('AO');
const cells = (s) => s.cells.map((c) => `${c.x},${c.y}`).sort().join(' ');
const seen = (rects) => [...new Set(rects.filter((r) => r.a > 0.01).map((r) => `${Math.round(r.x * 100) / 100},${Math.round(r.y * 100) / 100}`))].sort().join(' ');
const solid = (rects) => rects.every((r) => r.a <= 0.01 || (r.a > 0.99 && Math.abs(r.s - 1) < 1e-9 && Math.abs(r.r % 90) < 1e-9));
const rand = N.rng(5), wrong = { ends: [], axis: [], jump: [], bends: [], same: [] };
let n = 0;
for (const move of Object.keys(N.MOVES)) for (const dir of N.MOVES[move]) for (const order of N.ORDERS) {
  const o = { move, dir, order, flip: rand() < 0.5, turns: Math.floor(rand() * 9), detour: Math.floor(rand() * 9), turn: 1, turnLen: rand(), turnVar: rand(), speedVar: rand(), mirror: rand() < 0.4,
    back: rand() < 0.4, rounds: 1 + Math.floor(rand() * 2), stagger: rand() * 0.9, zDepth: rand() * 6, snap: rand() < 0.3, seed: Math.floor(rand() * 1e6), duration: 1000, hold: 200 };
  const s = N.sequence([A, B, C], o), name = [move, dir || '-', order].join(' ');
  n++;
  s.plans.forEach((pl, i) => {
    const to = o.back ? [1, 2, 1, 0][i % 4] : [1, 2, 0][i % 3], from = o.back ? [0, 1, 2, 1][i % 4] : i % 3;
    for (const [t, k] of [[0, from], [1, to]]) {
      const f = N.frame({ ...pl, tracks: pl.tracks.filter(Boolean) }, t), want = cells(N.normalize([A, B, C])[k]);
      if (seen(f.rects) !== want || !solid(f.rects)) wrong.ends.push(`${name} #${i}@${t} ${seen(f.rects) !== want ? "cells" : ""} ${JSON.stringify(f.rects.filter((r) => r.a > 0.01 && !(r.a > 0.99 && Math.abs(r.s - 1) < 1e-9)).slice(0, 1))}`);
    }
    for (const tr of pl.tracks.filter(Boolean).map((q) => q.src || q)) {
      if (tr.pts.some((p, j) => j && (p[0] !== tr.pts[j - 1][0]) === (p[1] !== tr.pts[j - 1][1]))) wrong.axis.push(name);
      if (tr.bends.some((q) => Math.abs(q.by) !== 90 || q.at >= tr.pts.length - 1)) wrong.bends.push(name);
    }
    // no jump on the way: a pixel in sight never moves further between two looks than its speed allows
    let last = null;
    for (let t = 0; t <= 1.0001 && !o.snap; t += 0.005) {
      const f = N.frame({ ...pl, tracks: pl.tracks.filter(Boolean) }, t);
      if (last && f.rects.some((r, j) => r.a > 0.05 && last[j].a > 0.05 && Math.hypot(r.x + r.s / 2 - last[j].x - last[j].s / 2, r.y + r.s / 2 - last[j].y - last[j].s / 2) > 14)) { wrong.jump.push(`${name}@${t.toFixed(3)}`); break; }
      last = f.rects;
    }
  });
  if (JSON.stringify(N.at(s, 555)) !== JSON.stringify(N.at(N.sequence([A, B, C], o), 555))) wrong.same.push(name);
}
check(`${n} combinations: every way starts on its picture and ends on the next`, !wrong.ends.length, wrong.ends.slice(0, 8));
check('one axis at a time', !wrong.axis.length, wrong.axis.slice(0, 5));
check('nothing jumps', !wrong.jump.length, wrong.jump.slice(0, 5));
check('a turn is a quarter, at a corner', !wrong.bends.length, wrong.bends.slice(0, 5));
check('the same seed, the same film', !wrong.same.length, wrong.same.slice(0, 5));

const dot = (x, y) => N.sheetFromCells(12, 12, [[x, y, 0]]);
const film = (o) => N.plan(dot(1, 1), dot(9, 8), { move: 'morph', turn: 1, zDepth: 0, stagger: 0, seed: 3, ...o });
check('Turns is the number of corners', [1, 3, 5, 8].every((k) => film({ turns: k, detour: 0 }).tracks[0].pts.length - 2 === k), [1, 3, 5, 8].map((k) => film({ turns: k, detour: 0 }).tracks[0].pts.length - 2));
const share = (len) => { const pl = film({ turns: 3, turnLen: len }); let k = 0; for (let t = 0; t < 1; t += 0.001) { const r = N.frame(pl, t).rects[0].r; if (Math.abs(r / 90 - Math.round(r / 90)) > 0.01) k++; } return k / 1000; };
check('Rotation length: from a click to nearly the whole way', share(0) < 0.2 && share(0.5) > share(0) && share(1) > share(0.5) + 0.1, [share(0), share(0.5), share(1)]);
const straight = N.plan(dot(1, 1), dot(9, 1), { move: 'morph', turn: 1, turns: 0, seed: 1 });
check('no corner, no turn', [0.2, 0.5, 0.8].every((t) => N.frame(straight, t).rects[0].r === 0));
const M = N.sheetFromText('M'), W_ = N.sheetFromText('O'), half = N.plan(M, W_, { move: 'morph', mirror: true, turns: 4, turn: 1, seed: 9 }), tr0 = (i) => half.tracks[i].x1 === 2 && half.tracks[i].x0 === 2;
const spots = (flip) => N.frame(half, 0.45).rects.map((r, i) => { const x = r.x + r.s / 2; return tr0(i) ? '' : `${(flip ? 5 - x : x).toFixed(3)},${r.y.toFixed(3)}`; }).filter(Boolean);
const right = new Set(spots(true)); check('Mirror: the halves move alike', spots(false).every((p) => right.has(p)), spots(false));
const svg = N.toAnimatedSvg(N.sequence([A, B], { move: 'vortex', dir: 'in', turn: 1, turns: 5, blur: 1, seed: 2 }), { cell: 6 });
check('the exported film has no broken number', !/NaN|undefined|Infinity/.test(svg) && svg.includes('animateTransform'));
// the exported turn follows the shown one, also a quick one between two samples
const quick = N.sequence([dot(1, 1), dot(9, 8)], { move: 'morph', turn: 1, turns: 1, turnLen: 0, zDepth: 0, stagger: 0, seed: 3 });
const degs = /type="rotate" values="([^"]*)"/.exec(N.toAnimatedSvg(quick, { fps: 12 }))[1].split(';').map((v) => Number(v.split(' ')[0]));
check('a quick turn is not lost in the export, nor turned back', Math.max(...degs.map((d, i) => (i ? Math.abs(d - degs[i - 1]) : 0))) >= 45 && Math.abs(degs[degs.length - 1]) % 90 < 1e-6, degs);
console.log(failed ? `${failed} failed` : 'all passed'); process.exit(failed ? 1 : 0);
