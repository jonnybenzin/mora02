/* screen-pixel.js - the Pixel Studio (next/pixel.html): paint the pictures of a pixel
 * animation, set how the pixels travel, see it run, save it into the UI.
 *
 * The page's look is compiled from Penpot (screen / pixel); this file is the wiring. What
 * it works with:
 *   js/pixel-player.js  draws the preview. It is the player the UI itself uses, fed with the
 *                       record as it stands here, so the preview IS what runs later
 *   js/pixel-motion.js  the maths, the pixel font, the exported SVG
 *   js/pixel-qr.js      the QR codes
 *   PUT /pixel/<name>   the pilot writes pixel/<name>.json (pixel_store.py)
 *   127.0.0.1:8109      the local service that draws a saved animation into Penpot
 *
 * The record (pixel/<name>.json, described in pixel-player.js) is what counts. Fields this
 * page has no control for (fit, cell, ...) go back as they came. A pixel is painted in the
 * colour of the brush and keeps it; without one it has the colour Penpot gives the place where
 * the picture stands (here: HOME). The background is for looking and for the exported file
 * only and is never saved. The glow's colour and the mix belong to the animation.
 *
 * #<name> in the address opens that animation. The work in progress is kept in this
 * browser (localStorage "pixel-studio") until it is saved. Ctrl+Z / Ctrl+Shift+Z go back
 * and forward. */
