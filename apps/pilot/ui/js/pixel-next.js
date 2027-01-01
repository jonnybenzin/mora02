/* The page to try the new pixel movements on (pixel-next.html). All settings stand in the address,
 * so a find is kept or sent by its link. Reads the saved animations, writes nothing. */
(function () {
  'use strict';
  var P = window.PixelMotionNext, $ = function (s) { return document.querySelector(s); };
  var words = function (k) { return k.charAt(0).toUpperCase() + k.slice(1); };
  var DIRS = { '': 'Any', 'in': 'In', out: 'Out', random: 'Random, each picture', each: 'Random, each pixel' };
  var START = { film: 'loader', move: 'morph', dir: '', order: 'random', flip: false, turns: 3, detour: 2, turn: 1, turnLen: 0.4, turnVar: 0, speedVar: 0, mirror: false, back: false, fresh: false,
    duration: 1400, hold: 400, stagger: 0.45, zDepth: 1.5, blur: 0, snap: false, ease: 'inout', seed: 7 };
  var walks = function (s) { return s.move !== 'zoom'; };
  // place, key, label, what it does, [least, most, step] or 'switch' or a list, when it counts
  var ROWS = [
    ['how', 'film', 'Pictures', 'A saved animation; it is only read', function () { return films.map(function (n) { return [n, n]; }); }],
    ['how', 'move', 'Movement', 'How a pixel gets to its place', function () { return Object.keys(P.MOVES).map(function (k) { return [k, k === 'random' ? 'Random, each picture' : words(k)]; }); }],
    ['how', 'dir', 'Direction', 'Where the pixels go', function (s) { return P.MOVES[s.move].map(function (k) { return [k, DIRS[k] || words(k)]; }); }, function (s) { return P.MOVES[s.move].length > 1; }],
    ['how', 'order', 'Order', 'Which pixels start first', function () { return P.ORDERS.map(function (k) { return [k, words(k)]; }); }, function (s) { return s.stagger > 0; }],
    ['how', 'flip', 'Flip order', 'The last ones start first', 'switch', function (s) { return s.stagger > 0 && s.order !== 'random'; }],
    ['how', 'mirror', 'Mirror', 'The left and the right half move alike', 'switch'],
    ['how', 'back', 'Way back', 'The film returns the way it came, played backwards', 'switch'],
    ['how', 'fresh', 'New every round', 'Four different rounds before the film repeats', 'switch'],
    ['path', 'turns', 'Turns', 'How often a pixel changes direction on its way', [0, 8, 1], walks],
    ['path', 'detour', 'Detour (pixels)', 'How far a turn may lead off the straight way', [0, 10, 1], function (s) { return walks(s) && s.move !== 'vortex' && s.turns > 0; }],
    ['path', 'turn', 'Rotation', 'How many of the pixels turn; they turn where their way does', [0, 1, 0.05], walks],
    ['path', 'turnLen', 'Rotation length', 'From a click at the corner to a turn all along the way', [0, 1, 0.05], function (s) { return walks(s) && s.turn > 0; }],
    ['path', 'turnVar', 'Rotation variation', 'How much the length differs from corner to corner', [0, 1, 0.05], function (s) { return walks(s) && s.turn > 0; }],
    ['path', 'speedVar', 'Speed variation', 'Some pixels dawdle, some race', [0, 1, 0.05]],
    ['path', 'snap', 'Snap', 'Pixels hop from cell to cell', 'switch', walks],
    ['time', 'duration', 'Duration (ms)', 'The time from one picture to the next', [200, 6000, 100]],
    ['time', 'hold', 'Hold (ms)', 'How long a picture stands', [0, 4000, 100]],
    ['time', 'ease', 'Ease', 'How a way starts and stops', function () { return [['inout', 'In and out'], ['out', 'Out'], ['linear', 'Even']]; }],
    ['time', 'stagger', 'Stagger', 'How far apart the pixels start', [0, 0.9, 0.05]],
    ['time', 'zDepth', 'Depth (pixels)', 'How far the pixels leave the picture', [0, 12, 0.5]],
    ['time', 'blur', 'Ghosts', 'How many ghosts a moving pixel trails', [0, 6, 1]]
  ];
  var PRESETS = [
    ['Circle in', { move: 'morph', dir: 'in', order: 'circle', turns: 1, stagger: 0.7 }], ['Circle out', { move: 'zoom', dir: 'out', order: 'circle', stagger: 0.75, zDepth: 0 }],
    ['Vortex in', { move: 'vortex', dir: 'in', order: 'spiral', turns: 5, stagger: 0.5, duration: 2200 }], ['Vortex out', { move: 'vortex', dir: 'out', order: 'square', turns: 5, stagger: 0.5, duration: 2200 }],
    ['Diamond', { move: 'slide', dir: 'out', order: 'diamond', turns: 2, stagger: 0.7 }], ['Checkerboard', { move: 'slide', dir: 'down', order: 'checker', turns: 0, stagger: 0.5 }],
    ['Labyrinth', { move: 'morph', dir: '', turns: 8, detour: 5, turn: 1, turnLen: 0.2, zDepth: 0, duration: 3000 }], ['Swarm', { move: 'scatter', turns: 3, speedVar: 0.8, turnVar: 1, duration: 2400, detour: 3 }],
    ['Rain', { move: 'rain', dir: 'down', turns: 0, speedVar: 0.6, zDepth: 0, stagger: 0.6 }], ['Card trick', { move: 'shuffle', mirror: true, turns: 2, order: 'diagonal' }],
    ['Clockwork', { move: 'morph', dir: '', turns: 4, detour: 1, turnLen: 0, snap: true, zDepth: 0, stagger: 0.2, duration: 2000 }], ['Explosion', { move: 'slide', dir: 'each', order: 'circle', turns: 1, turnLen: 1, stagger: 0.3, speedVar: 0.5 }]
  ];
  var LOCKED = ['film', 'duration', 'hold'];   // what a throw leaves alone until it is unlocked

  var films = ['loader'], records = {}, set = Object.assign({}, START), locks = new Set(LOCKED), past = [], rows = {}, seq = null, inks = [], film = null, paused = false, clock = 0, last = 0;
  var note = $('#note'), canvas = $('canvas'), pen = canvas.getContext('2d');
  function say(t) { note.textContent = t; }

  /* ---- the address ---- */
  function write() {
    var q = new URLSearchParams(); Object.keys(START).forEach(function (k) { if (set[k] !== START[k]) q.set(k, set[k] === true ? '1' : String(set[k])); });
    history.replaceState(null, '', location.pathname + (String(q) ? '#' + q : ''));
  }
  function read() {
    var q = new URLSearchParams(location.hash.slice(1)), s = Object.assign({}, START);
    Object.keys(START).forEach(function (k) {
      if (!q.has(k)) return; var v = q.get(k), was = START[k];
      if (typeof was === 'boolean') s[k] = v === '1';
      else if (typeof was === 'number') {
        var span = (ROWS.filter(function (r) { return r[1] === k; })[0] || [])[4] || [0, 4294967295];
        if (v !== '' && isFinite(v)) s[k] = Math.min(span[1], Math.max(span[0], Number(v)));
      } else s[k] = v;
    });
    return mend(s);
  }
  function mend(s) {   // only what the engine knows
    if (!P.MOVES[s.move]) s.move = START.move; if (P.MOVES[s.move].indexOf(s.dir) < 0) s.dir = P.MOVES[s.move][0];
    if (P.ORDERS.indexOf(s.order) < 0) s.order = START.order; if (['inout', 'out', 'linear'].indexOf(s.ease) < 0) s.ease = START.ease; return s;
  }

  /* ---- the controls ---- */
  ROWS.forEach(function (r) {
    var key = r[1], kind = r[4], el = document.createElement('div'), id = 'c-' + key, label = document.createElement('label'), input, out = null;
    el.className = 'row'; el.title = r[3]; label.htmlFor = id; label.textContent = r[2]; el.appendChild(label);
    if (typeof kind === 'function') input = document.createElement('select');
    else {
      input = document.createElement('input'); input.type = kind === 'switch' ? 'checkbox' : 'range';
      if (kind === 'switch') input.className = 'switch'; else { input.min = kind[0]; input.max = kind[1]; input.step = kind[2]; out = document.createElement('output'); out.htmlFor = id; }
    }
    input.id = id; el.appendChild(input); if (out) el.appendChild(out);
    var lock = document.createElement('button'); lock.type = 'button'; lock.className = 'lock'; lock.setAttribute('aria-label', 'Lock ' + r[2]); lock.title = 'A locked value stays when you press Random'; el.appendChild(lock);
    lock.addEventListener('click', function () { if (locks.has(key)) locks.delete(key); else locks.add(key); show(); });
    var held = false;   // one drag is one step back
    input.addEventListener(kind === 'switch' || typeof kind === 'function' ? 'change' : 'input', function () {
      if (!held) remember(); held = input.type === 'range';
      set[key] = input.type === 'checkbox' ? input.checked : input.type === 'range' ? Number(input.value) : input.value; mend(set); change();
    });
    input.addEventListener('change', function () { held = false; });
    rows[key] = { el: el, input: input, out: out, lock: lock, row: r }; $('#' + r[0]).appendChild(el);
  });
  PRESETS.forEach(function (p) {
    var b = document.createElement('button'); b.type = 'button'; b.textContent = p[0];
    b.addEventListener('click', function () { remember(); set = mend(Object.assign({}, START, { film: set.film, seed: set.seed }, p[1])); change(); });
    $('.presets').appendChild(b);
  });
  function show() {   // what does not count with these settings is not there
    Object.keys(rows).forEach(function (k) {
      var x = rows[k], r = x.row;
      x.el.hidden = !!(r[5] && !r[5](set));
      if (typeof r[4] === 'function') { x.input.textContent = ''; r[4](set).forEach(function (o) { var n = document.createElement('option'); n.value = o[0]; n.textContent = o[1]; x.input.appendChild(n); }); x.input.value = set[k]; }
      else if (r[4] === 'switch') x.input.checked = set[k]; else { x.input.value = set[k]; x.out.textContent = String(set[k]); }
      x.lock.textContent = locks.has(k) ? 'locked' : 'lock'; x.lock.setAttribute('aria-pressed', String(locks.has(k)));
    });
    $('#undo').disabled = !past.length;
  }
  function remember() { past.push(JSON.stringify(set)); if (past.length > 100) past.shift(); }
  function roll() {
    remember();
    ROWS.forEach(function (r) {
      var k = r[1], kind = r[4]; if (locks.has(k)) return;
      if (kind === 'switch') set[k] = Math.random() < 0.25;
      else if (typeof kind === 'function') { var all = kind(set); set[k] = all[Math.floor(Math.random() * all.length)][0]; if (k === 'move') mend(set); }
      else { var steps = Math.round((kind[1] - kind[0]) / kind[2]); set[k] = Number((kind[0] + Math.floor(Math.random() * (steps + 1)) * kind[2]).toFixed(2)); }
    });
    set.seed = Math.floor(Math.random() * 1e6); mend(set); change();
  }

  /* ---- the film ---- */
  function colour(c) { return c && c.indexOf('--') === 0 ? getComputedStyle(document.documentElement).getPropertyValue(c).trim() : c; }
  function sheets(d) {
    return d.frames.map(function (f) {
      var cells = []; (f.rows || []).forEach(function (row, y) { for (var x = 0; x < row.length; x++) if (row[x] !== '.' && row[x] !== ' ') cells.push([x, y, row[x] === '#' ? 0 : parseInt(row[x], 36) || 0]); });
      return P.sheetFromCells(d.grid.W, d.grid.H, cells, f.name || 'frame');
    }).filter(function (s) { return s.cells.length; });
  }
  function change() {
    show(); write(); var name = set.film;
    return (records[name] ? Promise.resolve(records[name]) : fetch('pixel/' + encodeURIComponent(name) + '.json').then(function (r) { if (!r.ok) throw new Error(name + ': ' + r.status); return r.json(); })).then(function (d) {
      records[name] = d; if (set.film !== name) return;
      var list = sheets(d); if (list.length < 2) { seq = null; say('"' + name + '" is a single picture: nothing moves. Take another one.'); return; }
      film = d; inks = (d.inks || []).map(function (c) { return c === 'currentColor' ? '#e6e6e6' : colour(c); });
      seq = P.sequence(list, { move: set.move, dir: set.dir, order: set.order, flip: set.flip, turns: set.turns, detour: set.detour, turn: set.turn, turnLen: set.turnLen, turnVar: set.turnVar, speedVar: set.speedVar,
        mirror: set.mirror, back: set.back, rounds: set.fresh ? 4 : 1, duration: set.duration, hold: set.hold, stagger: set.stagger, zDepth: set.zDepth, blur: set.blur, snap: set.snap, ease: set.ease, seed: set.seed, colorVar: 0 }, true);
      clock = 0; say(''); if (paused) draw();
    }).catch(function (e) { say(e.message); });
  }
  function draw() {
    var w = canvas.clientWidth, h = canvas.clientHeight, dpr = window.devicePixelRatio || 1;
    if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) { canvas.width = Math.round(w * dpr); canvas.height = Math.round(h * dpr); }
    pen.setTransform(1, 0, 0, 1, 0, 0); pen.clearRect(0, 0, canvas.width, canvas.height); if (!seq) return;
    var room = 1.35, cell = Math.max(1, Math.floor(Math.min(canvas.width / (seq.W * room), canvas.height / (seq.H * room)))), f = P.at(seq, clock);
    var ox = Math.round((canvas.width - seq.W * cell) / 2), oy = Math.round((canvas.height - seq.H * cell) / 2);
    f.ghosts.concat([f.rects]).forEach(function (layer) {
      layer.forEach(function (r) {
        if (r.a <= 0.005) return;
        var s = r.s * cell; pen.globalAlpha = r.a; pen.fillStyle = inks[r.c] || '#e6e6e6';
        pen.setTransform(1, 0, 0, 1, ox + r.x * cell + s / 2, oy + r.y * cell + s / 2); if (r.r % 90) pen.rotate(r.r * Math.PI / 180);
        pen.fillRect(-s / 2, -s / 2, s, s);
      });
    });
    pen.globalAlpha = 1;
  }
  requestAnimationFrame(function tick(now) { if (!paused) { clock += Math.min(100, now - last); draw(); } last = now; requestAnimationFrame(tick); });

  $('#roll').addEventListener('click', roll);
  $('#undo').addEventListener('click', function () { if (past.length) { set = JSON.parse(past.pop()); change(); } });
  $('#play').addEventListener('click', function () { paused = !paused; this.textContent = paused ? 'Play' : 'Pause'; });
  $('#fresh').addEventListener('click', function () { remember(); set = Object.assign({}, START); locks = new Set(LOCKED); change(); });
  $('#link').addEventListener('click', function () {
    var done = function (ok) { say(ok ? 'Link copied.' : 'Not copied. The address bar holds the link.'); };
    if (navigator.clipboard && window.isSecureContext) { navigator.clipboard.writeText(location.href).then(function () { done(true); }, function () { done(false); }); return; }
    var t = document.createElement('textarea'), ok = false; t.value = location.href; t.style.cssText = 'position:fixed;opacity:0'; document.body.appendChild(t); t.select(); try { ok = document.execCommand('copy'); } catch (e) { ok = false; } t.remove(); done(ok);
  });
  $('#save').addEventListener('click', function () {
    if (!seq) return;
    var url = URL.createObjectURL(new Blob([P.toAnimatedSvg(seq, { cell: Math.max(4, film.cell || 8), pad: Math.ceil(Math.max(seq.W, seq.H) * 0.2), color: '#e6e6e6', inks: inks.length ? inks : undefined })], { type: 'image/svg+xml' })), a = document.createElement('a');
    a.href = url; a.download = set.film + '-' + set.move + '-' + set.seed + '.svg'; a.click(); setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
  });
  window.addEventListener('hashchange', function () { set = read(); change(); });
  set = read(); show();
  fetch('pixel/index.json').then(function (r) { if (!r.ok) throw new Error(); return r.json(); }).then(function (ix) { films = ix.animations || films; }).catch(function () { /* change() says it */ }).then(function () { if (films.indexOf(set.film) < 0) set.film = films[0]; change(); });
})();
