/* pixel-motion-next.js — a COPY of pixel-motion.js to try new movements in (pixel-next.html).
 * Nothing but that page loads it. Everything the original can do comes out of it unchanged;
 * the new part (planNext, sampleNext) works as soon as `move` is set. Below, the original's words:
 *
 * pixel-motion.js — the mora02 pixel motion engine.
 *
 * One file, no dependencies, runs in the browser (window.PixelMotion) and under
 * Node (module.exports / `node pixel-motion.js --help`). The maths lives here
 * once; renderers (SVG in the UI, canvas in the lab, the SMIL export below) only
 * draw what `frame()` returns, so the live loader and the exported file agree.
 *
 * Vocabulary (the same one the Blender logo animator uses, scripts/blender/):
 *   sheet   a pixel picture: grid w×h plus the cells that are on
 *   plan    a transition from sheet A to sheet B: one track per cell that moves,
 *           appears or vanishes, each with its own delay, depth and leg order
 *   frame   the plan sampled at a time 0..1: rectangles in cell units after the
 *           perspective projection (x, y, size, alpha, colour)
 *   sequence several plans in a row, loopable; tracks keep their identity across
 *           plan borders so an exported rect never jumps
 *
 * The one rule of the look: a pixel moves along ONE axis at a time, on the grid.
 * A travel is a chain of legs (lift in z, run in x, run in y, drop in z), never a
 * diagonal or a curve, and a pixel never changes size by itself: depth makes it
 * look smaller through the camera, that is all. A pixel that travels, comes or goes may
 * turn by 90° or 180° over its whole way; one that stays, stays.
 *
 * Parameters (all optional, see DEFAULTS): gridW, gridH, duration, stagger, zDepth, focal,
 * alphaVar, depthFade, appearFade, colorVar, palette, blur (ghost copies), snap, turn, ease, hold, seed.
 */