(function () {
  'use strict';
  var NS = 'http://www.w3.org/2000/svg', DOCTOR = 'http://127.0.0.1:8109', DRAFT = 'pixel-studio';
  var PORT_STATES = ['matching', 'not-matching', 'joined', 'not-joined', 'fan'];   // a port's own; which states there are says the motor (STATES)
  var root = document.querySelector('.studio');
  if (!root) return;
  var $ = function (sel, from) { return (from || root).querySelector(sel); };
  var $$ = function (sel, from) { return Array.prototype.slice.call((from || root).querySelectorAll(sel)); };

  // ---------------------------------------------------------------- the parts of the page
  var ui = {
    create: $('.library > .trigger'), library: $('.library'), view: $('.view > .select-pulldown'), exportSvg: $('.col > .trigger'),
    title: $('.input-title-field'), save: $$('.headline .trigger')[0], penpot: $$('.headline .trigger')[1], remove: $$('.headline .trigger')[2],
    stage: $('.preview .media'), zoom: $('.select-pulldown-icon'), style: $('.style > .select-pulldown'), loop: $('.loop > .select-pulldown'),
    seed: $('.seed .input-field'), snap: $('.motion .select-check-input'), mixers: $$('.input-mixer-labeled'),
    bg: $('.background > .select-brand-color'), mix: $('.mix > .select-brand-color'), glowColor: $('.glow > .select-brand-color'),
    glow: $$('.glow-sliders > .input-slider-labeled')[0], glowSize: $$('.glow-sliders > .input-slider-labeled')[1],
    gridW: $$('.grid-size .input-field')[0], gridH: $$('.grid-size .input-field')[1], ratio: $('.ratio .input:not(.is-hidden) .input-field'), preset: $('.preset > .select-pulldown'),
    paper: $('.picture .row-preview-full .media'), actions: $$('.frame-actions > .trigger'), states: $('.states > .select-switch'),
    strip: $('.frame-list'), chevrons: $$('.frame-strip > svg'), timing: $('.timing'),
    duration: $$('.timing > .input-slider-labeled')[0], hold: $$('.timing > .input-slider-labeled')[1], all: $('.timing .select-check-input'),
    text: $('.text textarea'), poet: $('.text-row > .trigger'), logo: $$('.qr-options .select-check-input')[0], minPx: $$('.qr-options .select-check-input')[1],
    qr: $('.paint-qr > .trigger'), word: $('.paint-word > .trigger'), note: $('.note'),
  };
  // not drawn yet: made from the drawn button it stands beside; drawn as the third one, it is that
  if (!ui.remove) { ui.remove = ui.penpot.cloneNode(true); ui.remove.lastChild.textContent = 'Delete'; ui.penpot.after(ui.remove); }
  ui.remove.title = 'Takes the open animation out of the library';
  function checkOf(row, text) { return $$('.select-check-option', row).filter(function (l) { return $('.label', l).textContent.trim().toLowerCase() === text.toLowerCase(); }).map(function (l) { return $('.select-check-input', l); })[0]; }
  // a check box that is not drawn (yet) is made from the drawn one it stands beside; drawn, it is found by its label
  function checkIn(beside, text, after) {
    var home = beside.closest('.select-check-option'), box = checkOf(home.parentNode, text);
    if (box) return box;
    var twin = home.cloneNode(true);
    $('.label', twin).textContent = text; home[after ? 'after' : 'before'](twin);
    return $('.select-check-input', twin);
  }
  ui.snap = checkOf($('.motion'), 'Snap') || ui.snap; ui.all = checkOf(ui.timing, 'All') || ui.all;
  // control, key in the record's motion, range, step, what it does (shown on hover)
  var KNOBS = [
    [ui.mixers[0], 'stagger', 0, 0.9, 0.05, 'How far apart the pixels start'],
    [ui.mixers[1], 'zDepth', 0, 12, 0.5, 'How far the pixels leave the picture, in pixels'],
    [ui.mixers[2], 'depthFade', 0, 1, 0.05, 'How much a pixel fades while it is far away'],
    [ui.mixers[3], 'focal', 4, 120, 1, 'Camera distance: smaller is a stronger perspective'],
    [ui.mixers[4], 'alphaVar', 0, 1, 0.05, 'How much a pixel may dim on its way'],
    [ui.mixers[5], 'appearFade', 0, 1, 0.05, 'How much a pixel fades when it appears or goes'],
    [ui.mixers[6], 'colorVar', 0, 1, 0.05, 'How many pixels take the Mix colour on their way'],
    [ui.mixers[7], 'blur', 0, 6, 1, 'How many ghosts a moving pixel trails'],
    [ui.mixers[8], 'turn', 0, 1, 0.05, 'How many of the pixels on their way turn: those that travel, come or go'],
  ];
  var FRESH = { duration: 900, hold: 400, stagger: 0.45, zDepth: 1.5, focal: 24, alphaVar: 0.4, depthFade: 0.5, appearFade: 1, colorVar: 0.2, blur: 0, turn: 0, glow: 0, glowSize: 0.5, style: 'morph', snap: false, seed: 7 };
  var STYLES = [['morph', 'Morph'], ['morph-left', 'Morph left'], ['morph-right', 'Morph right'], ['morph-up', 'Morph up'], ['morph-down', 'Morph down'],
    ['slide-left', 'Slide left'], ['slide-right', 'Slide right'], ['slide-up', 'Slide up'], ['slide-down', 'Slide down'], ['zoom-in', 'Zoom in'], ['zoom-out', 'Zoom out']];
  var LOOPS = [['loop', 'Loop'], ['once', 'Once'], ['random', 'Random'], ['still', 'States']];
  var VIEWS = [['all', 'View: all'], ['film', 'View: films'], ['still', 'View: states'], ['port', 'View: ports']];
  var ZOOMS = [['0', 'fit'], ['1', '1x'], ['2', '2x'], ['3', '3x'], ['4', '4x'], ['6', '6x'], ['8', '8x'], ['10', '10x']];
  var SIZES = [5, 8, 10, 16, 19, 24, 32, 48];   // square grids beside the QR sizes; 19 is a port's
  var LOGO_MIN = 29;    // below, the logo covers about as much as the code can mend (measured, pixel-qr.js wounds)
  var GRID_MAX = 128;   // the pilot takes any size; past this the painter's pixels get too small to hit

  // ---------------------------------------------------------------- what is being worked on
  var P, Q, sprite = '';
  var frames = [], current = 0;   // {name, t: {duration, hold}, cells: Map("x,y" -> its colour, '#' for none of its own), qr}
  var W = 10, H = 10, typed = { W: 10, H: 10 }, moved = { x: 0, y: 0 };   // typed: the grid without the ratio; moved: how far the ratio moved the pictures
  var motion = Object.assign({}, FRESH), play = 'loop', all = true;
  var bg = '', zoom = 0;                  // for looking and for the export only
  var nib = 1;                            // the brush's size, in pixels
  var pen = '#', HOME = '--ink-secondary', OUT = '--ink-primary';  // the brush's colour ('#': none); what a pixel without one is shown in here (darker, so a painted white stands out), and in an exported file
  var extra = {}, opened = '', base = '', view = 'all';
  var records = {}, names = [], past = [], ahead = [];

  function slug(t) { return String(t || '').toLowerCase().trim().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, ''); }
  function css(colour) { return colour && colour.indexOf('--') === 0 ? 'var(' + colour + ')' : colour; }
  function hex(colour) { return colour && colour.indexOf('--') === 0 ? getComputedStyle(document.documentElement).getPropertyValue(colour).trim() : colour; }
  var SHORT = { matching: 'match', 'not-matching': 'miss', joined: 'join', 'not-joined': 'off' };   // as the keys and the tiles say it: the full words do not fit there
  function isState(name) { return P.STATES.indexOf(name) > 0; }   // the first is `rest`, an older name for a default frame
  function loops(name) { return isState(name) && frames.some(function (f) { return f.name === name && f.loop; }); }
  function at(key) { var i = key.indexOf(','); return [Number(key.slice(0, i)), Number(key.slice(i + 1))]; }
  function inside(key) { var p = at(key); return p[0] >= 0 && p[1] >= 0 && p[0] < W && p[1] < H; }
  function painted(fr) { var n = 0; fr.cells.forEach(function (ch, k) { if (inside(k)) n++; }); return n; }
  function blank(name) { return { name: name || 'frame', t: {}, cells: new Map() }; }

  // a pixel's colour as it is worked with: files name it by its place in `inks`, or once for a whole frame
  function colourOf(ch, inks, whole) {
    var c = whole || (ch !== '#' && ch.length > 1 ? ch : inks && inks.length ? inks[ch === '#' ? 0 : parseInt(ch, 36)] || inks[0] : '');
    return c && c !== 'currentColor' ? c : '#';
  }
  // the colours in use, the place's own first; [''] alone: no pixel has one
  function inksUsed() {
    var used = new Set();
    frames.forEach(function (f) { f.cells.forEach(function (c, k) { if (c !== '#' && inside(k)) used.add(c); }); });
    return ['currentColor'].concat(Array.from(used).sort());
  }
  function frameOf(f, inks) {
    var cells = new Map(), t = {};
    (f.rows || []).forEach(function (row, y) { for (var x = 0; x < row.length; x++) if (row[x] !== '.' && row[x] !== ' ') cells.set(x + ',' + y, colourOf(row[x], inks, f.ink)); });
    (f.cells || []).forEach(function (c) { cells.set(c.x + ',' + c.y, '#'); });   // the first files had cells
    if (f.duration > 0) t.duration = f.duration;
    if (f.hold >= 0) t.hold = f.hold;
    if (f.ease) t.ease = f.ease;
    if (f.style) t.style = f.style;
    if (f.glow >= 0) t.glow = f.glow;
    if (f.glowSize >= 0) t.glowSize = f.glowSize;
    return { name: f.name || 'frame', t: t, loop: !!f.loop, cells: cells };
  }
  function rowsOf(fr, inks) {
    var rows = [], y;
    for (y = 0; y < H; y++) rows.push(new Array(W).fill('.'));
    fr.cells.forEach(function (ch, k) { if (inside(k)) { var p = at(k); rows[p[1]][p[0]] = ch === '#' ? ch : inks.indexOf(ch).toString(36); } });
    return rows.map(function (r) { return r.join(''); });
  }
  // the animation as the UI stores it; an unpainted frame is not a picture and stays out
  function record() {
    var was = extra.motion, m = Object.assign({}, was);
    Object.keys(motion).forEach(function (k) {   // what an opened file left out stays out until it is set
      if (!was || k in was || motion[k] !== FRESH[k]) m[k] = motion[k];
    });
    if (!m.glowColor) delete m.glowColor;
    if (!(m.palette || []).length && !(was && was.palette)) delete m.palette;
    var inks = inksUsed();
    return Object.assign({}, extra, inks.length > 1 ? { inks: inks } : {}, {
      name: slug(ui.title.value) || 'animation', grid: { W: W, H: H }, cell: extra.cell || 4,
      frames: frames.filter(painted).map(function (fr) { return Object.assign({ name: fr.name }, fr.t, fr.loop ? { loop: true } : {}, { rows: rowsOf(fr, inks) }); }),
      motion: m, play: play,
    });
  }
  function sameAs(d) { return JSON.stringify([d.grid, d.inks || [], d.frames, d.play, Object.entries(d.motion || {}).sort()]); }
  function isDirty() { var d = record(); return sameAs(d) !== base || (opened && d.name !== opened); }

  // ---------------------------------------------------------------- draft, back and forward
  function snapshot() {
    return JSON.stringify({ W: W, H: H, typed: typed, moved: moved, ratio: ui.ratio.value, play: play, all: all, motion: motion, current: current,
      frames: frames.map(function (f) { return { name: f.name, t: f.t, loop: !!f.loop, qr: f.qr, cells: Array.from(f.cells) }; }) });
  }
  function restore(text) {
    var d = JSON.parse(text);
    W = d.W; H = d.H; typed = d.typed; moved = d.moved || { x: 0, y: 0 }; ui.ratio.value = d.ratio || ''; play = d.play; all = d.all; motion = d.motion; current = d.current;
    frames = d.frames.map(function (f) { return { name: f.name, t: f.t || {}, loop: !!f.loop, qr: f.qr, cells: new Map(f.cells.map(function (c) { return [c[0], colourOf(c[1], extra.inks, f.ink)]; })) }; });   // a draft of an older day names colours as the files do
  }
  function keepDraft() {
    try {
      localStorage.setItem(DRAFT, JSON.stringify({ at: snapshot(), title: ui.title.value, extra: extra, opened: opened, base: base, pen: pen, nib: nib, bg: bg, zoom: zoom }));
    } catch (e) { /* no room, no draft: nothing else depends on it */ }
  }
  function commit() {   // after every change
    var now = snapshot();
    if (now !== past[past.length - 1]) { past.push(now); if (past.length > 100) past.shift(); ahead = []; }
    render();
  }
  function undo() { step(past, ahead); }
  function redo() { if (ahead.length) { past.push(ahead.pop()); restore(past[past.length - 1]); render(); } }
  function step(from, to) {
    if (from === past ? past.length < 2 : !ahead.length) return;
    to.push(from.pop());
    restore(past[past.length - 1]);
    render();
  }

  // ---------------------------------------------------------------- opening
  function openRecord(d, saved) {
    extra = JSON.parse(JSON.stringify(d)); extra.motion = extra.motion || {};
    W = d.grid.W; H = d.grid.H; typed = { W: W, H: H }; moved = { x: 0, y: 0 }; ui.ratio.value = '';
    frames = d.frames.map(function (f) { return frameOf(f, d.inks); }); delete extra.inks; current = 0;
    motion = Object.assign({}, FRESH, d.motion); play = d.play || 'loop';
    all = !frames.some(function (f) { return Object.keys(f.t).length; });
    ui.title.value = d.name || ''; opened = saved ? d.name : '';
    base = sameAs(record()); past = []; say(''); note('');
    if (saved) history.replaceState(null, '', location.pathname + location.search + '#' + d.name);   // relative to the address, not to <base>
    commit();
  }
  function openBlank() {
    extra = {}; frames = [blank(), blank()]; current = 0; W = H = 10; typed = { W: 10, H: 10 }; moved = { x: 0, y: 0 }; ui.ratio.value = '';
    motion = Object.assign({ clip: true }, FRESH); play = 'loop'; all = true; opened = ''; ui.title.value = '';
    base = sameAs(record()); past = []; say(''); note('');
    history.replaceState(null, '', location.pathname + location.search);
    commit();
  }
  function getRecord(name) {
    return fetch('pixel/' + encodeURIComponent(name) + '.json', { cache: 'no-store' }).then(function (r) { if (!r.ok) throw new Error(name + ': HTTP ' + r.status); return r.json(); });
  }
  function openNamed(name) {
    return getRecord(name).then(function (d) { openRecord(d, true); }).catch(function (e) { say('not opened: ' + e.message, true); });
  }

  // A step that throws something away asks by its own label and wants a second click;
  // left alone for a while it is what it was.
  var asked = null;
  function sure(el, question) {
    if (asked && asked.el === el) { asked.back(); return true; }
    if (asked) asked.back();
    var label = $('.pixel-name', el) || el.lastChild, was = label.textContent;
    label.textContent = question;
    asked = { el: el, back: function () { clearTimeout(timer); label.textContent = was; asked = null; } };
    var timer = setTimeout(function () { if (asked && asked.el === el) asked.back(); }, 4000);
    return false;
  }

  // ---------------------------------------------------------------- library
  var card = $('.card-pixel').cloneNode(true), cards = document.createElement('div');
  cards.className = 'pixel-cards'; cards.setAttribute('role', 'list');
  $$('.card-pixel').forEach(function (c) { c.remove(); });
  ui.library.appendChild(cards);
  $('.header > .board > span', card).classList.add('pixel-name');
  // the drawn sample carries the loader, which the player may have taken already: the place
  // keeps its class (size and ink are compiled for it), the picture is the animation's own
  $$('.header > :not(.board)', card).forEach(function (i) { i.remove(); });

  function still(rows, inks) {   // one picture as an SVG, a square a pixel
    var svg = document.createElementNS(NS, 'svg'), h = rows.length, w = (rows[0] || '').length;
    svg.setAttribute('viewBox', '0 0 ' + w + ' ' + h); svg.setAttribute('class', 'pixel-still'); svg.setAttribute('aria-hidden', 'true');
    rows.forEach(function (row, y) {
      for (var x = 0; x < row.length; x++) {
        if (row[x] === '.' || row[x] === ' ') continue;
        var r = document.createElementNS(NS, 'rect'), c = inks && inks.length ? inks[row[x] === '#' ? 0 : parseInt(row[x], 36)] || inks[0] : '';
        r.setAttribute('x', x); r.setAttribute('y', y); r.setAttribute('width', 1); r.setAttribute('height', 1); r.setAttribute('fill', c ? css(c) : 'currentColor');
        svg.appendChild(r);
      }
    });
    return svg;
  }
  function homeOf(list) {   // the picture at rest, by the player's rule
    var rest = list.findIndex(function (f) { return f.name === 'rest'; });
    if (rest < 0) rest = list.findIndex(function (f) { return !isState(f.name); });
    return Math.max(0, rest);
  }
  function kindOf(name, d) { return /^port-/.test(name) ? 'port' : (d.play || 'loop') === 'still' ? 'still' : 'film'; }
  function renderLibrary() {
    cards.replaceChildren.apply(cards, names.filter(function (n) { return records[n] && (view === 'all' || kindOf(n, records[n]) === view); }).map(function (name) {
      var el = card.cloneNode(true), d = records[name], home = d.frames[homeOf(d.frames)], pic = still(home.rows || [], home.ink ? [home.ink] : d.inks);
      pic.classList.add('ico-loader'); $('.header', el).prepend(pic);
      $('.pixel-name', el).textContent = name;
      el.classList.toggle('is-active', name === opened);
      el.dataset.name = name; el.title = 'Open ' + name; el.tabIndex = 0; el.setAttribute('role', 'button');
      return el;
    }));
  }
  function listSaved() {
    return fetch('pixel/index.json', { cache: 'no-store' }).then(function (r) { return r.ok ? r.json() : {}; }).then(function (ix) {
      names = ix.animations || [];
      return Promise.all(names.map(function (n) { return getRecord(n).then(function (d) { records[n] = d; }).catch(function () { delete records[n]; }); }));
    }).then(function () { renderLibrary(); if (frames.length) { drawPaper(); runPreview(); } }).catch(function (e) { say('library: ' + e.message, true); });
  }
  cards.addEventListener('click', function (e) {
    var el = e.target.closest('.card-pixel'); if (!el || (el.dataset.name === opened && !isDirty())) return;
    if (!isDirty() || sure(el, 'Discard changes?')) openNamed(el.dataset.name);
  });
  cards.addEventListener('keydown', function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); e.target.closest('.card-pixel').click(); } });

  // ---------------------------------------------------------------- preview
  // One element that behaves like a control of the UI: the player finds the pointer on it,
  // the press and aria-expanded, and shows the states exactly as it will on a real button.
  var stage = document.createElement('div'), soon = 0;
  stage.className = 'pixel-stage'; stage.setAttribute('role', 'button'); stage.tabIndex = 0;
  ui.stage.appendChild(stage);
  function shows() { return frames.filter(painted); }
  // a port has the grey of the vocab's outline it sits on (outline.vocab)
  function home() { return /^port-/.test(slug(ui.title.value)) ? '--ink-muted' : HOME; }
  // The ports are tried out on a real chain in a second window (vocab-lab.html?ports=pixel,
  // js/pixel-ports.js): it gets the picture after every change, and when it asks for it
  var link = 'BroadcastChannel' in window ? new BroadcastChannel('pixel-studio') : null;
  function tellTestWindow(d) { if (link) link.postMessage({ record: JSON.parse(JSON.stringify(d)) }); }
  if (link) link.onmessage = function (e) { if (e.data && e.data.hello && P && frames.length) tellTestWindow(record()); };
  function runPreview() {
    clearTimeout(soon);
    soon = setTimeout(function () {   // a dragged slider restarts the film once, not at every step
      var d = record();
      tellTestWindow(d);
      pair = play === 'still' && d.frames.length ? partner() : null;
      if (zoom && !pair) { d.fit = 'cell'; d.cell = zoom; } else delete d.fit;
      stage.style.color = css(home()); ui.stage.style.background = css(bg) || '';
      stage.setAttribute('aria-expanded', 'false');
      stage.title = play === 'still' ? 'Point, press and click to see the states' : 'Click to play it again';
      ui.stage.classList.toggle('is-pair', !!pair); mate.hidden = !pair;
      if (pair) { showPair(d); return; }
      window.pixelPlayer.unmount(mate); stage.style.width = stage.style.height = '';
      if (d.frames.length) window.pixelPlayer.mount(stage, d); else window.pixelPlayer.unmount(stage);
    }, 60);
  }

  // A port is never seen alone in a chain, so the preview shows it with its counterpart (as it
  // is saved): the out port above, the in port below, both in the state of the frame that is
  // open. Joined, they lie on one another. A click on the counterpart opens it.
  var mate = document.createElement('div'), pair = null, apart = 0;
  mate.className = 'pixel-stage is-mate'; mate.hidden = true; mate.setAttribute('role', 'button'); mate.tabIndex = 0;
  ui.stage.appendChild(mate);
  function partner() {
    var m = /^(port-.+)-(in|out)$/.exec(slug(ui.title.value)), d = m && records[m[1] + (m[2] === 'in' ? '-out' : '-in')];
    return d && d.grid.W === W && d.grid.H === H && (d.play || 'loop') === 'still' ? d : null;
  }
  function isOut() { return /-out$/.test(slug(ui.title.value)); }
  function reach(list) {   // the first and the last row that any of the pictures paints
    var lo = H, hi = -1;
    list.forEach(function (f) { (f.rows || []).forEach(function (r, y) { if (/[^. ]/.test(r)) { lo = Math.min(lo, y); hi = Math.max(hi, y); } }); });
    return [lo, hi];
  }
  function placePair() {   // both with the same pixel, as large as the room allows (or as chosen)
    var cs = getComputedStyle(ui.stage), w = ui.stage.clientWidth - 48, h = ui.stage.clientHeight - 48;
    if (cs.display === 'none' || !(w > 0)) return;
    var cell = zoom || Math.max(1, Math.floor(Math.min(w / W, h / (H + apart))));
    [stage, mate].forEach(function (el) {
      var up = (el === stage) === isOut();
      el.style.width = W * cell + 'px'; el.style.height = H * cell + 'px';
      el.style.setProperty('--apart', (up ? -1 : 1) * apart * cell / 2 + 'px');
    });
  }
  function pose() {   // the state of the open frame, on both; one that lacks it stays at rest
    var list = shows(), i = list.indexOf(frames[current]), f = i < 0 ? null : list[i], name = f && isState(f.name) ? f.name : '';
    var other = name ? pair.frames.findIndex(function (o) { return o.name === name; }) : -1;
    ui.stage.classList.toggle('is-joined', name === 'joined');
    window.pixelPlayer.go(stage, name ? i : homeOf(list));
    window.pixelPlayer.go(mate, other < 0 ? homeOf(pair.frames) : other);
  }
  function showPair(d) {
    var up = reach(isOut() ? d.frames : pair.frames), low = reach(isOut() ? pair.frames : d.frames), other = Object.assign({}, pair), now = pair;
    delete other.fit;
    apart = Math.max(0, Math.min(H, up[1] - low[0] + 1)) + 3;   // so far that three free pixels lie between the two
    stage.title = 'Click to play it again'; mate.title = 'Open ' + pair.name; mate.setAttribute('aria-label', mate.title);
    mate.style.color = css(home());
    ui.stage.style.setProperty('--join', (motion.duration || 300) + 'ms');
    placePair();
    Promise.all([window.pixelPlayer.mount(stage, d), window.pixelPlayer.mount(mate, other)]).then(function () { if (pair === now) pose(); });
  }
  function openPartner() {
    var name = pair.name, find = function () { return $$('.card-pixel', cards).filter(function (c) { return c.dataset.name === name; })[0]; };
    if (!find()) { view = 'all'; choose(ui.view, view); renderLibrary(); }
    find().scrollIntoView({ block: 'nearest' }); find().click();   // the library's own way in, it asks before it throws changes away
  }
  // the two boxes overlap while the pictures do not: the half that is hit says which port is meant
  ui.stage.addEventListener('click', function (e) {
    if (!pair || !e.target.closest('.pixel-stage, .is-pair')) return;
    var r = ui.stage.getBoundingClientRect(), up = e.clientY < r.top + r.height / 2;
    if (!ui.stage.classList.contains('is-joined') && up !== isOut()) { openPartner(); return; }
    window.pixelPlayer.show(stage, homeOf(shows())); window.pixelPlayer.show(mate, homeOf(pair.frames));
    ui.stage.classList.remove('is-joined');
    setTimeout(function () { if (pair) pose(); }, motion.duration || 300);
  });
  mate.addEventListener('keydown', function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); openPartner(); } });
  if ('ResizeObserver' in window) new ResizeObserver(function () { if (pair) placePair(); }).observe(ui.stage);
  function hasOpen() { return play === 'still' && shows().some(function (f) { return f.name === 'open'; }); }
  function pressStage() { if (hasOpen()) stage.setAttribute('aria-expanded', String(stage.getAttribute('aria-expanded') !== 'true')); else if (play !== 'still') runPreview(); }
  stage.addEventListener('click', pressStage);
  stage.addEventListener('keydown', function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); pressStage(); } });

  // ---------------------------------------------------------------- painter
  var paper = document.createElement('canvas'), brush = null, lastCell = null;
  paper.className = 'pixel-paper'; paper.setAttribute('role', 'img');
  ui.paper.appendChild(paper);
  // a port is painted to fit another one: under an in port lies its out port, and the other
  // way round, as they lie on one another once joined. Seen here only, never part of the picture
  function counterpart() {
    var d = partner();
    return d ? d.frames[homeOf(d.frames)].rows || [] : [];
  }
  function drawPaper() {
    var box = ui.paper.getBoundingClientRect(), dpr = window.devicePixelRatio || 1;
    var c = paper.getContext('2d'), fr = frames[current], room = getComputedStyle(ui.paper);
    var cell = Math.min((box.width - parseFloat(room.paddingLeft) - parseFloat(room.paddingRight)) / W, box.height / H);   // beside the brush's colours
    // the grid fills the box, so a cell is rarely a whole number of pixels wide: every line is
    // put on a whole one by itself, and stays sharp
    var edge = function (n) { return Math.round(n * cell * dpr); }, line = Math.max(1, Math.round(dpr));
    paper.width = edge(W); paper.height = edge(H);
    paper.style.width = paper.width / dpr + 'px'; paper.style.height = paper.height / dpr + 'px';
    paper.setAttribute('aria-label', 'Frame ' + (current + 1) + ', ' + W + ' by ' + H + ' pixels, ' + painted(fr) + ' painted');
    c.fillStyle = '#000'; c.fillRect(0, 0, paper.width, paper.height);
    c.fillStyle = hex('--color-blue-60'); c.globalAlpha = 0.45;
    counterpart().forEach(function (row, v) {
      for (var u = 0; u < row.length; u++) if (row[u] !== '.') c.fillRect(edge(u), edge(v), edge(u + 1) - edge(u), edge(v + 1) - edge(v));
    });
    c.globalAlpha = 1;
    for (var y = 0; y < H; y++) for (var x = 0; x < W; x++) {
      var ch = fr.cells.get(x + ',' + y); if (!ch) continue;
      c.fillStyle = hex(ch === '#' ? home() : ch);
      c.fillRect(edge(x), edge(y), edge(x + 1) - edge(x), edge(y + 1) - edge(y));
    }
    if (cell < 4) return;   // lines closer than that are all one sees
    c.fillStyle = hex('--ink-muted'); c.globalAlpha = Number(hex('--alpha-disabled')) || 0.4;   // quiet lines, the pixels shine through
    for (x = 0; x <= W; x++) c.fillRect(Math.min(edge(x), paper.width - line), 0, line, paper.height);
    for (y = 0; y <= H; y++) c.fillRect(0, Math.min(edge(y), paper.height - line), paper.width, line);
  }
  function cellAt(e) {
    var r = paper.getBoundingClientRect();
    return [Math.floor((e.clientX - r.left) / r.width * W), Math.floor((e.clientY - r.top) / r.height * H)];
  }
  function dab(p) {   // a square of the brush's size around the pointer; an even one has its middle up and left of the centre
    var from = Math.floor((nib - 1) / 2), cells = frames[current].cells;
    for (var y = 0; y < nib; y++) for (var x = 0; x < nib; x++) {
      var k = (p[0] - from + x) + ',' + (p[1] - from + y); if (!inside(k)) continue;
      if (brush) cells.set(k, pen); else cells.delete(k);
    }
  }
  function stroke(to) {   // a fast hand skips pixels between two events: the line between them is painted
    var n = Math.max(Math.abs(to[0] - lastCell[0]), Math.abs(to[1] - lastCell[1]), 1);
    for (var i = 0; i <= n; i++) dab([Math.round(lastCell[0] + (to[0] - lastCell[0]) * i / n), Math.round(lastCell[1] + (to[1] - lastCell[1]) * i / n)]);
    lastCell = to; drawPaper();
  }
  paper.addEventListener('contextmenu', function (e) { e.preventDefault(); });
  paper.addEventListener('pointerdown', function (e) {
    var p = cellAt(e);
    brush = e.button === 2 ? false : frames[current].cells.get(p[0] + ',' + p[1]) !== pen;   // on a pixel of the brush's own colour it erases
    frames[current].qr = false; lastCell = p; stroke(p);
    try { paper.setPointerCapture(e.pointerId); } catch (err) { /* a synthetic pointer has nothing to capture */ }
  });
  paper.addEventListener('pointermove', function (e) { if (brush !== null) stroke(cellAt(e)); });
  ['pointerup', 'pointercancel'].forEach(function (what) { paper.addEventListener(what, function () { if (brush !== null) { brush = null; commit(); } }); });

  // The brush's colours stand beside the grid: the drawn narrow selector of the preview
  // (select-pulldown-icon) with the drawn swatches of the background's colour box as its choices
  var pens = ui.zoom.cloneNode(true), penValue = $('.value', pens), penMenu = $('.menu', pens);
  pens.classList.add('pixel-pen'); pens.classList.remove('is-open'); penValue.classList.add('color-swatch');
  penMenu.replaceChildren.apply(penMenu, $$('.menu > .row', ui.bg).map(function (row) {
    var out = document.createElement('li'); out.className = 'row'; out.setAttribute('role', 'presentation');
    $$('.color-swatch', row).forEach(function (s) {
      var o = document.createElement('span'), none = !s.dataset.value;
      o.className = s.className.replace('prim-reset', '').trim() + ' option'; o.classList.remove('is-selected'); o.setAttribute('role', 'option');
      o.style.cssText = s.style.cssText; o.dataset.value = s.dataset.value || '#';
      o.title = none ? 'No colour of its own: as set in Penpot' : s.getAttribute('aria-label'); o.setAttribute('aria-label', o.title);
      out.appendChild(o);
    });
    return out;
  }));
  $('.field', pens).title = 'Colour of the brush'; $('.field', pens).setAttribute('aria-label', 'Colour of the brush');
  ui.paper.closest('.row-preview-full').appendChild(pens);
  // The brush's size, the second selector below the colours, in the steps of the preview's size
  var nibs = ui.zoom.cloneNode(true); nibs.classList.add('pixel-nib'); nibs.classList.remove('is-open');
  options(nibs, ZOOMS.slice(1));
  $('.field', nibs).title = 'Size of the brush, in pixels'; $('.field', nibs).setAttribute('aria-label', 'Size of the brush');
  nibs.addEventListener('pulldown-change', function (e) { nib = Number(e.detail.value); keepDraft(); });
  pens.after(nibs);
  // Back and forward stand in the painter too, below the colours (user 2026-12-27). There is no
  // drawn mark for them yet: this one is put together here, forward is its mirror image
  var steps = document.createElement('div'); steps.className = 'pixel-steps';
  var stepKeys = [['Undo (Ctrl+Z)', undo], ['Redo (Ctrl+Shift+Z)', redo]].map(function (s) {
    var b = ui.actions[0].cloneNode(false);
    b.innerHTML = '<svg class="ico" viewBox="0 0 16 16" aria-hidden="true"><path d="M6 3 2.5 6.5 6 10M3 6.5h6.5a3.25 3.25 0 0 1 0 6.5H6" fill="none" stroke="currentColor" stroke-width="1.5"/></svg>';
    b.title = s[0]; b.setAttribute('aria-label', s[0]); b.addEventListener('click', s[1]); steps.appendChild(b);
    return b;
  });
  nibs.after(steps);
  function renderSteps() { stepKeys[0].disabled = past.length < 2; stepKeys[1].disabled = !ahead.length; }
  function renderPen() {
    window.selectPulldownSet(pens, $$('.option', pens).filter(function (o) { return o.dataset.value === pen; })[0], '');
    penValue.classList.toggle('color-swatch--none', pen === '#'); penValue.style.background = pen === '#' ? '' : css(pen);
  }
  pens.addEventListener('pulldown-change', function (e) { pen = e.detail.value; renderPen(); keepDraft(); });
  var inkCell = $('.look .colors > .ink'); if (inkCell) inkCell.remove();   // still drawn beside the background; the brush has it now

  // ---------------------------------------------------------------- the line between the two columns
  // Dragged to the left it gives the painter and the frames more room; kept in this browser.
  // The least and the most are said in css/screen-pixel.css. A double click puts it back.
  var line = $('.workspace > .static-divider'), picture = $('.picture'), WIDTH = 'pixel-studio-width', pull = null;
  line.setAttribute('role', 'separator'); line.setAttribute('aria-orientation', 'vertical'); line.setAttribute('aria-label', 'Width of the painter'); line.tabIndex = 0;
  line.title = 'Drag to share the room; double click puts it back';
  function share(px) {
    if (px) picture.style.setProperty('--picture-w', Math.round(px) + 'px'); else picture.style.removeProperty('--picture-w');
    try { if (px) localStorage.setItem(WIDTH, Math.round(picture.getBoundingClientRect().width)); else localStorage.removeItem(WIDTH); } catch (e) { /* not kept, that is all */ }
  }
  try { if (Number(localStorage.getItem(WIDTH))) share(Number(localStorage.getItem(WIDTH))); } catch (e) { /* as drawn */ }
  line.addEventListener('pointerdown', function (e) {
    if (e.button) return;
    pull = { x: e.clientX, w: picture.getBoundingClientRect().width }; line.classList.add('is-pulled'); e.preventDefault();
    try { line.setPointerCapture(e.pointerId); } catch (err) { /* a synthetic pointer has nothing to capture */ }
  });
  line.addEventListener('pointermove', function (e) { if (pull) share(pull.w + pull.x - e.clientX); });
  ['pointerup', 'pointercancel'].forEach(function (what) { line.addEventListener(what, function () { pull = null; line.classList.remove('is-pulled'); }); });
  line.addEventListener('dblclick', function () { share(0); });
  line.addEventListener('keydown', function (e) {
    var by = e.key === 'ArrowLeft' ? 20 : e.key === 'ArrowRight' ? -20 : 0; if (!by) return;
    e.preventDefault(); share(picture.getBoundingClientRect().width + by);
  });

  // ---------------------------------------------------------------- frames
  var tile = $('.frame--default', ui.strip).cloneNode(true);
  function caption(fr, i) {
    if (isState(fr.name)) {   // the frames of a loop are counted: matching 1, matching 2
      var same = frames.filter(function (f) { return f.name === fr.name; });
      return (SHORT[fr.name] || fr.name) + (same.length > 1 ? ' ' + (same.indexOf(fr) + 1) : '');
    }
    if (fr.name === 'rest' || (play === 'still' && fr.name === 'frame')) return isPort() ? 'rest' : 'default';
    return fr.name === 'frame' ? String(i + 1) : fr.name;
  }
  function renderStrip() {
    var inks = inksUsed();
    ui.strip.replaceChildren.apply(ui.strip, frames.map(function (fr, i) {
      var el = tile.cloneNode(true);
      el.classList.toggle('frame--active', i === current); el.classList.toggle('frame--default', i !== current);
      $('.media', el).replaceChildren(still(rowsOf(fr, inks), inks));
      $('.cell-label > *', el).textContent = caption(fr, i);
      el.title = 'Frame ' + (i + 1) + ': ' + caption(fr, i); el.tabIndex = 0; el.setAttribute('role', 'button'); el.setAttribute('aria-pressed', String(i === current));
      return el;
    }));
    var el = ui.strip.children[current];   // scrolls the strip alone; scrollIntoView would move the page too
    if (el.offsetLeft < ui.strip.scrollLeft) ui.strip.scrollLeft = el.offsetLeft;
    else if (el.offsetLeft + el.offsetWidth > ui.strip.scrollLeft + ui.strip.clientWidth) ui.strip.scrollLeft = el.offsetLeft + el.offsetWidth - ui.strip.clientWidth;
    ui.chevrons[0].classList.toggle('is-off', current === 0); ui.chevrons[1].classList.toggle('is-off', current === frames.length - 1);
  }
  function pick(i) {
    current = Math.max(0, Math.min(frames.length - 1, i));
    keepDraft(); renderStrip(); drawPaper(); renderFrameSettings();
    var to = shows().indexOf(frames[current]);   // in an icon's states a click on a frame shows the way there
    if (pair) { if (stage.classList.contains('has-pix')) pose(); } else if (play === 'still' && to >= 0 && stage.classList.contains('has-pix')) {
      // from rest, or the state before it might say how (whoSays); the way back to rest starts at the other picture
      var list = shows(), rest = homeOf(list), other = list.findIndex(function (f, k) { return k !== rest && !isState(f.name); });
      window.pixelPlayer.go(stage, to === rest && other >= 0 ? other : rest, true);
      window.pixelPlayer.go(stage, to);
    }
  }
  // A frame is taken with the mouse and put between two others; a line shows where it will go.
  // A finger scrolls the strip instead; with the keyboard it is Alt and an arrow.
  var grip = null;
  function move(from, to) {   // to: the place in the row without the moved one
    frames.splice(to, 0, frames.splice(from, 1)[0]); current = to; commit();
  }
  function gapAt(x) {
    var tiles = Array.prototype.slice.call(ui.strip.children), i = 0;
    while (i < tiles.length) { var b = tiles[i].getBoundingClientRect(); if (x < b.left + b.width / 2) break; i++; }
    return i;
  }
  function dragTo(x) {
    var b = ui.strip.getBoundingClientRect();
    if (x < b.left + 20) ui.strip.scrollLeft -= 12; else if (x > b.right - 20) ui.strip.scrollLeft += 12;
    grip.gap = gapAt(x);
    Array.prototype.forEach.call(ui.strip.children, function (el, i) {
      el.classList.toggle('is-moved', i === grip.from);
      el.classList.toggle('is-before', i === grip.gap); el.classList.toggle('is-after', i === frames.length - 1 && grip.gap === frames.length);
    });
  }
  ui.strip.addEventListener('pointerdown', function (e) {
    var el = e.target.closest('.frame'); if (!el || e.button || e.pointerType === 'touch') return;
    grip = { from: Array.prototype.indexOf.call(ui.strip.children, el), x: e.clientX, on: false, gap: -1 };
  });
  document.addEventListener('pointermove', function (e) {
    if (!grip || (!grip.on && Math.abs(e.clientX - grip.x) < 6)) return;
    grip.on = true; document.body.classList.add('is-moving-frame'); e.preventDefault(); dragTo(e.clientX);
  });
  function letGo(drop) {
    var g = grip; grip = null; if (!g || !g.on) return;
    document.body.classList.remove('is-moving-frame');
    var to = g.gap > g.from ? g.gap - 1 : g.gap;
    if (drop && to !== g.from) move(g.from, to); else renderStrip();
  }
  document.addEventListener('pointerup', function () { letGo(true); });
  document.addEventListener('pointercancel', function () { letGo(false); });
  document.addEventListener('keydown', function (e) { if (e.key === 'Escape' && grip) letGo(false); });
  ui.strip.addEventListener('dragstart', function (e) { e.preventDefault(); });
  ui.strip.addEventListener('click', function (e) { var el = e.target.closest('.frame'); if (el) pick(Array.prototype.indexOf.call(ui.strip.children, el)); });
  ui.strip.addEventListener('keydown', function (e) {
    if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight' && e.key !== 'Enter' && e.key !== ' ') return;
    var i = Array.prototype.indexOf.call(ui.strip.children, e.target.closest('.frame')); if (i < 0) return;
    if (e.altKey && /^Arrow/.test(e.key)) {
      var to = i + (e.key === 'ArrowLeft' ? -1 : 1); e.preventDefault();
      if (to >= 0 && to < frames.length) { move(i, to); ui.strip.children[current].focus(); }
      return;
    }
    e.preventDefault(); pick(i + (e.key === 'ArrowLeft' ? -1 : e.key === 'ArrowRight' ? 1 : 0)); ui.strip.children[current].focus();
  });
  ui.chevrons.forEach(function (c, i) { c.addEventListener('click', function () { pick(current + (i ? 1 : -1)); }); });
  [['New frame', function () { frames.splice(++current, 0, blank()); }],
   ['Duplicate frame', function () { var f = frames[current], s = (isState(f.name) && !loops(f.name)) || f.name === 'rest'; frames.splice(++current, 0, { name: s ? 'frame' : f.name, t: s ? {} : Object.assign({}, f.t), loop: !s && !!f.loop, cells: new Map(f.cells) }); }],
   ['Clear frame', function () { var f = frames[current]; f.cells = new Map(); f.qr = false; if (!isState(f.name)) f.name = 'frame'; }],
   ['Delete frame', function () { if (frames.length > 1) { frames.splice(current, 1); current = Math.min(current, frames.length - 1); } else frames = [blank()]; }],
  ].forEach(function (a, i) {
    ui.actions[i].title = a[0]; ui.actions[i].setAttribute('aria-label', a[0]);
    ui.actions[i].addEventListener('click', function () { a[1](); commit(); });
  });
  // a state is there once: given to this frame, the one that had it is a default again. The
  // time belongs to the state and goes along. Only a state that loops may have several frames
  $$('.select-switch-option', ui.states).forEach(function (k) { k.classList.add('tone-gray'); });   // the drawing says it on the lit key only
  // a port has two states of its own, no control's: their keys are made from a drawn one
  PORT_STATES.forEach(function (name) {
    if ($('[data-value="' + name + '"]', ui.states)) return;
    var key = $('[data-value="hover"]', ui.states).cloneNode(true);
    key.dataset.value = name; key.setAttribute('aria-checked', 'false'); $('.label', key).textContent = SHORT[name] || name;
    key.title = { matching: 'A port that fits is near', 'not-matching': 'A port that does not fit is near', joined: 'The two ports are connected',
      'not-joined': 'The step lies in the chain, but is not connected to this neighbour', fan: 'Connected to steps further away: their small steps hang on the pixel furthest to the right' }[name];
    ui.states.appendChild(key);
  });
  function isPort() { return /^port-/.test(slug(ui.title.value)); }
  function showKeys() {   // only the states this picture can have, and one it already has
    var port = isPort();
    $$('.select-switch-option', ui.states).forEach(function (k) {
      var v = k.dataset.value, fits = v === 'default' || (PORT_STATES.indexOf(v) >= 0) === port || frames.some(function (f) { return f.name === v; });
      k.style.display = fits ? '' : 'none'; k.disabled = !fits;
      if (v === 'default') $('.label', k).textContent = port ? 'rest' : 'default';   // a port has six keys, their words are short
    });
  }
  ui.states.addEventListener('switch-change', function (e) {
    var name = e.detail.value, f = frames[current], joins = loops(name);
    f.loop = joins;
    if (name === 'default') { if (isState(f.name)) f.name = 'frame'; } else {
      if (!joins) frames.forEach(function (o) { if (o !== f && o.name === name) { o.name = 'frame'; f.t = o.t; o.t = {}; } });
      f.name = name; play = 'still';
    }
    commit();
  });

  // ---------------------------------------------------------------- the frame's times
  // "Loop": the state keeps moving while it lasts. "Ease": how the way to the picture starts and stops
  ui.loopState = checkIn(ui.all, 'Loop'); ui.ease = checkIn(ui.all, 'Ease');
  // how the pixels travel belongs to the way to a picture, like its time: the pulldown stands at the
  // frames' buttons, above the frames; the keys of the states stand below them
  var way = ui.style.closest('.style'); $('.frame-tools').appendChild(way); $('.frame-strip').after($('.film .states'));
  ui.ease.closest('label').title = 'The way to this picture starts and stops softly; off: even speed, so a loop with hold 0 runs through without slowing';
  ui.ease.addEventListener('change', function () {
    var ease = ui.ease.checked ? 'inout' : 'linear';
    if (all) motion.ease = ease; else frames[current].t.ease = ease;
    commit();
  });
  ui.loopState.closest('label').title = 'Run through the frames of this state while it lasts; off: go to its first frame and stand';
  ui.loopState.addEventListener('change', function () {
    var f = frames[current], same = frames.filter(function (o) { return o.name === f.name; });
    same.forEach(function (o) { o.loop = ui.loopState.checked; });
    // a loop runs between the state's own pictures, so it needs a second one: a copy to paint on
    if (f.loop && same.length < 2) frames.splice(++current, 0, { name: f.name, t: Object.assign({}, f.t), loop: true, cells: new Map(f.cells) });
    commit();
  });
  // the glow is the picture's own, so every frame has it, the one at rest as well: its sliders
  // stand under the states' keys, not with the look of the whole animation
  var glows = $('.glow-sliders'), line = glows.previousElementSibling;
  if (line && line.matches('.static-divider')) line.remove();
  $('.film .states').after(glows);
  // The default frame of an icon has no way of its own. Two or more pictures that are no states
  // (the logo: large, small) are switched by the page: each says how the pixels travel to it.
  function moves(fr) { return play !== 'still' || isState(fr.name) || frames.filter(function (f) { return !isState(f.name); }).length > 1; }
  function renderFrameSettings() {
    var f = frames[current], key = $('[data-value="' + (isState(f.name) ? f.name : 'default') + '"]', ui.states);
    showKeys(); window.selectSwitchChoose(key);
    ui.all.checked = all;
    ui.loopState.closest('label').hidden = play !== 'still' || !isState(f.name); ui.loopState.checked = loops(f.name);
    ui.duration.hidden = !all && !moves(f);
    ui.ease.closest('label').hidden = way.hidden = ui.duration.hidden;
    choose(ui.style, (!all && f.t.style) || motion.style);
    ui.ease.checked = ((!all && f.t.ease) || motion.ease) !== 'linear';
    ui.hold.hidden = play === 'still' && !loops(f.name);   // a state stands as long as it lasts
    window.inputSliderSet(ui.duration, !all && f.t.duration ? f.t.duration : motion.duration);
    window.inputSliderSet(ui.hold, !all && f.t.hold >= 0 ? f.t.hold : motion.hold);
    [[ui.glow, 'glow'], [ui.glowSize, 'glowSize']].forEach(function (s) { window.inputSliderSet(s[0], !all && f.t[s[1]] >= 0 ? f.t[s[1]] : motion[s[1]]); });
  }
  [[ui.duration, 'duration'], [ui.hold, 'hold'], [ui.glow, 'glow'], [ui.glowSize, 'glowSize']].forEach(function (s) {
    s[0].addEventListener('value-change', function (e) { if (all) motion[s[1]] = e.detail.value; else frames[current].t[s[1]] = e.detail.value; later(); });
  });
  ui.all.addEventListener('change', function () {
    all = ui.all.checked;
    if (all) {   // what this frame has holds for every frame from now on
      Object.assign(motion, frames[current].t);
      frames.forEach(function (f) { f.t = {}; });
    }
    commit();
  });

  // ---------------------------------------------------------------- motion and colours
  var waits = 0;
  function later() { runPreview(); clearTimeout(waits); waits = setTimeout(commit, 250); }   // one step back is one drag, not every number on its way
  function range(el, min, max, by, tip) { el.dataset.min = min; el.dataset.max = max; el.dataset.step = by; el.title = tip; el.setAttribute('aria-label', $('.label', el).textContent.trim()); }
  range(ui.duration, 50, 4000, 10, 'The way to the next picture, in ms'); range(ui.hold, 0, 8000, 10, 'How long the picture stands, in ms');
  range(ui.glow, 0, 1, 0.05, 'How bright this picture glows; with All: every picture'); range(ui.glowSize, 0, 1, 0.05, 'How far the glow reaches');
  KNOBS.forEach(function (k) {
    range(k[0], k[2], k[3], k[4], k[5]);
    k[0].addEventListener('value-change', function (e) { motion[k[1]] = e.detail.value; later(); });
  });
  function options(el, list) {
    var menu = $('.menu', el), first = $('.option', menu);
    menu.replaceChildren.apply(menu, list.map(function (o) { var li = first.cloneNode(false); li.dataset.value = o[0]; li.textContent = o[1]; li.classList.remove('is-selected'); return li; }));
  }
  function choose(el, value) { window.selectPulldownSet(el, $$('.option', el).filter(function (o) { return o.dataset.value === String(value); })[0]); }
  options(ui.style, STYLES); options(ui.loop, LOOPS); options(ui.view, VIEWS); options(ui.zoom, ZOOMS);
  $('.field', ui.style).title = 'How the pixels travel to this picture; Morph with a direction moves them that way only, inside the picture'; $('.field', ui.loop).title = 'How it runs; States: the page moves it (hover, active, open)';
  $('.field', ui.zoom).title = 'Size of a pixel in the preview';
  ui.style.addEventListener('pulldown-change', function (e) { if (all) motion.style = e.detail.value; else frames[current].t.style = e.detail.value; commit(); });
  ui.loop.addEventListener('pulldown-change', function (e) { play = e.detail.value; commit(); });
  ui.view.addEventListener('pulldown-change', function (e) { view = e.detail.value; renderLibrary(); });
  ui.zoom.addEventListener('pulldown-change', function (e) { zoom = Number(e.detail.value); keepDraft(); runPreview(); });
  ui.snap.closest('label').title = 'Pixels hop from place to place instead of sliding';
  ui.snap.addEventListener('change', function () { motion.snap = ui.snap.checked; commit(); });
  ui.clip = checkIn(ui.snap, 'Clip', true);
  ui.clip.closest('label').title = 'Pixels are cut off at the edge of the grid, the glow is not; off: they may fly out of the picture';
  ui.clip.addEventListener('change', function () { motion.clip = ui.clip.checked; commit(); });
  ui.seed.closest('.input').title = 'Another number, another way for the pixels';
  ui.seed.addEventListener('input', function () { var v = ui.seed.value.trim(); motion.seed = v === '' ? 1 : isNaN(Number(v)) ? v : Number(v); later(); });
  ui.bg.addEventListener('color-change', function (e) { bg = e.detail.value; keepDraft(); runPreview(); });
  ui.mix.addEventListener('color-change', function (e) { motion.palette = e.detail.value ? [e.detail.value] : []; commit(); });
  ui.glowColor.addEventListener('color-change', function (e) { motion.glowColor = e.detail.value; commit(); });
  ui.bg.title = 'For the preview and the export; none is transparent';
  ui.mix.title = 'The colour some pixels take on their way (color var)'; ui.glowColor.title = 'none: every pixel glows in its own colour';

  // ---------------------------------------------------------------- grid
  // The pictures stay in the middle; what is outside is kept until it is saved. From ratio to
  // ratio the way is counted from the typed grid: half pixels added up would move the picture
  function resize(w, h, ratio) {
    w = Math.max(1, Math.min(GRID_MAX, w)); h = Math.max(1, Math.min(GRID_MAX, h));
    var dx = Math.trunc((w - W) / 2), dy = Math.trunc((h - H) / 2);
    if (ratio) { var to = { x: Math.trunc((w - typed.W) / 2), y: Math.trunc((h - typed.H) / 2) }; dx = to.x - moved.x; dy = to.y - moved.y; moved = to; }
    if (dx || dy) frames.forEach(function (f) { f.cells = new Map(Array.from(f.cells).map(function (c) { var p = at(c[0]); return [(p[0] + dx) + ',' + (p[1] + dy), c[1]]; })); });
    W = w; H = h;
  }
  function ratioOf(text) {
    var m = /^\s*(\d+)\s*[:x\/]\s*(\d+)\s*$/i.exec(text); if (!m || !Number(m[1]) || !Number(m[2])) return null;
    var gcd = function (a, b) { return b ? gcd(b, a % b) : a; }, g = gcd(Number(m[1]), Number(m[2]));
    return [m[1] / g, m[2] / g];
  }
  // the smallest whole grid of the ratio that holds what was typed (and what is painted)
  function applyRatio() {
    var r = ratioOf(ui.ratio.value), need = { W: typed.W, H: typed.H };
    if (!ui.ratio.value.trim()) { resize(typed.W, typed.H, true); commit(); return; }
    if (!r) { note('A ratio is two numbers, like 16:9', true); return; }
    var box = bounds(); need.W = Math.max(need.W, box.w); need.H = Math.max(need.H, box.h);
    var k = Math.max(Math.ceil(need.W / r[0]), Math.ceil(need.H / r[1]));
    if (r[0] * k > GRID_MAX || r[1] * k > GRID_MAX) { note(ui.ratio.value.trim() + ' would need a grid of ' + r[0] * k + ' × ' + r[1] * k + ', the largest is ' + GRID_MAX, true); return; }
    resize(r[0] * k, r[1] * k, true); note(''); commit();
  }
  function bounds() {   // the largest picture
    var w = 0, h = 0;
    frames.forEach(function (f) {
      var xs = [], ys = [];
      f.cells.forEach(function (ch, k) { if (inside(k)) { var p = at(k); xs.push(p[0]); ys.push(p[1]); } });
      if (xs.length) { w = Math.max(w, Math.max.apply(null, xs) - Math.min.apply(null, xs) + 1); h = Math.max(h, Math.max.apply(null, ys) - Math.min.apply(null, ys) + 1); }
    });
    return { w: w, h: h };
  }
  function setGrid(w, h) { resize(w, h); typed = { W: W, H: H }; moved = { x: 0, y: 0 }; ui.ratio.value = ''; note(''); commit(); }
  [[ui.gridW, 'Pixels across'], [ui.gridH, 'Pixels down']].forEach(function (g) {
    g[0].inputMode = 'numeric'; g[0].setAttribute('aria-label', g[1]); g[0].closest('.input').title = g[1];
    g[0].addEventListener('change', function () {
      var w = parseInt(ui.gridW.value, 10), h = parseInt(ui.gridH.value, 10);
      if (w > 0 && h > 0) setGrid(Math.min(w, GRID_MAX), Math.min(h, GRID_MAX)); else render();
    });
  });
  ui.ratio.setAttribute('aria-label', 'Ratio, like 16:9'); ui.ratio.addEventListener('change', applyRatio);
  [ui.gridW, ui.gridH, ui.ratio].forEach(function (f) { f.addEventListener('keydown', function (e) { if (e.key === 'Enter') f.blur(); }); });
  ui.preset.addEventListener('pulldown-change', function (e) { var s = Number(e.detail.value); setGrid(s, s); });
  function renderPresets() {
    var list = SIZES.map(function (s) { return [s, s + ' × ' + s + (s === 19 ? ' port' : '')]; }), size, stamp = stampOf();
    for (size = qrMin(); size <= Q.MAX; size += 4) list.push([size, 'QR ' + size + ' × ' + size + ', ' + Q.room(size, stamp) + ' characters']);
    options(ui.preset, list);
    var hit = W === H && $$('.option', ui.preset).filter(function (o) { return o.dataset.value === String(W); })[0];
    window.selectPulldownSet(ui.preset, hit || null, 'Preset');
    if (hit) $('.value', ui.preset).textContent = 'Preset';   // the grid's numbers stand beside it already
  }

  // ---------------------------------------------------------------- text: a word, QR codes
  function stampOf() { return ui.logo.checked && sprite ? P.sheetFromSvg(sprite, { symbol: 'logo-small' }) : undefined; }
  function qrMin() { return ui.logo.checked ? LOGO_MIN : Q.MIN; }
  function qrSize() { var s = Q.sizeFor(Math.min(W, H)); return s < qrMin() ? 0 : s; }
  function qrLines(room) {   // every line a code; a line that is too long goes on in the next one, between two words
    var out = [];
    ui.text.value.split('\n').map(function (l) { return l.trim(); }).filter(Boolean).forEach(function (line) {
      var now = '';
      line.split(/\s+/).forEach(function (word) {
        var longer = (now + ' ' + word).trim();
        if (now && Q.length(longer) > room) { out.push(now); now = word; } else now = longer;
      });
      out.push(now);
    });
    return out;
  }
  // the size the codes will have: the grid's if they fit, else the smallest that holds the longest line
  function qrPlan() {
    var stamp = stampOf(), size = qrSize(), longest = function (l) { return Math.max.apply(null, l.map(Q.length)); }, lines;
    if (!ui.text.value.trim()) return null;
    if (size) { lines = qrLines(Q.room(size, stamp)); if (longest(lines) <= Q.room(size, stamp)) return { size: size, lines: lines, stamp: stamp }; }
    lines = qrLines(Infinity);
    for (var s = Math.max(qrMin(), size); s <= Q.MAX; s += 4) if (longest(lines) <= Q.room(s, stamp)) return { size: s, lines: lines, stamp: stamp };
    lines = qrLines(Q.room(Q.MAX, stamp));
    return { size: longest(lines) <= Q.room(Q.MAX, stamp) ? Q.MAX : 0, lines: lines, stamp: stamp };
  }
  function centred(cells, w, h) {
    var dx = Math.floor((W - w) / 2), dy = Math.floor((H - h) / 2);
    return new Map(cells.map(function (c) { return [(c[0] + dx) + ',' + (c[1] + dy), pen]; }));
  }
  function grow(w, h) { if (w > W || h > H) { resize(Math.max(W, w), Math.max(H, h)); typed = { W: W, H: H }; moved = { x: 0, y: 0 }; ui.ratio.value = ''; return true; } return false; }
  function keepState(f, was) { if (isState(was.name) || was.name === 'rest') f.name = was.name; f.t = was.t; return f; }
  function paintWord() {
    var text = ui.text.value.trim(); if (!text) { ui.text.focus(); note('Type a word first'); return; }
    var missing = Array.from(new Set(text.toUpperCase())).filter(function (ch) { return !/\s/.test(ch) && !P.FONT[ch]; });
    var sh = P.sheetFromText(text);
    if (sh.w > GRID_MAX || sh.h > GRID_MAX) { note('"' + text.slice(0, 16) + '…" is ' + sh.w + ' pixels wide, the largest grid is ' + GRID_MAX + '; use several lines', true); return; }
    var grew = grow(sh.w, sh.h);
    frames[current] = keepState({ name: text.replace(/\s+/g, ' ').slice(0, 16), cells: centred(sh.cells.map(function (c) { return [c.x, c.y]; }), sh.w, sh.h) }, frames[current]);
    commit();
    note([grew ? 'The grid grew to ' + W + ' × ' + H : '', missing.length ? 'The pixel font has no ' + missing.join(' ') + ', a dot stands there' : ''].filter(Boolean).join('. '));
  }
  function paintQr() {
    var p = qrPlan(); if (!p) { ui.text.focus(); note('Type the text of the code first'); return; }
    if (!p.size) { note('One word is too long for the largest code', true); return; }
    var grew = grow(p.size, p.size), made = p.lines.map(function (line) {
      var cells = [];
      Q.rows(line, p.size, undefined, p.stamp, ui.minPx.checked).forEach(function (row, y) { for (var x = 0; x < p.size; x++) if (row[x] === '#') cells.push([x, y]); });
      return { name: line.slice(0, 16), t: {}, qr: true, cells: centred(cells, p.size, p.size) };
    }), old = 1;
    // codes painted again take the place of the ones before
    if (made.length > 1) while (frames[current].qr && frames[current + old] && frames[current + old].qr) old++;
    made.forEach(function (f, i) { if (i < old) keepState(f, frames[current + i]); });
    frames.splice.apply(frames, [current, old].concat(made));
    commit(); countText(grew ? 'the grid grew to ' + W + ' × ' + H : '');
  }
  function countText(more) {
    var p = qrPlan();
    if (!p) { note(more || ''); return; }
    if (!p.size) { note('Too long for a QR code', true); return; }
    var n = Math.max.apply(null, p.lines.map(Q.length));
    note(['QR ' + p.size + ' × ' + p.size + ': ' + n + ' of ' + Q.room(p.size, p.stamp) + ' characters', p.lines.length > 1 ? p.lines.length + ' codes, one frame each' : '', more].filter(Boolean).join(', '));
  }
  ui.text.setAttribute('aria-label', 'Text for a QR code or a word');
  ui.text.addEventListener('input', function () { countText(); });
  ui.logo.closest('label').title = 'QR only: the logo stands in the middle of the code'; ui.minPx.closest('label').title = 'QR only: as few pixels as the code allows';
  ui.logo.addEventListener('change', function () { renderPresets(); countText(); });
  ui.minPx.addEventListener('change', function () { countText(); });
  ui.qr.title = 'Every line becomes a code and a frame of its own'; ui.word.title = 'Writes the text into this frame';
  /* The poem button: the local LLM writes the lines and directs the movement (js/pixel-poet.js,
   * the series series/machine-poems, the same the hourly issues are made with). The lines land
   * in the text field, the sliders are set; on an empty picture the codes are painted at once.
   * All of it is one step back (Ctrl+Z), the field has its own. */
  var POEMS = 'machine-poems', told = [];
  function fill(text) {   // as if typed: the field keeps its own way back
    ui.text.focus(); ui.text.select();
    if (!document.execCommand('insertText', false, text)) { ui.text.value = text; ui.text.dispatchEvent(new Event('input', { bubbles: true })); }
  }
  function got(r) { if (!r.ok) throw new Error(r.url.split('/').pop() + ': HTTP ' + r.status); return r; }
  function askPoet() {
    if (ui.poet.disabled) return;
    var was = frames, home = 'series/' + POEMS + '/', series, seed = 1 + Math.floor(Math.random() * 9999);
    ui.poet.disabled = true; ui.poet.setAttribute('aria-busy', 'true'); note('The local LLM is writing …');
    Promise.all([script('js/pixel-poet.js', function () { return window.PixelPoet; }), fetch(home + 'series.json', { cache: 'no-store' }).then(got).then(function (r) { return r.json(); }),
      fetch(home + 'voice.md', { cache: 'no-store' }).then(got).then(function (r) { return r.text(); }),
      names.indexOf(POEMS) < 0 ? {} : getRecord(POEMS).catch(function () { return {}; })]).then(function (got4) {
      series = Object.assign({}, got4[1], { form: 'qr' });
      var recent = told.concat(got4[3].poem ? [got4[3].poem] : []).slice(0, series.remember || 8), left = (series.angles || []).filter(function (a) { return !recent.some(function (p) { return p.angle === a; }); });
      // lines as short as the series', also where the grid would hold more: they are verses
      var room = Math.min(Q.room(qrSize() || LOGO_MIN, stampOf()), window.PixelPoet.room(series, Q, sprite ? P.sheetFromSvg(sprite, { symbol: 'logo-small' }) : undefined));
      return window.PixelPoet.write({ voice: got4[2], series: series, room: room, recent: recent, seed: seed, P: P, angle: left[Math.floor(Math.random() * left.length)] }, function (system, prompt) {
        return fetch(API_BASE + '/sr/pipeline/step/llm.complete?' + new URLSearchParams({ system: system, temperature: series.temperature }), { method: 'POST', headers: { 'Content-Type': 'text/plain' }, body: prompt })
          .then(function (r) { return r.json().catch(function () { return {}; }).then(function (d) { if (!r.ok || !d.ok) throw new Error(typeof d.detail === 'string' ? d.detail : d.error || 'HTTP ' + r.status); return d.out; }); });
      });
    }).then(function (poem) {
      told.unshift(poem); fill(poem.lines.join('\n'));
      if (was !== frames && !shows().length) was = frames;
      if (was === frames) {   // another animation was opened meanwhile: it keeps its movement
        Object.assign(motion, window.PixelPoet.motion(poem.steps, seed, 'qr', P));
        if (!shows().length) { play = 'loop'; paintQr(); } else commit();
      }
      note(window.PixelPoet.describe(poem.steps) + (poem.why ? '. ' + poem.why : ''));
    }).catch(function (e) { note('No poem: ' + e.message, true); }).then(function () { ui.poet.disabled = false; ui.poet.removeAttribute('aria-busy'); });
  }
  if (ui.poet) { ui.poet.title = 'The local LLM writes a short poem and sets how it moves'; ui.poet.setAttribute('aria-label', 'Write a poem'); ui.poet.addEventListener('click', askPoet); }
  ui.qr.addEventListener('click', paintQr); ui.word.addEventListener('click', paintWord);

  // ---------------------------------------------------------------- messages
  var said = document.createElement('span'), noted = document.createElement('span');
  said.className = 'pixel-said typo-meta'; said.setAttribute('role', 'status'); ui.save.parentNode.insertBefore(said, ui.save);
  noted.className = 'pixel-said typo-meta'; noted.setAttribute('role', 'status'); ui.note.appendChild(noted);
  function tell(el, text, bad) { el.textContent = text || ''; el.title = text || ''; el.classList.toggle('is-bad', !!bad); }
  function say(text, bad) { tell(said, text, bad); }
  function note(text, bad) { tell(noted, text, bad); }

  // ---------------------------------------------------------------- saving
  function label(el, text) { if (!(asked && asked.el === el)) el.lastChild.textContent = text; }
  function renderSave() {
    var name = slug(ui.title.value), other = name && opened && name !== opened;
    label(ui.save, other ? 'Save as new' : opened && !isDirty() ? 'Saved' : 'Save');
    ui.save.disabled = !!opened && !isDirty();
    ui.remove.disabled = !opened;
  }
  function nameFirst() { if (slug(ui.title.value)) return true; ui.title.focus(); say('give it a name first', true); return false; }
  var failed = null;   // why the last save did not get through
  // resolves true when the UI holds what is on screen
  function save() {
    failed = null;
    if (!nameFirst()) return Promise.resolve(false);
    var d = record();
    if (!d.frames.length) { say('nothing painted yet', true); return Promise.resolve(false); }
    if (d.name !== opened && names.indexOf(d.name) >= 0 && !sure(ui.save, 'Replace ' + d.name + '?')) return Promise.resolve(false);
    ui.save.disabled = true; say('saving…');
    return fetch(API_BASE + '/pixel/' + encodeURIComponent(d.name), { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(d) })
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (a) { if (!r.ok) { var bad = new Error(a.error || (typeof a.detail === 'string' && a.detail) || 'HTTP ' + r.status); bad.status = r.status; throw bad; } }); })
      .then(function () {
        // the page may have gone on while it was saved: what was sent is saved, not what stands here now
        extra = JSON.parse(JSON.stringify(d)); delete extra.inks; opened = d.name; base = sameAs(d);
        ui.title.value = d.name; records[d.name] = d; if (names.indexOf(d.name) < 0) names = names.concat(d.name).sort();
        window.pixelPlayer.forget();   // what the UI loads from now on is the new one
        history.replaceState(null, '', location.pathname + location.search + '#' + d.name);
        say(''); renderLibrary(); renderSave(); keepDraft();
        return true;
      }).catch(function (e) { failed = e; say('not saved: ' + e.message, true); renderSave(); return false; });
  }
  ui.save.addEventListener('click', save);
  ui.title.addEventListener('input', function () { say(''); showKeys(); renderStrip(); drawPaper(); runPreview(); renderSave(); keepDraft(); });
  ui.title.addEventListener('keydown', function (e) { if (e.key === 'Enter') ui.title.blur(); });

  // Penpot is drawn from the saved record, never from this page: save first, then send only
  // the name to the local service that has the Penpot access (penpot-doctor-server.py)
  function doctor(path, body) {
    return fetch(DOCTOR + path, { method: body ? 'POST' : 'GET', headers: { 'Content-Type': 'application/json', 'X-Doctor': '1' }, body: body && JSON.stringify(body) })
      .catch(function () { throw new Error('the export service does not answer'); })
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (a) { if (!r.ok) { var bad = new Error(a.error || 'HTTP ' + r.status); bad.status = r.status; throw bad; } return a; }); });
  }
  // EXPORT means the same in every studio: into Penpot, and compiled into the UI (user 2026-12-29)
  ui.save.removeAttribute('title'); ui.penpot.lastChild.textContent = 'Export';
  ui.save.dataset.tooltip = 'Save keeps your animation here in the studio. Wherever the UI already plays it, it plays the new one.';
  ui.penpot.dataset.tooltip = 'Export saves it, draws it into Penpot as an icon and compiles. After that it can be used everywhere in the UI. If the compile fails, the UI stays as it was.';
  function stopped(p) { say('not live', true); p.what = opened || slug(ui.title.value); window.exportHelp.show(ui.penpot, p, send); }   // what happened and what to do now
  function send() {
    window.exportHelp.close(); ui.penpot.disabled = true;
    var id = '';
    return (opened && !isDirty() ? Promise.resolve(true) : save()).then(function (ok) {
      if (!ok) { if (failed) stopped({ step: 'save', status: failed.status || 0, text: failed.message }); return null; }
      say('drawing into Penpot…');
      return doctor('/api/draw', { name: opened }).then(function wait(job) {
        id = id || job.id;
        if (job.step === 'compile' && !job.done) say('in Penpot, compiling…');
        if (!job.done) return new Promise(function (go) { setTimeout(go, 700); }).then(function () { return doctor('/api/job/' + id); }).then(wait);
        if (job.code !== 0) { stopped({ step: job.step || 'draw', text: String(job.output || '').trim() }); return null; }
        say(job.step === 'compile' ? 'exported, live in the UI' : 'in Penpot; compile it in the plugin');   // the latter: a service started before it compiled
        return null;
      });
    }).catch(function (e) { stopped({ step: 'service', status: e.status || 0, started: !!id, text: e.message }); }).then(function () { ui.penpot.disabled = false; });
  }
  ui.penpot.addEventListener('click', function () {
    // every new name leaves components in the file: asked before, so none gets there by a slip
    if (nameFirst() && sure(ui.penpot, 'Really export?')) send();
  });
  // Deleting asks by its own label, like every step that throws something away. An icon of the
  // UI and a port play by their name: the question says so. The server keeps the file in pixel/.trash.
  function inUse(name) { return /^port-/.test(name) || sprite.indexOf('id="' + name + '"') >= 0; }
  ui.remove.addEventListener('click', function () {
    var name = opened;
    if (!name || !sure(ui.remove, inUse(name) ? 'In use. Are you sure?' : 'Are you sure?')) return;
    ui.remove.disabled = true; say('deleting…');
    fetch(API_BASE + '/pixel/' + encodeURIComponent(name), { method: 'DELETE' })
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (a) { if (!r.ok) throw new Error(a.error || (typeof a.detail === 'string' && a.detail) || 'HTTP ' + r.status); }); })
      .then(function () {
        names = names.filter(function (n) { return n !== name; }); delete records[name];
        window.pixelPlayer.forget();
        if (opened === name) openBlank();   // another card may have been opened meanwhile
        renderLibrary(); say(name + ' deleted');
      }).catch(function (e) { say('not deleted: ' + e.message, true); renderSave(); });
  });
  ui.create.addEventListener('click', function () { if (!isDirty() || sure(ui.create, 'Discard?')) openBlank(); });

  // ---------------------------------------------------------------- export: one SVG file that plays by itself
  function svgFile() {
    var list = shows(), used = inksUsed(), inks = [OUT].concat(used.slice(1)).map(hex);
    var glows = list.map(function (f) { return P.glowOf(f.t, motion); }), glow = Math.max.apply(null, glows.map(function (g) { return g[0]; })), glowSize = Math.max.apply(null, glows.map(function (g) { return g[1]; }));
    var sheets = list.map(function (f) {
      return P.sheetFromCells(W, H, Array.from(f.cells).filter(function (c) { return inside(c[0]); }).map(function (c) { var p = at(c[0]); return [p[0], p[1], Math.max(0, used.indexOf(c[1]))]; }), f.name);
    });
    var film = Object.assign({}, motion, { gridW: W, gridH: H, palette: (motion.palette || []).map(hex), times: list.map(function (f) { return f.t; }) });
    var out = { cell: 10, color: hex(OUT), bg: hex(bg) || undefined, inks: inks, glow: glow, glowSize: glowSize, glowColor: hex(motion.glowColor) || '', clip: !!motion.clip, pad: glow ? Math.ceil(glowSize * 4) : 0 };
    if (sheets.length < 2) return P.toSvg({ W: W, H: H, ghosts: [], rects: sheets[0].cells.map(function (c) { return { x: c.x, y: c.y, s: 1, a: 1, r: 0, c: c.c }; }) }, out);
    return P.toAnimatedSvg(play === 'random' ? P.randomLoop(sheets, film, Math.max(4, sheets.length)) : P.sequence(sheets, film, play !== 'once'), out);
  }
  ui.exportSvg.title = 'The animation as one SVG file, with this background; without a background it is transparent';
  ui.exportSvg.addEventListener('click', function () {
    if (!shows().length) { say('nothing painted yet', true); return; }
    var d = new Date(), two = function (n) { return String(n).padStart(2, '0'); }, a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([svgFile()], { type: 'image/svg+xml' }));
    a.download = (slug(ui.title.value) || 'animation') + '_' + String(d.getFullYear()).slice(2) + two(d.getMonth() + 1) + two(d.getDate()) + '-' + two(d.getHours()) + two(d.getMinutes()) + '.svg';
    a.click();
    setTimeout(function () { URL.revokeObjectURL(a.href); }, 10000);
  });

  // ---------------------------------------------------------------- everything on screen
  function render() {
    if (document.activeElement !== ui.gridW) ui.gridW.value = W;
    if (document.activeElement !== ui.gridH) ui.gridH.value = H;
    if (document.activeElement !== ui.seed) ui.seed.value = motion.seed;
    ui.snap.checked = !!motion.snap; ui.clip.checked = !!motion.clip;
    KNOBS.forEach(function (k) { window.inputSliderSet(k[0], motion[k[1]]); });
    choose(ui.loop, play); choose(ui.zoom, zoom); choose(ui.view, view);
    window.brandColorSet(ui.bg, bg);
    window.brandColorSet(ui.mix, (motion.palette || [])[0] || ''); window.brandColorSet(ui.glowColor, motion.glowColor || '');
    renderPresets(); renderPen(); choose(nibs, nib); renderSteps(); renderStrip(); renderFrameSettings(); drawPaper(); renderSave();
    $$('.card-pixel', cards).forEach(function (c) { c.classList.toggle('is-active', c.dataset.name === opened); });
    runPreview(); keepDraft();
  }
  document.addEventListener('keydown', function (e) {
    if (!(e.ctrlKey || e.metaKey) || e.key.toLowerCase() !== 'z' || /^(INPUT|TEXTAREA)$/.test(e.target.tagName) && e.target.type !== 'checkbox') return;
    e.preventDefault();
    if (e.shiftKey) redo(); else undo();
  });
  if ('ResizeObserver' in window) new ResizeObserver(function () { if (frames.length) drawPaper(); }).observe(ui.paper);
  window.addEventListener('hashchange', function () { var n = slug(location.hash.slice(1)); if (n && n !== opened && !isDirty()) openNamed(n); });

  function script(src, have) {
    return have() ? Promise.resolve() : new Promise(function (ok, no) { var s = document.createElement('script'); s.src = src; s.onload = ok; s.onerror = function () { no(new Error(src + ' did not load')); }; document.head.appendChild(s); });
  }
  Promise.all([script('js/pixel-motion.js', function () { return window.PixelMotion; }), script('js/pixel-qr.js', function () { return window.PixelQr; }),
    script('js/pixel-player.js', function () { return window.pixelPlayer; }), script('js/export-help.js', function () { return window.exportHelp; }),
    fetch('icons/icons.svg').then(function (r) { return r.text(); }).then(function (t) { sprite = t; }, function () { /* no sprite, no logo in the codes */ })]).then(function () {
    P = window.PixelMotion; Q = window.PixelQr;
    var wanted = slug(location.hash.slice(1)), draft = null;
    try { draft = JSON.parse(localStorage.getItem(DRAFT) || 'null'); } catch (e) { /* unreadable: start afresh */ }
    openBlank();
    if (draft && draft.at && (!wanted || wanted === draft.opened)) {
      try {
        extra = draft.extra || {}; restore(draft.at); delete extra.inks; opened = draft.opened || ''; base = draft.base || ''; ui.title.value = draft.title || '';
        pen = draft.pen || '#'; nib = draft.nib || 1; bg = draft.bg; zoom = draft.zoom || 0; past = [];
        if (opened) history.replaceState(null, '', location.pathname + location.search + '#' + opened);
        commit();
      } catch (e) { openBlank(); }
    } else if (wanted) openNamed(wanted);
    return listSaved();
  }).catch(function (e) { say(e.message, true); });

  window.pixelStudio = { record: record, svg: svgFile, open: openRecord };   // for a look from the console and for the tests
})();
