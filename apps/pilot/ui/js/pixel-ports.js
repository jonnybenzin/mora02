/* pixel-ports.js - the pixel ports on a real chain, live from the Pixel Studio.
 *
 * The port symbols of the chain (js/vocab-lab.js) as pixel animations port-<type>-<in|out>
 * (pixel/<name>.json), in two places:
 *   next/flows.html            Builder and Runner (js/screen-flows.js loads this file before the
 *                              chain): always, at SIZE px a painted pixel
 *   vocab-lab.html?ports=pixel the test window: a chain of its own, a slider for the size, and
 *                              what is painted in the studio shows at once
 * The lab without the address switch keeps the drawn symbols, and so does the builder when
 * the pictures cannot be read: nothing here takes effect before they are there.
 *
 * What a port shows is read from how it meets its neighbour (the event `lab-settled`):
 *   matching      a step is carried over a place where this port fits
 *   not-matching  a step is carried over a place where the types miss
 *   joined        the two are connected: the pictures lie on one another
 *   not-joined    the step lies there without a connection: the types miss, or it reads another
 *   fan           connected to steps further away; their list hangs on the pixel furthest right
 *   at rest       nothing to connect to
 * A picture that has no frame for a state stays at rest. An in port turns red, in whatever
 * state, while a step that cannot do without an input from the chain gets none.
 *
 * The studio (js/screen-pixel.js) in another window of the same browser sends the picture it
 * works on after every change (BroadcastChannel "pixel-studio"), saved or not; it counts here
 * until another one is opened there, then the file does again. */