(function (root, factory) {
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.PixelMotionNext = api;
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  // ---------------------------------------------------------------- random
  // mulberry32: tiny, deterministic, good enough for motion. Same seed, same film.
  function rng(seed) {
    let a = (seed >>> 0) || 1;
    const next = () => {
      a = (a + 0x6d2b79f5) | 0;
      let t = Math.imul(a ^ (a >>> 15), 1 | a);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
    next.range = (lo, hi) => lo + (hi - lo) * next();
    next.pick = (arr) => arr[Math.floor(next() * arr.length)];
    next.sign = () => (next() < 0.5 ? -1 : 1);
    next.shuffle = (arr) => {
      const out = arr.slice();
      for (let i = out.length - 1; i > 0; i--) {
        const j = Math.floor(next() * (i + 1));
        [out[i], out[j]] = [out[j], out[i]];
      }
      return out;
    };
    return next;
  }

  // Any value becomes a seed: numbers as they are, strings hashed (FNV-1a).
  function seedOf(x) {
    if (typeof x === "number") return x >>> 0;
    if (x === undefined || x === null) return (Date.now() ^ (Math.random() * 0xffffffff)) >>> 0;
    let h = 2166136261;
    for (const ch of String(x)) {
      h ^= ch.charCodeAt(0);
      h = Math.imul(h, 16777619);
    }
    return h >>> 0;
  }

  // ---------------------------------------------------------------- sheets
  // The 5×5 pixel font (the Blender tool's letters; copied from pixeltext.js).
  const FONT = {
    A: ["#####", "#...#", "#####", "#...#", "#...#"],
    B: ["#####", "#...#", "####.", "#...#", "#####"],
    C: ["#####", "#....", "#....", "#....", "#####"],
    D: ["####.", "#...#", "#...#", "#...#", "####."],
    E: ["#####", "#....", "#####", "#....", "#####"],
    F: ["#####", "#....", "#####", "#....", "#...."],
    G: ["#####", "#....", "#..##", "#...#", "#####"],
    H: ["#...#", "#...#", "#####", "#...#", "#...#"],
    I: [".#.", ".#.", ".#.", ".#.", ".#."],
    J: ["....#", "....#", "....#", "#...#", "#####"],
    K: ["#...#", "#..#.", "###..", "#..#.", "#...#"],
    L: ["#....", "#....", "#....", "#....", "#####"],
    M: ["#####", "#.#.#", "#.#.#", "#.#.#", "#.#.#"],
    N: ["#####", "#...#", "#...#", "#...#", "#...#"],
    O: ["#####", "#...#", "#...#", "#...#", "#####"],
    P: ["#####", "#...#", "#####", "#....", "#...."],
    Q: ["#####", "#...#", "#...#", "#.#.#", "#####"],
    R: ["#####", "#...#", "####.", "#...#", "#...#"],
    S: ["#####", "#....", "#####", "....#", "#####"],
    T: ["#####", "..#..", "..#..", "..#..", "..#.."],
    U: ["#...#", "#...#", "#...#", "#...#", "#####"],
    V: ["#...#", "#...#", "#...#", "#...#", "####."],
    W: ["#.#.#", "#.#.#", "#.#.#", "#.#.#", "#####"],
    X: ["#...#", "#...#", ".###.", "#...#", "#...#"],
    Y: ["#...#", "#...#", "#####", "..#..", "..#.."],
    Z: ["#####", "....#", ".###.", "#....", "#####"],
    0: [".###.", "#...#", "#...#", "#...#", ".###."],
    1: ["#####", "....#", "....#", "....#", "....#"],
    2: ["#####", "....#", "#####", "#....", "#####"],
    3: ["#####", "....#", "#####", "....#", "#####"],
    4: ["#...#", "#...#", "#####", "....#", "....#"],
    5: ["#####", "#....", "####.", "....#", "####."],
    6: ["#....", "#....", "#####", "#...#", "#####"],
    7: ["#####", "....#", "..###", "....#", "....#"],
    8: ["#####", "#...#", "#####", "#...#", "#####"],
    9: ["#####", "#...#", "#####", "....#", "....#"],
    " ": [".", ".", ".", ".", "."],
    ".": [".....", ".....", ".....", ".....", "..#.."],
    "!": ["..#..", "..#..", "..#..", ".....", "..#.."],
    "-": [".....", ".....", ".####", ".....", "....."],
    "+": [".....", "..#..", "#####", "..#..", "....."],
  };

  // Rows of '#'/'.' (also 'X'/'o' or '1'/'0') → sheet. The authoring format of
  // the Blender tool and of pixeltext.js.
  function sheetFromGrid(rows, name) {
    const cells = [];
    rows.forEach((row, y) => {
      for (let x = 0; x < row.length; x++) {
        if ("#X1".includes(row[x])) cells.push({ x, y, c: 0 });
      }
    });
    return { w: Math.max(...rows.map((r) => r.length)), h: rows.length, cells, name: name || "grid" };
  }

  // Text → sheet via FONT, letters a `gap` apart, lines a `lineGap` apart.
  function sheetFromText(text, opts = {}) {
    const gap = opts.gap ?? 1, lineGap = opts.lineGap ?? 1;
    const lines = String(text).toUpperCase().split("\n");
    const cells = [];
    let w = 0, y0 = 0;
    for (const line of lines) {
      let x0 = 0;
      for (const ch of line) {
        const glyph = FONT[ch] || FONT["?"] || FONT["."];
        glyph.forEach((row, y) => {
          for (let x = 0; x < row.length; x++) if (row[x] === "#") cells.push({ x: x0 + x, y: y0 + y, c: 0 });
        });
        x0 += glyph[0].length + gap;
      }
      w = Math.max(w, x0 - gap);
      y0 += 5 + lineGap;
    }
    return { w, h: y0 - lineGap, cells, name: text };
  }

  // Cells on an explicit grid, e.g. from the painter: [[x,y],...] or [{x,y,c}].
  function sheetFromCells(w, h, cells, name) {
    return { w, h, name: name || "cells", cells: cells.map((p) => (Array.isArray(p) ? { x: p[0], y: p[1], c: p[2] || 0 } : { c: 0, ...p })) };
  }

  // SVG markup → sheet. Reads every <rect> and every <path> whose bounding box is
  // one cell (the way penpot-to-icons.py writes the logos: one square per pixel).
  // `cell` is the pixel size of one cell; when absent, the smallest square wins.
  // With `symbol`, only that <symbol id> of a sprite is read.
  function sheetFromSvg(svg, opts = {}) {
    let src = String(svg);
    if (opts.symbol) {
      const m = src.match(new RegExp(`<symbol[^>]*id="${opts.symbol}"[\\s\\S]*?</symbol>`));
      if (!m) throw new Error(`symbol #${opts.symbol} not found`);
      src = m[0];
    }
    const boxes = [];
    for (const r of src.matchAll(/<rect\b([^>]*)>/g)) {
      const a = (n) => parseFloat((r[1].match(new RegExp(`\\b${n}="([^"]+)"`)) || [])[1]);
      boxes.push({ x: a("x") || 0, y: a("y") || 0, w: a("width"), h: a("height") });
    }
    for (const p of src.matchAll(/\bd="([^"]+)"/g)) {
      const nums = p[1].match(/-?\d*\.?\d+(?:e-?\d+)?/g).map(Number);
      const xs = nums.filter((_, i) => i % 2 === 0), ys = nums.filter((_, i) => i % 2 === 1);
      const x = Math.min(...xs), y = Math.min(...ys);
      boxes.push({ x, y, w: Math.max(...xs) - x, h: Math.max(...ys) - y });
    }
    const vb = (src.match(/viewBox="([^"]+)"/) || [])[1];
    const [vx, vy, vw, vh] = vb ? vb.split(/[\s,]+/).map(Number) : [0, 0, 0, 0];
    const cell = opts.cell || Math.min(...boxes.map((b) => Math.min(b.w, b.h)).filter((v) => v > 0));
    const seen = new Set(), cells = [];
    for (const b of boxes) {
      // a bigger box (a bar drawn as one rect) is split into cells
      for (let yy = 0; yy < Math.round(b.h / cell); yy++) {
        for (let xx = 0; xx < Math.round(b.w / cell); xx++) {
          const cx = Math.round((b.x - vx) / cell) + xx, cy = Math.round((b.y - vy) / cell) + yy;
          const k = cx + "," + cy;
          if (!seen.has(k)) { seen.add(k); cells.push({ x: cx, y: cy, c: 0 }); }
        }
      }
    }
    const w = vw ? Math.round(vw / cell) : Math.max(...cells.map((c) => c.x)) + 1;
    const h = vh ? Math.round(vh / cell) : Math.max(...cells.map((c) => c.y)) + 1;
    return { w, h, cells, name: opts.symbol || "svg" };
  }

  // Put sheets of different sizes on one common grid, each centred. The grid is
  // at least minW×minH (the stage, e.g. 16×9 over a video) and never smaller
  // than the biggest picture.
  function normalize(sheets, minW = 0, minH = 0) {
    const W = Math.max(1, minW | 0, ...sheets.map((s) => s.w));
    const H = Math.max(1, minH | 0, ...sheets.map((s) => s.h));
    return sheets.map((s) => {
      const dx = Math.floor((W - s.w) / 2), dy = Math.floor((H - s.h) / 2);
      return { w: W, h: H, name: s.name, cells: s.cells.map((c) => ({ x: c.x + dx, y: c.y + dy, c: c.c || 0 })) };
    });
  }

  // ---------------------------------------------------------------- planning
  const DEFAULTS = {
    gridW: 0,       // stage width in cells (0 = as wide as the widest picture)
    gridH: 0,       // stage height in cells (0 = as tall as the tallest picture)
    aspect: "",     // "16:9": the stage is the smallest multiple of that ratio the pictures fit in (overrides gridW/H)
    style: "morph", // morph | morph-left | morph-right | morph-up | morph-down | slide-left | slide-right | slide-up | slide-down | zoom-in | zoom-out
    duration: 900,  // ms for one transition (token: motion.pixel.travel)
    hold: 400,      // ms the picture rests before the next transition
    stagger: 0.45,  // 0..1 share of the duration over which the cells start
    zDepth: 1.5,    // depth excursion in cell units (0 = flat)
    focal: 24,      // camera distance in cell units (smaller = stronger perspective)
    snap: false,    // true: a running pixel hops from cell to cell instead of sliding
    turn: 0,        // 0..1 share of the pixels on their way that turn (90° or 180°), in every style
    alphaVar: 0.4,  // 0..1 how much a travelling cell may dim (random per cell)
    depthFade: 0.5, // 0..1 how much depth takes from alpha: 0 none, 1 gone at full depth (only away from the camera)
    appearFade: 1,  // 0..1 share of its way over which a cell that appears or vanishes fades (0 = it is there or not)
    colorVar: 0.2,  // 0..1 share of travelling cells that borrow a palette colour
    palette: [],    // colours to borrow from (tokens in the UI, hex in exports)
    blur: 0,        // number of ghost copies trailing a cell (motion blur)
    ghostGap: 0.035, // time distance between ghosts, in plan time 0..1
    ease: "inout",  // "inout" | "out" | "linear" (even speed: with hold 0 a loop runs through its pictures without slowing at each)
    seed: undefined,
    // the new part; without `move` none of it counts
    move: "",         // how: see MOVES
    dir: "",          // where to: see MOVES[move]; "random" one for each picture, "each" one for each pixel
    order: "random",  // who starts first: see ORDERS
    flip: false,      // the order the other way round
    turns: 0,         // changes of direction on the way (0: the shortest way, that is one at most)
    detour: 2,        // how far a turn may lead off the straight way, in cells
    turnLen: 0.4,     // 0..1 how long a pixel turns around a corner: 0 a click, 1 from the middle of one leg to that of the next
    turnVar: 0,       // 0..1 how much that differs from corner to corner
    speedVar: 0,      // 0..1 how much faster than the slowest a pixel may be
    mirror: false,    // left and right half move alike
    back: false,      // the film returns through the same pictures, every way played backwards
    rounds: 1,        // so many rounds until the film repeats, each with chances of its own
  };

  const EASE = {
    linear: (p) => p,
    out: (p) => 1 - (1 - p) * (1 - p) * (1 - p),
    inout: (p) => (p < 0.5 ? 4 * p * p * p : 1 - Math.pow(-2 * p + 2, 3) / 2),
  };

  // Pair the cells of A with the cells of B. Greedy nearest neighbour for small
  // sheets; for big ones (100×100 and up) a scanline pairing, which is O(n log n).
  function match(aCells, bCells, rand) {
    const small = aCells.length <= bCells.length ? aCells : bCells;
    const large = small === aCells ? bCells : aCells;
    const pairs = [], used = new Uint8Array(large.length);
    if (small.length * large.length > 2.5e6) {
      const key = (c) => c.y * 1e4 + c.x;
      const s = small.slice().sort((p, q) => key(p) - key(q)), l = large.slice().sort((p, q) => key(p) - key(q));
      const step = l.length / s.length;
      s.forEach((c, i) => { const j = Math.min(l.length - 1, Math.floor(i * step)); pairs.push([c, l[j]]); used[large.indexOf(l[j])] = 1; });
    } else {
      for (const c of rand.shuffle(small)) {
        let best = -1, bd = Infinity;
        for (let j = 0; j < large.length; j++) {
          if (used[j]) continue;
          const d = (large[j].x - c.x) ** 2 + (large[j].y - c.y) ** 2;
          if (d < bd) { bd = d; best = j; }
        }
        used[best] = 1;
        pairs.push([c, large[best]]);
      }
    }
    const rest = large.filter((_, j) => !used[j]);
    const aFirst = small === aCells;
    return { moves: pairs.map(([s, l]) => (aFirst ? [s, l] : [l, s])), appear: aFirst ? rest : [], vanish: aFirst ? [] : rest };
  }

  const STYLES = ["morph", "morph-left", "morph-right", "morph-up", "morph-down", "slide-left", "slide-right", "slide-up", "slide-down", "zoom-in", "zoom-out"];

  // The pairing of a morph with a direction: a pixel moves along its own row or column and
  // only that way, so nothing crosses and nothing leaves the picture. Every pixel of B takes
  // the nearest one behind it, the foremost first. What is left over stays inside too: a new
  // pixel parts from the nearest one behind it, an old one runs into the nearest one ahead;
  // only where the row has none does it fade, drifting a little the same way (plan()).
  function matchAlong(aCells, bCells, vx, vy) {
    const line = (c) => (vx ? c.y : c.x), way = (c) => (vx ? c.x * vx : c.y * vy);
    const lines = new Map(), at = (c) => { const k = line(c); if (!lines.has(k)) lines.set(k, { a: [], b: [] }); return lines.get(k); };
    aCells.forEach((c) => at(c).a.push(c)); bCells.forEach((c) => at(c).b.push(c));
    const moves = [], appear = [], vanish = [];
    for (const { a, b } of lines.values()) {
      const front = (p, q) => way(q) - way(p);
      a.sort(front); b.sort(front);
      const free = a.slice();
      for (const t of b) {
        const i = free.findIndex((f) => way(f) <= way(t));
        if (i >= 0) { moves.push([free[i], t]); free.splice(0, i + 1).slice(0, i).forEach((f) => vanish.push(f)); continue; }
        const from = a.find((f) => way(f) <= way(t));
        if (from) moves.push([from, t]); else appear.push(t);
      }
      vanish.push(...free);
    }
    const gone = vanish.filter((f) => {
      const l = lines.get(line(f)).b.filter((t) => way(t) >= way(f));
      if (l.length) moves.push([f, l[l.length - 1]]);
      return !l.length;
    });
    return { moves, appear, vanish: gone };
  }

  // A plan from sheet a to sheet b (same grid, see normalize()).
  function plan(a, b, opts = {}) {
    const o = { ...DEFAULTS, ...opts };
    if (o.move) return planNext(a, b, o);
    const rand = rng(seedOf(o.seed));
    const track = (kind, from, to) => ({
      kind, x0: from.x, y0: from.y, x1: to.x, y1: to.y, c0: from.c || 0, c1: to.c || 0,
      d: rand(),                     // start delay share
      zs: rand.sign(), zk: rand.range(0.4, 1), // depth direction and amount
      xy: rand() < 0.5,              // run x first, then y (or the other way)
      lift: rand() < 0.75,           // travel at depth (lift, run, drop) or flat
      turn: rand() < o.turn ? rand.pick([90, 180]) * rand.sign() : 0, // turned at the end of its way
      av: rand(),                    // dimming amount
      col: rand() < o.colorVar && o.palette.length ? rand.pick(o.palette) : null,
    });
    let tracks;
    const style = o.style || "morph";
    const along = style.startsWith("morph-");
    if (along || style.startsWith("slide-")) {
      // slide: the old picture slides off one edge, the new one comes in from the other;
      // morph: the old picture becomes the new one, every pixel on its way in that direction.
      // Leading edge first; straight runs only, no lift
      const dir = style.slice(6);
      const vx = dir === "right" ? 1 : dir === "left" ? -1 : 0, vy = dir === "down" ? 1 : dir === "up" ? -1 : 0;
      const span = (vx ? a.w : a.h) + 1;
      const lead = (c) => (vx ? (vx > 0 ? c.x : a.w - 1 - c.x) / Math.max(1, a.w - 1) : (vy > 0 ? c.y : a.h - 1 - c.y) / Math.max(1, a.h - 1));
      const straight = (tr, c) => ({ ...tr, lift: false, d: lead(c) * 0.8 + rand() * 0.2 });
      // without a partner: up to a quarter of the picture along, never over its edge, flat and fading all the way
      const drift = (c, s) => {
        const dx = vx * s, dy = vy * s, room = dx ? (dx > 0 ? a.w - 1 - c.x : c.x) : dy > 0 ? a.h - 1 - c.y : c.y;
        const k = Math.min(room, Math.ceil((vx ? a.w : a.h) / 4));
        return { x: c.x + dx * k, y: c.y + dy * k, c: c.c };
      };
      const adrift = (tr, c) => ({ ...straight(tr, c), zk: 0, fade: 1 });
      const m = along && matchAlong(a.cells, b.cells, vx, vy);
      tracks = along ? [
        ...m.moves.map(([f, t]) => straight(track("move", f, t), f)),
        ...m.appear.map((t) => adrift(track("in", drift(t, -1), t), t)),
        ...m.vanish.map((f) => adrift(track("out", f, drift(f, 1)), f)),
      ] : [
        ...a.cells.map((c) => straight(track("move", c, { x: c.x + vx * span, y: c.y + vy * span, c: c.c }), c)),
        ...b.cells.map((c) => straight(track("move", { x: c.x - vx * span, y: c.y - vy * span, c: c.c }, c), c)),
      ];
    } else if (style === "zoom-in" || style === "zoom-out") {
      // zoom-in: the old picture grows past the camera, the new one comes out of the middle;
      // zoom-out the reverse. How far is fixed (near, far: the size at the outer end), because
      // out of depth and focal it was a mere cross-fade with some settings and pixels of 70
      // times their size with others. Depth only spreads it: at 0 the picture zooms as one.
      const near = Math.log(2.5), far = Math.log(0.05), into = style === "zoom-in";
      const spread = Math.min(1, Math.max(0, o.zDepth) / 12) * 0.6;
      const zoomed = (tr, way) => ({ ...tr, zoom: way * (1 - spread * tr.av) });
      tracks = [
        ...a.cells.map((c) => zoomed(track("out", c, c), into ? near : far)),
        ...b.cells.map((c) => zoomed(track("in", c, c), into ? far : near)),
      ];
    } else {
      const m = match(a.cells, b.cells, rand);
      tracks = [
        ...m.moves.map(([f, t]) => track("move", f, t)),
        ...m.appear.map((t) => track("in", t, t)),
        ...m.vanish.map((f) => track("out", f, f)),
      ];
    }
    return { W: a.w, H: a.h, from: a.name, to: b.name, tracks, opts: o };
  }

  // ---------------------------------------------------------------- sampling
  const clamp01 = (v) => (v < 0 ? 0 : v > 1 ? 1 : v);

  // How visible a cell is that appears (p: how far it is) or vanishes (p: how far it still has
  // to go): always nothing at the one end and all at the other. It used to keep 1 - appearFade
  // where nothing belongs, so what had gone stood on through the rest and jumped away with the
  // next picture (user 2026-12-23: the loop hitches).
  const fadeAt = (p, fade) => (p <= 0 ? 0 : p >= fade ? 1 : p / fade);

  // One rectangle of one track at plan time t (0..1). Cell units, projected.
  function sampleTrack(tr, t, o, W, H) {
    if (tr.next) return sampleNext(tr, t, o, W, H);
    const travel = 1 - o.stagger;
    const raw = clamp01((t - tr.d * o.stagger) / travel);
    const p = tr.kind === "move" ? raw : EASE[o.ease](raw);
    const arc = Math.sin(Math.PI * raw);
    let cx, cy, z, alpha;
    if (tr.kind === "move") {
      // legs along one axis each; a leg's share of the time is its length
      const dx = tr.x1 - tr.x0, dy = tr.y1 - tr.y0;
      const lift = tr.lift && (dx || dy) ? o.zDepth * tr.zk * tr.zs : 0; // a pixel that stays, stays
      const legs = [];
      if (lift) legs.push(["z", 0, lift]);
      const runs = tr.xy ? [["x", 0, dx], ["y", 0, dy]] : [["y", 0, dy], ["x", 0, dx]];
      for (const r of runs) if (r[2]) legs.push(r);
      if (lift) legs.push(["z", lift, 0]);
      const weight = (l) => Math.abs(l[2] - l[1]);
      const total = legs.reduce((sum, l) => sum + weight(l), 0) || 1;
      let x = 0, y = 0, zz = 0, acc = 0;
      for (const leg of legs) {
        const [axis, from, to] = leg;
        if (p < acc) break; // this leg has not started: keep the state the last one left
        const share = weight(leg) / total;
        let q = share ? clamp01((p - acc) / share) : 1;
        q = EASE[o.ease](q);
        let v = from + (to - from) * q;
        if (o.snap && (axis === "x" || axis === "y")) v = Math.round(v);
        if (axis === "x") x = v; else if (axis === "y") y = v; else zz = v;
        acc += share;
      }
      cx = tr.x0 + x + 0.5; cy = tr.y0 + y + 0.5; z = zz;
      alpha = 1 - o.alphaVar * tr.av * arc;
    } else if (tr.kind === "in") {
      cx = tr.x0 + (tr.x1 - tr.x0) * p + 0.5; cy = tr.y0 + (tr.y1 - tr.y0) * p + 0.5;   // most appear where they belong, some drift there
      z = o.zDepth * tr.zk * tr.zs * (1 - p) * 2;
      alpha = fadeAt(p, tr.fade || o.appearFade);
    } else {
      cx = tr.x0 + (tr.x1 - tr.x0) * p + 0.5; cy = tr.y0 + (tr.y1 - tr.y0) * p + 0.5;
      z = o.zDepth * tr.zk * tr.zs * p * 2;
      alpha = fadeAt(1 - p, tr.fade || o.appearFade);
    }
    // the turn takes the whole way; a square looks the same at both ends, so it may start from 0 again
    const still = tr.kind === "move" && tr.x0 === tr.x1 && tr.y0 === tr.y1;
    const rot = still || !tr.turn || p >= 1 ? 0 : tr.turn * (tr.kind === "move" ? EASE[o.ease](p) : p);
    // depth fade: the further away, the fainter (never for cells coming closer)
    if (z > 0 && o.depthFade) alpha *= 1 - o.depthFade * Math.min(1, z / (o.zDepth || 1));
    // perspective: a cell further away (z > 0) shrinks and drifts to the centre
    let s = o.focal / (o.focal + z);
    if (tr.zoom) {   // its size is its way, depth has no say; it always fades, or it would pop at the outer end
      const q = tr.kind === "in" ? p : 1 - p;
      s = Math.exp(tr.zoom * (1 - q)); alpha = fadeAt(q, Math.max(0.5, o.appearFade));
    }
    const px = W / 2 + (cx - W / 2) * s, py = H / 2 + (cy - H / 2) * s;
    const moving = p > 0 && p < 1;
    return { x: px - s / 2, y: py - s / 2, s, a: clamp01(alpha), r: rot, color: moving && tr.col ? tr.col : null, c: p < 0.5 ? tr.c0 : tr.c1, c0: tr.c0, c1: tr.c1, p };
  }

  // ---------------------------------------------------------------- the new movements
  // Three questions, answered apart: how a pixel gets there (move), where to (dir), who starts
  // first (order). The rule of the look holds: one axis at a time, so a circle is the order in
  // which pixels start and a vortex is a square spiral. A pixel turns where its way turns,
  // a quarter, in the sense of the bend; on a straight way it does not turn.
  const SIDES = ["left", "right", "up", "down"];
  const MOVES = {   // the directions each one knows, the first is what it takes without a word
    morph: ["", ...SIDES, "in", "out", "random"],
    slide: [...SIDES, "in", "out", "random", "each"],
    zoom: ["in", "out", "random", "each"],
    vortex: ["in", "out", "random", "each"],
    scatter: [""],
    shuffle: [""],
    rain: ["down", "up", "left", "right", "random"],
    random: [""],
  };
  const ORDERS = ["random", "line", "circle", "diamond", "square", "spiral", "diagonal", "checker"];
  const VEC = { left: [-1, 0], right: [1, 0], up: [0, -1], down: [0, 1] };

  // Every pixel of B takes the nearest one that can reach it going inwards (or outwards).
  function matchRadial(aCells, bCells, W, H, into) {
    const cx = (W - 1) / 2, cy = (H - 1) / 2, rad = (c) => Math.max(Math.abs(c.x - cx), Math.abs(c.y - cy));
    const used = new Uint8Array(aCells.length), moves = [], appear = [];
    for (const t of bCells.slice().sort((p, q) => (into ? rad(q) - rad(p) : rad(p) - rad(q)))) {
      let best = -1, bd = Infinity;
      aCells.forEach((f, i) => {
        if (used[i] || (into ? rad(f) < rad(t) : rad(f) > rad(t))) return;
        const d = (f.x - t.x) ** 2 + (f.y - t.y) ** 2;
        if (d < bd) { bd = d; best = i; }
      });
      if (best < 0) appear.push(t); else { used[best] = 1; moves.push([aCells[best], t]); }
    }
    return { moves, appear, vanish: aCells.filter((_, i) => !used[i]) };
  }

  // A way as a list of corners [x, y], from the first to the last, one axis between any two.
  // `corners` changes of direction where there is room for them: the length of each axis is cut
  // into as many pieces, and `detour` lets a piece run too far and the next one make up for it.
  function wayOf(x0, y0, x1, y1, corners, detour, xFirst, rand, W, H) {
    const legs = Math.max(x0 !== x1 && y0 !== y1 ? 2 : 1, corners + 1);
    const cut = (from, to, m, lo, hi) => {   // the m places at which the legs of one axis end
      const out = [];
      for (let i = 1; i < m; i++) {
        const off = Math.round((rand() * 2 - 1) * detour) || (from === to && detour ? rand.sign() : 0);
        out.push(Math.min(Math.max(hi, from, to), Math.max(Math.min(lo, from, to), Math.round(from + ((to - from) * i) / m) + off)));
      }
      return out.concat(m ? to : []);
    };
    const first = Math.ceil(legs / 2), second = legs - first;
    let xs = cut(x0, x1, xFirst ? first : second, 0, W - 1), ys = cut(y0, y1, xFirst ? second : first, 0, H - 1);
    const pts = [[x0, y0]]; let x = x0, y = y0;
    for (let i = 0; i < legs; i++) {
      if ((i % 2 === 0) === xFirst) x = xs.shift(); else y = ys.shift();
      pts.push([x, y]);
    }
    if (x !== x1) pts.push([x1, y]);   // an axis that got no leg of its own
    if (y !== y1) pts.push([x1, y1]);
    return tidy(pts);
  }
  // no leg of no length, and two in the same direction are one
  function tidy(pts) {
    const out = [pts[0]];
    for (const p of pts.slice(1)) {
      const l = out[out.length - 1], k = out[out.length - 2];
      if (p[0] === l[0] && p[1] === l[1]) continue;
      if (k && ((k[0] === l[0] && l[0] === p[0] && (l[1] - k[1]) * (p[1] - l[1]) > 0) || (k[1] === l[1] && l[1] === p[1] && (l[0] - k[0]) * (p[0] - l[0]) > 0))) out.pop();
      out.push(p);
    }
    return out;
  }

  // A square spiral from a cell to the middle, or out over the edge.
  function spiral(c, W, H, corners, into, clockwise) {
    const cx = (W - 1) / 2, cy = (H - 1) / 2, s = clockwise ? 1 : -1;
    let dx = (c.x - cx) * s, dy = c.y - cy;   // the other sense is the mirror picture
    const r0 = Math.max(Math.abs(dx), Math.abs(dy)), far = Math.max(W, H) / 2 + 1;
    let side = Math.abs(dy) >= Math.abs(dx) ? (dy <= 0 ? 0 : 2) : dx > 0 ? 1 : 3;   // top, right, bottom, left
    const pts = [[c.x, c.y]], n = corners + 1;
    for (let i = 1; i <= n; i++, side = (side + 1) % 4) {
      const r = into ? r0 * (1 - i / n) : r0 + (Math.max(far, r0) - r0) * (i / n);
      if (side === 0) dx = r; else if (side === 1) dy = r; else if (side === 2) dx = -r; else dy = -r;
      pts.push([Math.round(cx + dx * s), Math.round(cy + dy)]);
    }
    return tidy(pts);
  }

  function planNext(a, b, o) {
    const seed = seedOf(o.seed), dice = rng(seed), W = a.w, H = a.h;
    let move = MOVES[o.move] ? o.move : "morph";
    if (move === "random") move = dice.pick(Object.keys(MOVES).filter((m) => m !== "random"));
    const knows = MOVES[move];
    let dir = knows.includes(o.dir) ? o.dir : knows[0];
    if (o.move === "random" || dir === "random") dir = dice.pick(knows.filter((d) => d && d !== "random" && d !== "each").concat(knows.includes("") ? [""] : []));
    const sorted = (cells) => cells.slice().sort((p, q) => p.y - q.y || p.x - q.x);
    const make = (aCells, bCells) => tracksOf(sorted(aCells), sorted(bCells), W, H, move, dir, rng(seed ^ 0x5bd1e995), o);
    let tracks;
    if (o.mirror) {   // each half for itself with the same chances, the right one seen in the mirror; a column in the middle goes its own way
      const turn = (c) => ({ ...c, x: W - 1 - c.x }), left = (c) => c.x < (W - 1) / 2, right = (c) => c.x > (W - 1) / 2, mid = (c) => c.x === (W - 1) / 2;
      const other = make(a.cells.filter(right).map(turn), b.cells.filter(right).map(turn));
      tracks = make(a.cells.filter(left), b.cells.filter(left)).concat(make(a.cells.filter(mid), b.cells.filter(mid)), other.map((tr) => ({ ...tr,
        x0: W - 1 - tr.x0, x1: W - 1 - tr.x1, pts: tr.pts.map(([x, y]) => [W - 1 - x, y]), bends: tr.bends.map((q) => ({ ...q, by: -q.by })) })));
    } else tracks = make(a.cells, b.cells);
    return { W, H, from: a.name, to: b.name, tracks, opts: o, move, dir };
  }

  function tracksOf(aCells, bCells, W, H, move, dir, rand, o) {
    const cx = (W - 1) / 2, cy = (H - 1) / 2, corners = Math.max(0, o.turns | 0);
    const [vx, vy] = VEC[dir] || [0, 0];
    // who starts when, 0..1: by the place a pixel has in the picture
    const place = (c) => {
      const dx = c.x - cx, dy = c.y - cy, ax = Math.abs(dx), ay = Math.abs(dy), rx = Math.max(0.5, cx), ry = Math.max(0.5, cy), ring = Math.max(ax, ay);
      switch (o.order) {
        case "line": return vx || !vy ? (vx < 0 ? 1 - c.x / (2 * rx) : c.x / (2 * rx)) : vy < 0 ? 1 - c.y / (2 * ry) : c.y / (2 * ry);
        case "circle": return Math.hypot(dx, dy) / Math.hypot(rx, ry);
        case "diamond": return (ax + ay) / (rx + ry);
        case "square": return ring / Math.max(rx, ry);
        case "spiral": return (Math.floor(ring) + (Math.atan2(dy, dx) + Math.PI) / (2 * Math.PI)) / (Math.max(rx, ry) + 1);
        case "diagonal": return (c.x + c.y) / (2 * (rx + ry));
        case "checker": return (c.x + c.y) % 2;
        default: return rand();
      }
    };
    // a pixel in front makes room first, whatever moves inwards starts outside
    const fromFar = (o.order === "line" ? !!(vx || vy) : dir === "in" && ["circle", "diamond", "square", "spiral"].includes(o.order)) !== !!o.flip;
    const track = (kind, c, x0, y0, x1, y1, pts, more) => {
      let q = clamp01(place(c)); if (fromFar) q = 1 - q;
      const lift = (x0 !== x1 || y0 !== y1) && rand() < 0.75 ? 1 : 0;
      const tr = { next: true, kind, x0, y0, x1, y1, c0: c.c || 0, c1: c.c || 0, pts: pts || [[x0, y0], [x1, y1]],
        d: o.order === "random" ? q : q * 0.88 + rand() * 0.12, pace: 1 - 0.8 * o.speedVar * rand(),
        zs: rand.sign(), zk: rand.range(0.4, 1), lift, av: rand(),
        col: rand() < o.colorVar && o.palette.length ? rand.pick(o.palette) : null, ...more };
      const turns = rand() < o.turn;
      tr.bends = [];
      const dirs = tr.pts.slice(1).map((p, i) => [Math.sign(p[0] - tr.pts[i][0]), Math.sign(p[1] - tr.pts[i][1])]);
      for (let i = 1; i < dirs.length; i++) {
        const len = o.turnLen * (1 - o.turnVar * rand()), cross = dirs[i - 1][0] * dirs[i][1] - dirs[i - 1][1] * dirs[i][0];
        if (turns && cross) tr.bends.push({ at: i, by: 90 * cross, len });   // y runs down: a positive cross is clockwise, as SVG turns
      }
      return tr;
    };
    const way = (x0, y0, x1, y1, xFirst) => wayOf(x0, y0, x1, y1, corners, o.detour, xFirst === undefined ? rand() < 0.5 : xFirst, rand, W, H);
    const go = (kind, f, t, c, more) => track(kind, c, f.x, f.y, t.x, t.y, way(f.x, f.y, t.x, t.y, vx ? true : vy ? false : undefined), more);
    const pair = (f, t) => ({ ...go("move", f, t, f), c1: t.c || 0 });
    const stay = (kind) => (c) => track(kind, c, c.x, c.y, c.x, c.y, [[c.x, c.y]]);
    const all = (m, gone, come) => [...m.moves.map(([f, t]) => pair(f, t)), ...m.appear.map(come || stay("in")), ...m.vanish.map(gone || stay("out"))];
    const inside = (c, x, y) => ({ x: Math.min(W - 1, Math.max(0, x)), y: Math.min(H - 1, Math.max(0, y)), c: c.c });

    if (move === "slide" || move === "rain") {
      const over = (c, d, s) => {   // the place outside the picture it goes to (s 1) or comes from (s -1)
        const [x, y] = VEC[d], [ux, uy] = [x * s, y * s];
        const span = move === "slide" && dir !== "each" && VEC[dir] ? (x ? W : H) + 1 : ux ? (ux > 0 ? W - c.x : c.x + 1) : uy > 0 ? H - c.y : c.y + 1;
        return { x: c.x + ux * span, y: c.y + uy * span };
      };
      const own = (c) => {   // the way this one takes: the picture's, any, or from the middle to the nearest edge
        if (dir === "each") return rand.pick(SIDES);
        if (VEC[dir]) return dir;
        const dx = (c.x - cx) / W, dy = (c.y - cy) / H, out = Math.abs(dx) > Math.abs(dy) ? (dx < 0 ? "left" : "right") : dy < 0 ? "up" : "down";
        return dir === "out" ? out : { left: "right", right: "left", up: "down", down: "up" }[out];
      };
      const mid = (c, d) => (VEC[d][0] ? { x: Math.round(cx), y: c.y } : { x: c.x, y: Math.round(cy) });
      const run = (kind, f, t, c, d, more) => track(kind, c, f.x, f.y, t.x, t.y, way(f.x, f.y, t.x, t.y, !!VEC[d][0]), more);
      const fall = move === "rain" ? () => ({ d: rand(), falls: true }) : () => ({});
      return [
        ...aCells.map((c) => { const d = own(c); return dir === "in" ? run("out", c, mid(c, d), c, d) : run("move", c, over(c, d, 1), c, d, fall()); }),
        ...bCells.map((c) => { const d = own(c); return dir === "out" ? run("in", mid(c, d), c, c, d) : run("move", over(c, d, -1), c, c, d, fall()); }),
      ].map((tr) => (tr.falls && o.order !== "random" ? { ...tr, d: clamp01(place({ x: tr.x1, y: tr.y1 })) } : tr));
    }
    if (move === "vortex") {
      const n = Math.max(2, corners), sense = rand() < 0.5;
      const one = (c, old) => {
        const into = dir === "each" ? rand() < 0.5 : dir === "in", pts = spiral(c, W, H, n, old === into, old ? sense : !sense);
        if (!old) pts.reverse();
        const [f, t] = [pts[0], pts[pts.length - 1]];
        return track(old ? "out" : "in", c, f[0], f[1], t[0], t[1], pts);
      };
      return [...aCells.map((c) => one(c, true)), ...bCells.map((c) => one(c, false))];
    }
    if (move === "zoom") {
      const near = Math.log(2.5), far = Math.log(0.05), spread = Math.min(1, Math.max(0, o.zDepth) / 12) * 0.6;
      const into = () => (dir === "each" ? rand() < 0.5 : dir === "in");
      const zoom = (kind, c) => { const tr = stay(kind)(c); return { ...tr, zoom: ((kind === "out") === into() ? near : far) * (1 - spread * tr.av) }; };
      return [...aCells.map((c) => zoom("out", c)), ...bCells.map((c) => zoom("in", c))];
    }
    if (move === "scatter") {   // out to any place first, and from there home
      const any = (c) => { const r = Math.max(W, H) / 3; return inside(c, Math.round(c.x + (rand() * 2 - 1) * r), Math.round(c.y + (rand() * 2 - 1) * r)); };
      const via = (f, t) => { const m = any(f), xFirst = rand() < 0.5; return tidy([...way(f.x, f.y, m.x, m.y, xFirst), ...way(m.x, m.y, t.x, t.y, !xFirst).slice(1)]); };
      const m = match(aCells, bCells, rand);
      return [
        ...m.moves.map(([f, t]) => ({ ...track("move", f, f.x, f.y, t.x, t.y, via(f, t)), c1: t.c || 0 })),
        ...m.appear.map((c) => { const f = any(c); return go("in", f, c, c); }), ...m.vanish.map((c) => go("out", c, any(c), c)),
      ];
    }
    if (move === "shuffle") {
      const f = rand.shuffle(aCells), t = rand.shuffle(bCells), n = Math.min(f.length, t.length);
      return all({ moves: f.slice(0, n).map((c, i) => [c, t[i]]), appear: t.slice(n), vanish: f.slice(n) });
    }
    if (dir === "in" || dir === "out") {
      const s = dir === "in" ? -1 : 1, k = Math.ceil(Math.max(W, H) / 4);
      const drift = (c, q) => { const dx = c.x - cx, dy = c.y - cy; return Math.abs(dx) > Math.abs(dy) ? inside(c, Math.round(c.x + Math.sign(dx) * q * k), c.y) : inside(c, c.x, Math.round(c.y + Math.sign(dy) * q * k)); };
      return all(matchRadial(aCells, bCells, W, H, dir === "in"), (c) => go("out", c, drift(c, s), c), (c) => go("in", drift(c, -s), c, c));
    }
    if (vx || vy) {
      const k = Math.ceil((vx ? W : H) / 4), drift = (c, q) => inside(c, c.x + vx * q * k, c.y + vy * q * k);
      return all(matchAlong(aCells, bCells, vx, vy), (c) => go("out", c, drift(c, 1), c), (c) => go("in", drift(c, -1), c, c));
    }
    return all(match(aCells, bCells, rand));
  }

  // The same way, played backwards.
  function planBack(pl, from, to) {
    const other = { move: "move", in: "out", out: "in" };
    return { ...pl, from, to, tracks: pl.tracks.filter(Boolean).map((tr) => ({ next: true, kind: other[tr.kind], x0: tr.x1, y0: tr.y1, x1: tr.x0, y1: tr.y0, src: tr })) };
  }

  function sampleNext(tr, t, o, W, H) {
    if (tr.src) {
      const r = sampleNext(tr.src, 1 - t, o, W, H);
      return { ...r, p: 1 - r.p, c0: r.c1, c1: r.c0 };
    }
    const raw = clamp01((t - tr.d * o.stagger) / ((1 - o.stagger) * tr.pace) + 1e-9), ease = EASE[o.ease];
    let x = tr.x0, y = tr.y0, z = 0, r = 0, p = raw;
    if (tr.pts.length < 2) p = ease(raw);
    else {
      // legs along one axis each, up and down in depth among them; a leg's share of the time is its length
      const up = tr.lift && tr.kind === "move" ? Math.abs(o.zDepth * tr.zk) : 0, run = tr.pts.slice(1).map((q, i) => Math.abs(q[0] - tr.pts[i][0]) + Math.abs(q[1] - tr.pts[i][1]));
      const total = run.reduce((s, l) => s + l, 0) + 2 * up || 1, ends = [];
      let now = up / total;
      if (up) z = up * tr.zs * (raw < now ? ease(raw / now) : raw > 1 - now ? ease((1 - raw) / now) : 1);
      const pace = tr.falls ? (q) => q * q : ease;   // what falls gets faster
      run.forEach((l, i) => {
        const len = l / total, q = clamp01((raw - now) / len), f = tr.pts[i], g = tr.pts[i + 1];
        if (raw >= now) { x = f[0] + (g[0] - f[0]) * pace(q); y = f[1] + (g[1] - f[1]) * pace(q); if (o.snap) { x = Math.round(x); y = Math.round(y); } }
        ends.push([now, now += len]);
      });
      for (const b of tr.bends) {   // around the corner, half of it before and half after; never so short that no picture shows it
        const [s, e] = [ends[b.at - 1], ends[b.at]], at = s[1], before = Math.max(0.02, ((s[1] - s[0]) / 2) * b.len), after = Math.max(0.02, ((e[1] - e[0]) / 2) * b.len);
        const start = Math.max(0, at - before), end = Math.min(1, at + after);   // a corner right before the goal: done when it is there
        r += b.by * EASE.inout(clamp01((raw - start) / (end - start)));
      }
    }
    const arc = Math.sin(Math.PI * raw);
    let alpha = 1 - o.alphaVar * tr.av * arc;
    if (tr.kind !== "move") {
      const q = tr.kind === "in" ? p : 1 - p;
      z = o.zDepth * tr.zk * tr.zs * (1 - q) * 2; alpha *= fadeAt(q, tr.pts.length > 1 ? Math.max(0.3, o.appearFade) : o.appearFade);
    }
    alpha *= clamp01(1 - Math.max(-x, x - W + 1, -y, y - H + 1, 0));   // a cell past the edge it is gone
    if (z > 0 && o.depthFade) alpha *= 1 - o.depthFade * Math.min(1, z / (o.zDepth || 1));
    let s = o.focal / (o.focal + z);
    if (tr.zoom) { const q = tr.kind === "in" ? p : 1 - p; s = Math.exp(tr.zoom * (1 - q)); alpha = fadeAt(q, Math.max(0.5, o.appearFade)); }
    const px = W / 2 + (x + 0.5 - W / 2) * s, py = H / 2 + (y + 0.5 - H / 2) * s, moving = raw > 0 && raw < 1;
    // `r` ends on whole quarters and stays there: a square looks the same, and an export need not guess
    return { x: px - s / 2, y: py - s / 2, s, a: clamp01(alpha), r, whole: true, color: moving && tr.col ? tr.col : null, c: raw < 0.5 ? tr.c0 : tr.c1, c0: tr.c0, c1: tr.c1, p: raw };
  }

  // The whole plan at time t: main rects plus `blur` ghost layers behind them.
  function frame(pl, t) {
    const o = pl.opts;
    const rects = pl.tracks.map((tr) => sampleTrack(tr, t, o, pl.W, pl.H));
    const ghosts = [];
    for (let k = 1; k <= (o.blur | 0); k++) {
      const fade = (1 - k / (o.blur + 1)) * 0.5;
      ghosts.push(pl.tracks.map((tr, i) => {
        const g = sampleTrack(tr, t - k * o.ghostGap, o, pl.W, pl.H);
        // a ghost only shows while its cell is on the move
        g.a = rects[i].p > 0 && rects[i].p < 1 ? g.a * fade : 0;
        return g;
      }));
    }
    return { W: pl.W, H: pl.H, rects, ghosts };
  }

  // ---------------------------------------------------------------- sequences
  // Plans from sheet to sheet; with loop the last one returns to the first.
  // Track order is carried over so rect i of plan k+1 starts where rect i of
  // plan k ended: an exported rectangle pool never jumps.
  // opts.times, one entry a sheet: { duration, hold, ease, style, glow, glowSize }, the way to that sheet, how long it
  // stands, how the way starts and stops and how the pixels travel; what an entry leaves out is the motion's. Only these may differ from picture
  // to picture, the rest of the motion is one for the whole film. A film that does not loop
  // starts on its first sheet, so that one's own hold comes before everything.
  // The glow belongs to the picture itself, also to the one a film starts on; on the way it blends.
  const own = (value, least, other) => (Number.isFinite(value) && value >= least ? value : other);
  // how a picture glows: [strength, size], its own or the motion's
  function glowOf(entry, motion) {
    const pick = (k, other) => own((entry || {})[k], 0, own(Number((motion || {})[k] ?? NaN), 0, other));
    return [pick("glow", 0), pick("glowSize", 0.5)];
  }
  // between two pictures: a halo that comes or goes keeps its size, only its light changes
  function glowMix([g0, s0], [g1, s1], p) {
    if (!g0) s0 = s1;
    if (!g1) s1 = s0;
    return [g0 + (g1 - g0) * p, s0 + (s1 - s0) * p];
  }
  function sequence(sheets, opts = {}, loop = true) {
    const o = { ...DEFAULTS, ...opts };
    const base = seedOf(o.seed);
    let minW = o.gridW, minH = o.gridH;
    if (o.aspect) {
      // the ratio reduced (16:9 stays, 1920:1080 becomes 16:9), then the smallest multiple that holds the pictures
      let [a, b] = String(o.aspect).split(/[:x\/]/).map(Number);
      const gcd = (p, q) => (q ? gcd(q, p % q) : p);
      const g = gcd(a, b) || 1; a /= g; b /= g;
      const needW = Math.max(1, ...sheets.map((s) => s.w)), needH = Math.max(1, ...sheets.map((s) => s.h));
      const k = Math.max(1, Math.ceil(needW / a), Math.ceil(needH / b));
      minW = a * k; minH = b * k;
    }
    const sh = normalize(sheets, minW, minH);
    const plans = [];
    const n = loop ? sh.length : sh.length - 1;
    const add = (pl, from, to) => {
      pl.glow = [glowOf((o.times || [])[from], o), glowOf((o.times || [])[to], o)];
      if (plans.length) carryOver(plans[plans.length - 1], pl);
      plans.push(pl);
    };
    if (o.move) {
      const home = loop && o.back, ways = home ? sh.length - 1 : n;
      for (let round = 0; round < (loop ? Math.max(1, o.rounds | 0) : 1); round++) {
        const made = [];
        for (let i = 0; i < ways; i++) {
          const to = (i + 1) % sh.length, t = (o.times || [])[to] || {};
          const pl = plan(sh[i], sh[to], { ...o, duration: own(t.duration, 1, o.duration), hold: own(t.hold, 0, o.hold), ease: EASE[t.ease] ? t.ease : o.ease, seed: (base + (round * 101 + i) * 7919) >>> 0 });
          made.push({ ...pl, tracks: pl.tracks.slice() }); add(pl, i, to);
        }
        for (let i = ways - 1; home && i >= 0; i--) {
          const pl = planBack(made[i], sh[i + 1].name, sh[i].name);
          pl.opts = { ...pl.opts, hold: own(((o.times || [])[i] || {}).hold, 0, o.hold) }; add(pl, i + 1, i);
        }
      }
    }
    for (let i = 0; i < n && !o.move; i++) {
      const t = (o.times || [])[(i + 1) % sh.length] || {};
      const pl = plan(sh[i], sh[(i + 1) % sh.length], { ...o, duration: own(t.duration, 1, o.duration), hold: own(t.hold, 0, o.hold), ease: EASE[t.ease] ? t.ease : o.ease, style: STYLES.includes(t.style) ? t.style : o.style, seed: (base + i * 7919) >>> 0 });
      pl.glow = [glowOf((o.times || [])[i], o), glowOf(t, o)];
      if (plans.length) carryOver(plans[plans.length - 1], pl);
      plans.push(pl);
    }
    const size = Math.max(...plans.map((p) => p.tracks.length));
    plans.forEach((p) => { p.pool = size; });
    const lead = loop ? 0 : own(((o.times || [])[0] || {}).hold, 0, 0);
    return { plans, loop, lead, W: sh[0].w, H: sh[0].h, opts: o, total: plans.reduce((s, p) => s + p.opts.duration + p.opts.hold, lead) };
  }

  // The states an icon can have, the quietest first. A frame of such a name may carry a
  // `duration` of its own: the time of the way into that state and of the way back out.
  // Between two states the later one in this list says it (a click on an expander takes the
  // time of `open`, also when it closes and the mouse still rests on it); without a time of
  // its own the motion's holds. The lab and the page both ask here.
  // `matching`, `not-matching` and `joined` are a port's: one that fits is near, one that
  // does not, the two are connected; `not-joined` lies in the chain without a connection to
  // its neighbour, `fan` is connected to steps further away, whose list hangs on it. No
  // control tells them, the page does (pixelPlayer.go).
  const STATES = ["rest", "hover", "active", "open", "matching", "not-matching", "joined", "not-joined", "fan"];
  // A port's states follow no such order, they replace one another: there it is always the one
  // it goes to, so what is set at a frame is what is seen on the way to it.
  function whoSays(from, to) {
    if (STATES.indexOf(to.name) >= STATES.indexOf("matching")) return to;
    const rank = (f) => (f.name === "rest" ? -1 : STATES.indexOf(f.name));   // rest has no time: the way there is the other's way back
    return to.name === "rest" || rank(from) > rank(to) ? from : to;
  }
  function travelMs(from, to, ms) {
    const says = whoSays(from, to);
    return Number(says.duration) > 0 ? Number(says.duration) : ms;
  }
  function travelEase(from, to, ease) { return whoSays(from, to).ease || ease; }
  function travelStyle(from, to, style) { return whoSays(from, to).style || style; }

  function carryOver(prev, next) {
    const slot = new Map();
    prev.tracks.forEach((tr, i) => { if (tr && tr.kind !== "out") slot.set(tr.x1 + "," + tr.y1, i); });
    const placed = new Array(Math.max(prev.tracks.length, next.tracks.length)).fill(null);
    const rest = [];
    for (const tr of next.tracks) {
      const i = tr.kind !== "in" ? slot.get(tr.x0 + "," + tr.y0) : undefined;
      if (i !== undefined && !placed[i]) placed[i] = tr; else rest.push(tr);
    }
    for (let i = 0; i < placed.length && rest.length; i++) if (!placed[i]) placed[i] = rest.shift();
    next.tracks = placed.concat(rest).map((tr) => tr || null);
  }

  // Frame of a sequence at wall time ms (wraps when looping). Null tracks (free
  // pool slots) come back as invisible rects so indices stay stable.
  function at(seq, ms) {
    let t = seq.loop ? ((ms % seq.total) + seq.total) % seq.total : Math.min(ms, seq.total - 1);
    t = Math.max(0, t - (seq.lead || 0));
    for (const pl of seq.plans) {
      const len = pl.opts.duration + pl.opts.hold;
      if (t < len || pl === seq.plans[seq.plans.length - 1]) {
        const local = clamp01(t / pl.opts.duration);
        const f = padFrame(frameSparse(pl, local), pl.pool);
        f.glow = glowMix(pl.glow[0], pl.glow[1], (EASE[pl.opts.ease] || EASE.inout)(local));
        return f;
      }
      t -= len;
    }
  }

  function frameSparse(pl, t) {
    const live = { ...pl, tracks: pl.tracks.filter(Boolean) };
    const f = frame(live, t);
    // put rects back onto the pool index of their track
    const place = (arr) => { const out = []; let j = 0; pl.tracks.forEach((tr, i) => { out[i] = tr ? arr[j++] : null; }); return out; };
    return { W: f.W, H: f.H, rects: place(f.rects), ghosts: f.ghosts.map(place) };
  }

  function padFrame(f, pool) {
    const hidden = { x: 0, y: 0, s: 0, a: 0, r: 0, color: null, c: 0, p: 1 };
    const pad = (arr) => { const out = arr.slice(); for (let i = 0; i < pool; i++) if (!out[i]) out[i] = hidden; return out; };
    return { W: f.W, H: f.H, rects: pad(f.rects), ghosts: f.ghosts.map(pad) };
  }

  // A loop made of random picks from a repertoire of sheets: the live loader.
  // Every call with the same seed gives the same film.
  function randomLoop(sheets, opts = {}, count = 4) {
    const o = { ...DEFAULTS, ...opts };
    const rand = rng(seedOf(o.seed));
    const order = [], times = [];
    let last = -1;
    // two pictures can only take turns: an odd number of steps has no order that closes the loop
    if (sheets.length === 2 && count % 2) count++;
    for (let i = 0; i < count; i++) {
      let k;
      do { k = Math.floor(rand() * sheets.length); }
      while (sheets.length > 1 && (k === last || (i === count - 1 && sheets[k] === order[0])));
      order.push(sheets[k]); times.push((o.times || [])[k]); last = k;
    }
    // vary the feel a little from loop to loop, within the given ranges
    const vary = { zDepth: o.zDepth * rand.range(0.5, 1.5), stagger: clamp01(o.stagger * rand.range(0.7, 1.2)) };
    return sequence(order, { ...o, ...vary, times, seed: seedOf(o.seed) }, true);
  }

  // ---------------------------------------------------------------- SVG output
  const fmt = (v) => (Math.round(v * 100) / 100).toString();

  // How big to draw: either `cell` px per cell, or a `width`×`height` frame in px
  // into which the grid fits with whole-pixel cells, centred, never stretched.
  function fit(W, H, opts) {
    if (opts.width || opts.height) {
      const w = opts.width || Infinity, h = opts.height || Infinity;
      const cell = Math.max(1, Math.floor(Math.min(w / W, h / H)));
      const width = isFinite(w) ? w : W * cell, height = isFinite(h) ? h : H * cell;
      return { cell, width, height, gw: W * cell, gh: H * cell, ox: Math.floor((width - W * cell) / 2), oy: Math.floor((height - H * cell) / 2) };
    }
    const cell = opts.cell || 4, pad = (opts.pad || 0) * cell;   // pad: free cells around the grid, room for a halo
    return { cell, width: W * cell + 2 * pad, height: H * cell + 2 * pad, gw: W * cell, gh: H * cell, ox: pad, oy: pad };
  }
  // A glow filter: the pixels blurred in their own colour, laid under themselves.
  // `glow` 0..1 is the strength (how bright the halo), `size` 0..1 its reach in
  // cells (1 = about one and a half cells). 0 strength = no filter.
  // `grid` [W, H] in cells: the room the halo may fill is the grid plus its reach on every
  // side. Without it the room is three times the pixels' own box, and a flat picture (a
  // dash, one cell high) has its halo cut off above and below.
  // `color`: the halo in one colour of its own; without it every pixel glows in its own.
  // `film`: a list of [strength, size] and the function that writes an <animate> for the
  // three numbers, where the glow changes; glow and size are then the largest of them.
  const glowNumbers = (cell, glow, size) => ({ grow: fmt(size * cell * 0.08), radius: fmt(Math.max(0.1, size * cell * 1.2)),
    gain: fmt(glow) });   // gain, the halo's alpha: the blurred copy at this share of its own alpha
  // How many cells beyond the grid depth carries a pixel, for the filter's room: what lies outside it
  // is not drawn at all, so pixels that flew out were cut in mid air (user 2026-12-29). One that comes
  // close grows and runs from the centre; past the camera there is no end to it, one and a half pictures
  // to each side are enough for the eye and still a room a browser blurs in time.
  function flight(grid, motion) {
    const o = { ...DEFAULTS, ...motion }, side = Math.max(grid[0], grid[1]);
    if (o.clip || !(o.zDepth > 0)) return 0;
    const s = o.focal > 2 * o.zDepth ? o.focal / (o.focal - 2 * o.zDepth) : Infinity;   // 2: one that comes or goes has twice the depth
    return Math.ceil(Math.min(1.5 * side, (side / 2) * (s - 1) + s));
  }
  function glowFilter(id, cell, glow, size = 0.5, grid = null, color = "", film = null, out = 0) {
    if (!glow) return "";
    const { grow, radius, gain } = glowNumbers(cell, glow, size);
    const end = (tag, name, key) => (film ? `>${film.anim(name, film.list.map((g) => glowNumbers(cell, g[0], g[1])[key]))}</${tag}>` : "/>");
    const reach = (Math.ceil(size * 4 + 2) + out) * cell; // three deviations and the growth, and what depth adds
    const room = grid ? `filterUnits="userSpaceOnUse" x="${-reach}" y="${-reach}" width="${grid[0] * cell + 2 * reach}" height="${grid[1] * cell + 2 * reach}"`
      : 'x="-100%" y="-100%" width="300%" height="300%"';
    return `<filter id="${id}" ${room}><feMorphology in="SourceGraphic" operator="dilate" radius="${grow}" result="d"${end("feMorphology", "radius", "grow")}<feGaussianBlur in="d" stdDeviation="${radius}" result="b"${end("feGaussianBlur", "stdDeviation", "radius")}<feComponentTransfer in="b" result="h"><feFuncA type="linear" slope="${gain}"${end("feFuncA", "slope", "gain")}</feComponentTransfer>${color ? `<feFlood flood-color="${color}" result="c"/><feComposite in="c" in2="h" operator="in" result="h"/>` : ""}<feMerge><feMergeNode in="h"/><feMergeNode in="SourceGraphic"/></feMerge></filter>`;
  }
  // `clip`: a pixel is seen inside the grid only. The cut lies inside the glow, so the halo
  // is made from what is left and still reaches out over the edge.
  const wrap = (f, body, bg, glow, glowSize, glowColor, clip, glowFilm) => {
    const cut = clip && f.gw ? `<clipPath id="grid"><rect width="${f.gw}" height="${f.gh}"/></clipPath>` : "";
    if (cut) body = `<g clip-path="url(#grid)">${body}</g>`;
    const filt = glowFilter("glow", f.cell || 1, glow, glowSize, null, glowColor, glowFilm);
    return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${f.width} ${f.height}" width="${f.width}" height="${f.height}" shape-rendering="crispEdges">${filt || cut ? `<defs>${filt}${cut}</defs>` : ""}${bg ? `<rect width="100%" height="100%" fill="${bg}"/>` : ""}<g transform="translate(${f.ox},${f.oy})"${filt ? ' filter="url(#glow)"' : ""}>${body}</g></svg>`;
  };

  // the colour of a pixel: the one it borrows on its way, else its own ink (a port has two), else the picture's
  // Between two inks it blends; that needs both as #rrggbb, else it changes half way.
  const hexMix = (a, b, p) => {
    if (!/^#[0-9a-f]{6}$/i.test(a) || !/^#[0-9a-f]{6}$/i.test(b)) return null;
    const at = (h, i) => parseInt(h.slice(i, i + 2), 16);
    return "#" + [1, 3, 5].map((i) => Math.round(at(a, i) + (at(b, i) - at(a, i)) * p).toString(16).padStart(2, "0")).join("");
  };
  const inkOf = (r, opts, color) => {
    if (r.color) return r.color;
    const ink = (c) => (opts.inks && opts.inks[c]) || color;
    return (r.c0 !== r.c1 && r.p > 0 && r.p < 1 && hexMix(ink(r.c0), ink(r.c1), r.p)) || ink(r.c);
  };

  function rectSvg(r, cell, color, ghost, opts = {}) {
    if (r.a <= 0 || r.s <= 0) return "";
    const fill = inkOf(r, opts, color);
    const rot = r.r ? ` transform="rotate(${fmt(r.r)} ${fmt((r.x + r.s / 2) * cell)} ${fmt((r.y + r.s / 2) * cell)})"` : "";
    return `<rect x="${fmt(r.x * cell)}" y="${fmt(r.y * cell)}" width="${fmt(r.s * cell)}" height="${fmt(r.s * cell)}" fill="${fill}" opacity="${fmt(r.a)}"${rot}${ghost ? ' class="ghost"' : ""}/>`;
  }

  // A still: one frame as SVG.
  function toSvg(f, opts = {}) {
    const ft = fit(f.W, f.H, opts), cell = ft.cell, color = opts.color || "currentColor";
    const parts = [];
    f.ghosts.forEach((layer) => layer.forEach((r) => parts.push(rectSvg(r, cell, color, true, opts))));
    f.rects.forEach((r) => parts.push(rectSvg(r, cell, color, false, opts)));
    return wrap(ft, parts.join(""), opts.bg, opts.glow, opts.glowSize, opts.glowColor, opts.clip);
  }

  // The film: a self-contained SVG with SMIL animation, one <rect> per pool slot
  // (plus ghosts), sampled `fps` times per second. Loops when the sequence does.
  function toAnimatedSvg(seq, opts = {}) {
    const ft = fit(seq.W, seq.H, opts), cell = ft.cell, color = opts.color || "#e6e6e6", fps = opts.fps || 24;
    const steps = Math.max(2, Math.round((seq.total / 1000) * fps));
    const dur = fmt(seq.total / 1000) + "s";
    const times = [], frames = [];
    for (let i = 0; i <= steps; i++) {
      times.push(String(Math.round((i / steps) * 1e5) / 1e5));   // two decimals are too few: a film of 6 s has 144 steps, and it stuttered
      frames.push(at(seq, Math.min(seq.total - 0.001, (i / steps) * seq.total)));
    }
    const keyTimes = times.join(";");
    const repeat = seq.loop ? ' repeatCount="indefinite"' : ' fill="freeze"';
    const anim = (name, vals, discrete) =>
      `<animate attributeName="${name}" values="${vals.join(";")}" keyTimes="${keyTimes}" dur="${dur}"${repeat}${discrete ? ' calcMode="discrete"' : ""}/>`;
    const rectFor = (pick, ghost) => {
      const out = [];
      for (let i = 0; i < seq.plans[0].pool; i++) {
        const rs = frames.map((f) => pick(f)[i]);
        if (rs.every((r) => r.a <= 0)) continue;
        const x = rs.map((r) => fmt(r.x * cell)), y = rs.map((r) => fmt(r.y * cell)), s = rs.map((r) => fmt(r.s * cell));
        const a = rs.map((r) => fmt(r.a)), fills = rs.map((r) => inkOf(r, opts, color));
        const colored = fills.some((f) => f !== color);
        const turns = rs.some((r) => r.r);
        // the film blends from sample to sample: where a turn ends (90 or 180 falls to 0) it goes on by whole quarters, never back
        let quarters = 0; const deg = rs.map((r, j) => { if (j && (!r.whole || r.p < rs[j - 1].p)) quarters += Math.round((rs[j - 1].r - r.r) / 90) * 90; return r.r + quarters; });
        const rot = turns ? `<animateTransform attributeName="transform" type="rotate" values="${rs.map((r, j) => `${fmt(deg[j])} ${fmt((r.x + r.s / 2) * cell)} ${fmt((r.y + r.s / 2) * cell)}`).join(";")}" keyTimes="${keyTimes}" dur="${dur}"${repeat}/>` : "";
        out.push(`<rect fill="${color}"${ghost ? ' class="ghost"' : ""}>${anim("x", x)}${anim("y", y)}${anim("width", s)}${anim("height", s)}${anim("opacity", a)}${colored ? anim("fill", fills, true) : ""}${rot}</rect>`);
      }
      return out.join("");
    };
    let body = "";
    for (let k = 0; k < (seq.opts.blur | 0); k++) body += rectFor((f) => f.ghosts[k], true);
    body += rectFor((f) => f.rects, false);
    // every picture may glow in its own way: the filter's numbers are animated like the pixels
    const list = frames.map((f) => f.glow), changes = seq.opts.times && list.some((g) => g[0] !== list[0][0] || g[1] !== list[0][1]);
    const most = (k) => Math.max(...list.map((g) => g[k]));
    return changes ? wrap(ft, body, opts.bg, most(0), most(1), opts.glowColor, opts.clip, { list, anim })
      : wrap(ft, body, opts.bg, opts.glow, opts.glowSize, opts.glowColor, opts.clip);
  }

  // A contact sheet: n stills of the sequence side by side (for checking).
  function toStripSvg(seq, n = 6, opts = {}) {
    const ft = fit(seq.W, seq.H, opts), gap = (opts.gap ?? 2) * ft.cell;
    const parts = [];
    for (let i = 0; i < n; i++) {
      const f = at(seq, (i / (n - 1)) * (seq.total - 1));
      const inner = toSvg(f, { ...opts, bg: undefined, glow: 0 }).replace(/^<svg[^>]*>/, "").replace(/<\/svg>$/, "");
      // a nested <svg> clips: pixels that slid off one still do not leak into the next
      parts.push(`<svg x="${i * (ft.width + gap)}" y="0" width="${ft.width}" height="${ft.height}" viewBox="0 0 ${ft.width} ${ft.height}">${inner}</svg>`);
    }
    return wrap({ width: n * ft.width + (n - 1) * gap, height: ft.height, ox: 0, oy: 0, cell: ft.cell }, parts.join(""), opts.bg, opts.glow, opts.glowSize);
  }

  const api = { STATES, STYLES, MOVES, ORDERS, travelMs, travelEase, travelStyle, rng, seedOf, FONT, DEFAULTS, flight, glowFilter, glowNumbers, glowOf, sheetFromGrid, sheetFromText, sheetFromCells, sheetFromSvg, normalize, plan, frame, sequence, at, randomLoop, toSvg, toAnimatedSvg, toStripSvg };

  // ---------------------------------------------------------------- Node CLI
  // node pixel-motion.js --from MORA02 --to M2 --out film.svg [--strip 6] [--seed 7]
  //   --from / --to / --via accept text, `grid:#.#/###` or `svg:FILE[#symbol]`
  if (typeof require !== "undefined" && typeof module !== "undefined" && require.main === module) {
    const fs = require("fs");
    const args = {};
    const argv = process.argv.slice(2);
    for (let i = 0; i < argv.length; i++) {
      if (argv[i].startsWith("--")) { const k = argv[i].slice(2); const v = argv[i + 1] && !argv[i + 1].startsWith("--") ? argv[++i] : true; (args[k] = args[k] === undefined ? v : [].concat(args[k], v)); }
    }
    if (args.help || !args.from) {
      console.log("usage: node pixel-motion.js --from A [--via B ...] --to C [--out film.svg] [--strip N] [--no-loop]\n       [--seed S] [--cell PX | --width PX --height PX] [--aspect 16:9] [--style morph|slide-left|slide-right|slide-up|slide-down|zoom-in|zoom-out] [--glow 0..1 --glowSize 0..1] [--color HEX] [--bg HEX] [--fps N] + any DEFAULTS key (--zDepth 2 --blur 2 ...)");
      process.exit(args.help ? 0 : 1);
    }
    const load = (spec) => {
      if (spec.startsWith("grid:")) return sheetFromGrid(spec.slice(5).split("/"));
      if (spec.startsWith("svg:")) { const [file, sym] = spec.slice(4).split("#"); return sheetFromSvg(fs.readFileSync(file, "utf8"), { symbol: sym }); }
      return sheetFromText(spec);
    };
    const sheets = [args.from, ...[].concat(args.via || []), ...[].concat(args.to || [])].map(load);
    const opts = {};
    for (const k of Object.keys(DEFAULTS)) if (args[k] !== undefined) opts[k] = k === "ease" ? args[k] : k === "palette" ? String(args[k]).split(",") : k === "snap" ? args[k] !== "false" : k === "aspect" || k === "style" ? String(args[k]) : Number(args[k]);
    if (args.seed !== undefined) opts.seed = isNaN(Number(args.seed)) ? args.seed : Number(args.seed);
    const seq = sequence(sheets, opts, !args["no-loop"]);
    const render = { cell: Number(args.cell) || 4, width: Number(args.width) || 0, height: Number(args.height) || 0, color: args.color || "#e6e6e6", bg: args.bg, fps: Number(args.fps) || 24, glow: Number(args.glow) || 0, glowSize: args.glowSize !== undefined ? Number(args.glowSize) : 0.5 };
    const svg = args.strip ? toStripSvg(seq, Number(args.strip), render) : toAnimatedSvg(seq, render);
    if (args.out) { fs.writeFileSync(args.out, svg); console.error(`${args.out}: ${sheets.map((s) => s.name).join(" -> ")}, ${seq.plans[0].pool} rects, ${seq.total} ms, ${(svg.length / 1024).toFixed(1)} KB`); }
    else process.stdout.write(svg);
  }

  return api;
});