window.pixelPorts = (function () {
  'use strict';
  var hosted = !!document.querySelector('.lab--hosted'), SIZE = 2;
  if (!hosted && new URLSearchParams(location.search).get('ports') !== 'pixel') return null;
  var root = document.documentElement, menu = document.querySelector('.lab-menu');
  var SHORT = { text: 'txt', image: 'img', 'image-many': 'ims', audio: 'aud', video: 'vid', any: 'any' };
  // px a painted pixel, 1 to 4: the slider in the panel below left, kept for the next visit; &size=3 in the address goes before it
  var KEPT = 'pixel-ports-size', asked = Number(new URLSearchParams(location.search).get('size')) || Number(localStorage.getItem(KEPT)) || 4;
  var CELL = hosted ? SIZE : Math.max(1, Math.min(4, Math.round(asked)));
  var GRID = 19;         // the rows of a port: what the joint is high
  var names = [], drafts = {}, live = '', last = null, files = {};
  if (!hosted) root.dataset.ports = 'pixel';   // hosted: once the pictures are there

  /* Two ports that are joined share one square (19 pixels), the gap between the two
     steps. Two steps that are not joined stand no closer than that; the joint only opens
     further where the lists of a fan need the room (space()). A step may hand its work to the
     next one and to a step further away as well, and a step may read both: then each of the
     two has its box with the letters, the line goes straight on from one to the other, and
     the branch leaves it nearer to the step it belongs to. The one without a fan shows the
     fan's picture without the branch (noBranch()); a bridge closes the line between the two. The out port is bright, the in port dim: in one colour the two
     would join to a plain block. A frame with a colour of its own goes before both. */
  var css = document.createElement('style');
  // written anew for every size: the lab reads --lab-joint as a plain number, a calc() would not do
  function rules() { css.textContent = [
    'html[data-ports=pixel] .lab { --lab-joint: ' + GRID * CELL + 'px; }',
    'html[data-ports=pixel] .pp-host.pp-host { width: auto; height: auto; overflow: visible; clip-path: none; transform: none; }',
    'html[data-ports=pixel] .pp-host > svg.ico, .pp-gone.pp-gone { display: none; }',
    // a step is an even number of pixels wide (evenWidth in vocab-lab.js): an odd picture gets one more beside it, or it stands on half pixels
    '.pp { flex: none; align-self: center; pointer-events: none;' + (GRID * CELL % 2 ? ' margin-right: 1px;' : '') + ' }',
    '.pp > svg { clip-path: var(--pp-cut, none); } .pp--in { position: relative; } .pp--in::before { content: ""; position: absolute; left: ' + (GRID - 1) / 2 * CELL + 'px; width: ' + CELL + 'px; top: var(--pp-bridge-top, 0); height: var(--pp-bridge, 0); background: currentColor; }',
    '.pp--out, .pp--in { color: var(--outline-vocab); transition: color var(--motion-base); }',
    '.pp--in.pp-missing { color: var(--color-red-60); }',
    // no picture for this type yet: the drawn symbol, in a box as high as the others
    'html[data-ports=pixel] .pp-old--out { margin-bottom: ' + Math.max(0, GRID * CELL - 25) + 'px; } html[data-ports=pixel] .pp-old--in { margin-top: ' + Math.max(0, GRID * CELL - 25) + 'px; }',
    'html[data-ports=pixel] .lab-chain > :not(:first-child) { transition: margin-top var(--motion-base); }',
    'html[data-ports=pixel] .lab-chain > .pp-apart.pp-apart:not(:first-child) { margin-top: var(--pp-m); }',
    'html[data-ports=pixel] .lab-chain > .pp-alone.pp-alone:not(:first-child) { margin-top: 8px; }'
  ].join('\n'); }
  rules();
  document.head.appendChild(css);

  function say(text) { if (menu) menu.textContent = text; }
  function rec(name) { return drafts[name] || files[name]; }
  function data(name) { return drafts[name] ? Promise.resolve(drafts[name]) : window.pixelPlayer.load(name); }
  function frameOf(d, state) {
    var STATES = window.PixelMotion.STATES, at = function (n) { return d.frames.findIndex(function (f) { return f.name === n; }); };
    var i = state === 'rest' ? -1 : at(state);
    if (i < 0) i = at('rest');
    if (i < 0) i = d.frames.findIndex(function (f) { return STATES.indexOf(f.name) < 1; });
    return Math.max(0, i);
  }

  // puts the animation on its element; `again` when the picture changed under it
  function mount(span) {
    var name = span.dataset.pp, turn = span.ppTurn = (span.ppTurn || 0) + 1;
    span.ppData = null;
    data(name).then(function (d) {
      if (span.ppTurn !== turn) return null;
      d = Object.assign({}, d, { fit: 'cell', cell: CELL });   // the size is set, not measured: the browser's zoom must not shrink it
      span.style.width = d.grid.W * CELL + 'px'; span.style.height = d.grid.H * CELL + 'px';
      return window.pixelPlayer.mount(span, d).then(function () {
        if (span.ppTurn !== turn) return;
        span.ppData = d;
        // a joint that was there already is shown, not played again (a step that opens is a new element)
        move(span, /joined|fan/.test(span.dataset.state));
      });
    }).catch(function (e) { console.warn('pixel ports:', name, e.message); });
  }
  function move(span, still) {
    if (!span.ppData) return;   // it is on its way; mount() asks for the state when it is there
    var i = frameOf(span.ppData, span.dataset.state);
    window.pixelPlayer[still ? 'show' : 'go'](span, i);
  }

  // the port of a step on one side, as a pixel picture; null where it has none
  function port(step, side, type) {
    var drawn = step.querySelector(':scope > .static-port-' + side), bare = drawn ? null : step.querySelector(':scope > svg.ico-port-' + side + '-any');
    var at = drawn || bare, home = drawn || step, span = at && home.querySelector(':scope > .pp--' + side);
    if (!at) return null;
    var fan = drawn && drawn.classList.contains('static-port-' + side + '--fan-' + side), hidden = at.classList.contains('is-hidden');
    var name = 'port-' + SHORT[type] + '-' + side, d = rec(name), has = !hidden && !!type && !!d;
    if (fan) { has = has && d.frames.some(function (f) { return f.name === 'fan'; }); hang(drawn, side, has ? d : null); }   // not painted yet: the drawn fan
    at.classList.toggle('pp-old--' + side, !has && !fan && !hidden);
    if (drawn) drawn.classList.toggle('pp-host', has); else bare.classList.toggle('pp-gone', has);
    if (!has) { if (span) { window.pixelPlayer.unmount(span); span.remove(); } return null; }
    if (!span) {
      span = document.createElement('span');
      span.className = 'pp pp--' + side; span.setAttribute('aria-hidden', 'true'); span.dataset.state = 'rest';
      if (drawn) drawn.appendChild(span); else bare.after(span);
    }
    if (span.dataset.pp !== name) {
      span.dataset.pp = name; span.ppNew = true;
      span.style.width = d.grid.W * CELL + 'px'; span.style.height = d.grid.H * CELL + 'px';   // its room at once, the picture follows
    }
    return span;
  }

  function isFan(step, side) { return !!step.querySelector(':scope > .static-port-' + side + '--fan-' + side); }
  // the first and the last painted row of a picture, and where its pixel furthest right is
  function painted(d, state, side) {
    var lo = d.grid.H, hi = -1, x = -1, y = 0;
    (d.frames[frameOf(d, state)].rows || []).forEach(function (row, v) {
      for (var u = 0; u < row.length; u++) {
        if (row[u] === '.' || row[u] === ' ') continue;
        lo = Math.min(lo, v); hi = Math.max(hi, v);
        if (u > x || (u === x && side === 'out')) { x = u; y = v; }   // of several the one furthest from the step: the box with the letters reaches as far as the branch
      }
    });
    return { lo: lo, hi: hi, x: x, y: y };
  }
  // the list of small steps beside the picture; the nearest one stands at that pixel's height
  var MINI = 19;
  function hang(port, side, d) {
    var list = port.querySelector(':scope > .fan-' + side + 's'), p = d && painted(d, 'fan', side);
    if (!list) return;
    list.style.left = p ? (p.x + 1) * CELL + 'px' : ''; list.style.top = p ? (p.y + 0.5) * CELL - MINI / 2 + 'px' : '';
  }
  // what a port takes of the joint, in px from the upper edge of its box: the picture, and its list
  function extent(step, side, type, state) {
    var fan = isFan(step, side), d = type && rec('port-' + SHORT[type] + '-' + side), high = GRID * CELL, e, p, c;
    if (fan && !(d && d.frames.some(function (f) { return f.name === 'fan'; }))) { e = { h: 25, top: 0, end: 25 }; c = side === 'in' ? 2.5 : 23.5; }   // the drawn fan
    else if (d) { p = painted(d, fan ? 'fan' : state, side); e = { h: high, top: p.lo * CELL, end: (p.hi + 1) * CELL }; c = (p.y + 0.5) * CELL; }
    else e = side === 'in' ? { h: Math.max(25, high), top: Math.max(25, high) - 25, end: Math.max(25, high) } : { h: Math.max(25, high), top: 0, end: 25 };
    if (fan) {
      var minis = step.querySelectorAll(':scope > .static-port-' + side + ' > .fan-' + side + 's > .vocab').length, tall = minis * MINI + Math.max(0, minis - 1) * 4;
      if (side === 'in') e.list = c + MINI / 2 - tall; else e.list = c - MINI / 2 + tall;   // its far end
    }
    return e;
  }
  // the picture of a fan cut to its box and its line: what lies right of the line and outside the box goes
  function noBranch(d, side) {
    var rows = d.frames[frameOf(d, 'fan')].rows.slice(), y = 0, x = (GRID + 1) / 2 * CELL + 'px', b;
    var count = function (row) { return row.replace(/[. ]/g, '').length; };
    if (side === 'in') rows.reverse();
    while (y < rows.length && count(rows[y]) !== 1) y++;
    b = (side === 'in' ? GRID - y : y) * CELL + 'px';
    return side === 'in' ? 'polygon(0 0, ' + x + ' 0, ' + x + ' ' + b + ', 100% ' + b + ', 100% 100%, 0 100%)'
      : 'polygon(0 0, 100% 0, 100% ' + b + ', ' + x + ' ' + b + ', ' + x + ' 100%, 0 100%)';
  }
  function space(up, low, direct) {   // from the box of the upper port to the box of the lower one
    var m = [GRID * CELL - up.h - low.h];   // never closer than two that are joined
    // not connected: where one of them has a fan, the height of the grid lies between its list (or its
    // picture) and the other step, or the list would seem to belong to the step it is closer to
    if (!direct) m.push(Math.max(up.end, up.list || 0) - up.h + (up.list != null || low.list != null ? GRID : 2) * CELL - Math.min(low.top, low.list != null ? low.list : low.top));
    // a list hangs beside the pictures: it keeps clear of the other step and of the other list
    if (up.list != null) m.push(up.list + 4 - up.h - low.top);
    if (low.list != null) m.push(up.end + 4 - up.h - low.list);
    // one list goes out, the other comes in: so far apart that they do not read as one
    if (up.list != null && low.list != null) m.push(up.list - up.h + GRID * CELL - low.list);
    return Math.round(Math.max.apply(null, m));
  }

  function meets(j, carried) {
    if (!j.rel) return 'rest';
    if (j.up === carried || j.down === carried) return j.rel === 'fit' ? 'matching' : 'not-matching';
    return (j.rel === 'fit' && j.reads) || j.field ? 'joined' : 'not-joined';
  }
  // the letters at an in port: what the step gets; ANY where it gets different things; its own type while it gets nothing
  function takesAs(s) { return !s.in || !s.gets.length ? s.in : s.gets.length > 1 ? 'any' : s.gets[0]; }
  function refresh(now) {
    last = now;
    var cuts = { in: new Map(), out: new Map() }, bridges = new Map(), out = new Map(), inn = new Map(), carried = now.carried, types = new Map(now.steps.map(function (s) { return [s.el, { el: s.el, out: s.out, in: takesAs(s), missing: s.missing }]; }));
    now.joints.forEach(function (j) {
      var state = meets(j, carried), held = j.up === carried || j.down === carried, c = j.down.classList;
      out.set(j.up, state); inn.set(j.down, state);
      var fan = isFan(j.up, 'out') || isFan(j.down, 'in'), open = !held && (fan || (!!j.rel && state !== 'joined'));
      c.toggle('pp-alone', !held && !fan && !j.rel);
      c.toggle('pp-apart', open);
      if (!open) return;
      var direct = state === 'joined', m;
      // what a side shows here: its state, or beside the other's fan its own box
      var show = function (el, side) {
        var d = rec('port-' + SHORT[types.get(el)[side]] + '-' + side);
        if (!direct || isFan(el, side) || !d || !d.frames.some(function (f) { return f.name === 'fan'; })) return state;
        cuts[side].set(el, noBranch(d, side)); (side === 'out' ? out : inn).set(el, 'fan');
        return 'fan';
      };
      var up = extent(j.up, 'out', types.get(j.up).out, show(j.up, 'out')), low = extent(j.down, 'in', types.get(j.down).in, show(j.down, 'in'));
      m = space(up, low, direct);
      j.down.style.setProperty('--pp-m', m + 'px');
      if (direct) { m += up.h - up.end + low.top; if (m > 0) bridges.set(j.down, [low.top - m, m]); }
    });
    types.forEach(function (s) {
      [['in', inn], ['out', out]].forEach(function (p) {
        var span = port(s.el, p[0], s[p[0]]), state = p[1].get(s.el) || 'rest';
        if (!span) return;
        if (p[0] === 'in') span.classList.toggle('pp-missing', !!s.missing);
        if (isFan(s.el, p[0])) state = 'fan';
        // cut the picture, not the box: the bridge hangs on the box and stands out of it
        span.style.setProperty('--pp-cut', cuts[p[0]].get(s.el) || 'none');
        if (p[0] === 'in') {
          var b = bridges.get(s.el) || [0, 0];
          span.style.setProperty('--pp-bridge-top', b[0] + 'px'); span.style.setProperty('--pp-bridge', b[1] + 'px');
        }
        var same = span.dataset.state === state;
        span.dataset.state = state;
        if (span.ppNew) { span.ppNew = false; mount(span); } else if (!same) move(span, false);
      });
    });
  }

  function again(name) { document.querySelectorAll('.pp').forEach(function (s) { if (s.dataset.pp === name) mount(s); }); }
  function listen() {
    if (!('BroadcastChannel' in window)) { say('This browser has no live link; saved ports show after a reload.'); return; }
    var link = new BroadcastChannel('pixel-studio');
    link.onmessage = function (e) {
      var d = e.data && e.data.record; if (!d) return;
      if (live && live !== d.name) {   // the studio went on to another one: here the file counts again
        var old = live; live = ''; delete drafts[old]; window.pixelPlayer.forget(old);
        window.pixelPlayer.load(old).then(function (f) { files[old] = f; if (last) refresh(last); again(old); }, function () { /* never saved: gone with the draft */ delete files[old]; if (last) refresh(last); });
      }
      if (!/^port-/.test(d.name) || !d.frames.length) { say('Pixel ports. In the studio: ' + d.name + ', no port.'); return; }
      drafts[d.name] = d; live = d.name; say('Live from the Pixel Studio: ' + d.name);
      if (last) refresh(last);
      again(d.name);
    };
    link.postMessage({ hello: true });   // a studio that is open already sends what it has
  }

  /* A chain to test with, of the vocabulary as it is: words, a picture made of them, a picture
     made of that (both joined), a step that wants words where a picture comes (not joined), and
     two more on pictures, the last one reading the step before the last (a fan at both ends). */
  function testChain() {
    var ops = Object.values(window.vocabLab.ops()).filter(function (o) { return !o.gate; });
    var find = function (from, to) { return ops.filter(function (o) { return (o.consumes === 'none' ? '' : o.input_type) === from && o.output_type === to && o.consumes !== 'many'; })[0]; };
    var steps = [find('', 'text'), find('text', 'image'), find('image', 'image'), find('text', 'image'), find('image', 'image'), find('image', 'image')].filter(Boolean);
    window.vocabLab.load({ steps: steps.map(function (o, i) { var e = {}; e[o.name] = Object.assign({ id: 'test-' + (i + 1) }, i === 5 ? { in: 'test-4' } : {}); return e; }) });
  }

  /* The size at a slider. The lab's own sliders for the joint and for drawing back do nothing
     to these ports (the joint is as high as a port, a miss is its own picture): they go. */
  function sizeSlider() {
    var tools = document.querySelector('.lab-tools'), joint = tools && tools.querySelector('[data-lab=joint]'), repel = tools && tools.querySelector('[data-lab=repel]');
    if (!joint) return;
    var row = document.createElement('label'), dial = document.createElement('input'), out = document.createElement('output');
    dial.type = 'range'; dial.min = 1; dial.max = 4; dial.step = 1; dial.value = CELL; dial.dataset.lab = 'port-size'; out.textContent = CELL;
    row.append('port size ', dial, out, ' x');
    joint.closest('label').before(row);
    [joint, repel].forEach(function (e) { if (e) e.closest('label').style.display = 'none'; });
    dial.addEventListener('input', function () {
      CELL = Number(dial.value); out.textContent = CELL; localStorage.setItem(KEPT, CELL);
      rules(); if (last) refresh(last);
      document.querySelectorAll('.pp').forEach(mount);
    });
  }

  function until(ok, then) { if (ok()) then(); else setTimeout(function () { until(ok, then); }, 50); }
  // resolves when the ports are pictures, or when it is clear that they stay as drawn
  var ready = new Promise(function (done) { document.addEventListener('lab-ready', function () {
    setTimeout(done, 5000);
    until(function () { return window.pixelPlayer; }, function () {
      // loading one picture fetches nothing of the motor; mounting one does, and the states are the motor's
      var bench = document.createElement('span');
      window.pixelPlayer.index().then(function (ix) {
        names = ((ix && ix.animations) || []).filter(function (n) { return /^port-/.test(n); });
        return Promise.all(names.map(function (n) { return window.pixelPlayer.load(n).then(function (d) { files[n] = d; }, function () { /* the drawn symbol stands there */ }); }));
      }).then(function () {
        if (hosted && !files['port-txt-in']) throw new Error('the pictures could not be read');
        return window.pixelPlayer.mount(bench, 'port-txt-in');
      }).then(function () {
        window.pixelPlayer.unmount(bench);
        document.addEventListener('lab-settled', function (e) { refresh(e.detail); });
        if (hosted) { root.dataset.ports = 'pixel'; window.vocabLab.settle(); done(); return; }
        say('Pixel ports. Open the Pixel Studio in a second window: what you paint shows here at once.');
        sizeSlider(); testChain(); listen(); done();
      }).catch(function (e) { console.warn('pixel ports: the ports stay as drawn,', e.message); done(); });
    });
  }, { once: true }); });
  return { ready: ready };
})();
