/* Motion studio: see motion-lab.html.
 *
 * A setting is a step on a ladder of eleven base values, never a value of its own.
 * What the studio holds is only what differs from today's UI:
 *   over[target][state][kind] = { on, amount, size, ms, ease }   (each key optional)
 *   own[target] = true | false                                   (does a form leave its family)
 *   global[name] = value                                         (counts for every component, see GLOBAL)
 *   base[token] = ms                                             (a base duration, against the library's)
 * target is a family ("trigger") or one of its forms ("trigger.iconbox"). A form takes the
 * family's settings; with own it keeps those kinds that were set on the form itself.
 *
 * As long as a form has no difference the canvas shows the compiled CSS untouched. With one,
 * cssOf() writes the rules the compiler would have to write. */
(function () {
  'use strict';
  var $ = function (id) { return document.getElementById(id); };
  var DRAFT = 'motion-lab', API = API_BASE + '/motion';

  /* ── the ladders ──────────────────────────────────────────────────────── */
  var MS = [0, 60, 120, 180, 240, 300, 400, 500, 700, 1000, 1600];
  var SCALE = [0.85, 0.9, 0.95, 0.98, 0.99, 1, 1.01, 1.02, 1.05, 1.1, 1.15];
  var SHARE = [0, 10, 20, 30, 40, 50, 60, 70, 80, 90, 100];
  var SIZE = [0, 2, 4, 6, 9, 12, 16, 20, 28, 40, 56];
  var EASE = { live: ['today', [0.25, 0.1, 0.25, 1]], linear: ['linear', [0, 0, 1, 1]], 'in': ['in', [0.4, 0, 1, 1]], out: ['out', [0, 0, 0.2, 1]],
    inout: ['in-out', [0.4, 0, 0.2, 1]], spring: ['spring', [0.34, 1.56, 0.64, 1]] };
  function bend(e) { return e === 'live' ? 'ease' : 'cubic-bezier(' + EASE[e][1].join(',') + ')'; }

  /* ── what a component can do ── */
  var KINDS = {
    scale: { name: 'Scale', dials: { amount: ['Size', SCALE, ''] } },
    opacity: { name: 'Opacity', dials: { amount: ['Opacity', SHARE, '%'] } },
    color: { name: 'Color', dials: {} },
    glow: { name: 'Glow', dials: { amount: ['Strength', SHARE, '%'], size: ['Glow size', SIZE, 'px'] } },
    // how far these go is drawn; only how long and how is set
    position: { name: 'Position', dials: {}, timed: true }, rotation: { name: 'Rotation', dials: {}, timed: true }, size: { name: 'Size', dials: {}, timed: true },
    width: { name: 'Width', dials: {}, timed: true },
    mark: { name: 'Mark', dials: {}, timed: true }, show: { name: 'Appear', dials: {}, timed: true },
    pulse: { name: 'Pulse', dials: { amount: ['Fades to', SHARE, '%'] }, timed: true }
  };
  /* A family: root = the element that has the states, states in the order they are shown.
   *   sel     what a state looks like in the markup, where it is not the usual one (USUAL)
   *   timed   the state the timed kinds lead to; `default` is their way back
   *   unit    what a form is shown in when the gallery has no row for it
   *   scale, glow   the part inside that carries it; without: the root itself
   *   loose   nothing stands behind it: its glow follows the shape, not a box
   *   act     how Play brings the state about: 'click' and back, 'next' one of a row, 'type', else a class
   *   once    the timed kind has no way back: it only ever runs to the chosen one
   *   what    the word for what a timed kind moves */
  var CLICKED = ['default', 'hover', 'active', 'selected'], LOOK = ['scale', 'color', 'opacity', 'glow'];
  var USUAL = { 'default': [''], hover: [':hover:not(.is-settled)', '.is-hover'], active: [':active', '.is-active'], selected: ['.is-selected', '[aria-selected=true]', '[aria-current=page]'], open: ['.is-open'], drag: ['.is-dragging'] };
  var FAMILY = {
    trigger: { states: ['default', 'hover', 'active'], kinds: LOOK, forms: [] },
    'select-switch': { root: '.select-switch-option', unit: '.select-switch', states: CLICKED, sel: { selected: ['[aria-checked=true]'] }, kinds: LOOK.concat('position'), timed: 'selected', act: 'next', what: { position: 'label' }, once: true, lit: 6 },
    'select-check-option': { states: CLICKED, sel: { selected: [':has(input:checked)'] }, kinds: LOOK.concat('mark'), timed: 'selected', act: 'click', hit: 'input', scale: '.box', glow: '.box', what: { mark: 'tick' } },
    'select-radio-option': { states: CLICKED, sel: { selected: [':has(input:checked)'] }, kinds: LOOK.concat('mark'), timed: 'selected', act: 'next', hit: 'input', scale: '.box', glow: '.box', what: { mark: 'dot' } },
    'select-chip-row': { root: '.select-chip', states: CLICKED, sel: { selected: ['[aria-pressed=true]'] }, kinds: LOOK.concat('mark'), timed: 'selected', act: 'click', what: { mark: 'cross' } },
    'select-chip-step': { states: CLICKED, sel: { selected: ['[aria-pressed=true]'] }, kinds: LOOK, act: 'click' },
    'select-pulldown': { states: ['default', 'hover', 'active', 'open'], kinds: LOOK.concat('rotation', 'show'), timed: 'open', act: 'click', hit: '.field', scale: '.field', glow: '.field', what: { rotation: 'arrow', show: 'menu' }, menu: '.menu-slot > .menu' },
    'select-pulldown-icon': { states: ['default', 'open'], kinds: ['rotation', 'show'], timed: 'open', act: 'click', hit: '.field', what: { rotation: 'arrow', show: 'menu' }, menu: '.menu' },
    toggle: { states: CLICKED, sel: { selected: [':has(input:checked)'] }, kinds: LOOK.concat('position'), timed: 'selected', act: 'click', hit: 'input', glow: '.track', what: { position: 'knob' } },
    input: { states: ['default', 'hover', 'filled'], sel: { filled: [':has(.input-field:focus)', ':has(.input-field:not(:placeholder-shown))'] }, kinds: LOOK.concat('position'), timed: 'filled', act: 'type', what: { position: 'label' } },
    'input-title': { states: ['default', 'hover'], kinds: ['color', 'opacity'] },
    'input-drop': { states: ['default', 'hover', 'active'], kinds: LOOK },
    'input-slider': { states: ['default', 'hover'], kinds: LOOK, glow: '.track' },
    'input-slider-labeled': { states: ['default', 'hover'], kinds: LOOK, glow: '.track' },
    'card-tile': { states: CLICKED, kinds: LOOK }, 'card-media': { states: CLICKED, kinds: LOOK }, 'card-teaser': { states: CLICKED, kinds: LOOK },
    'card-mini': { states: ['default', 'hover', 'active'], kinds: LOOK },
    'card-pixel': { states: CLICKED, sel: { active: [':active'], selected: ['.is-active'] }, cls: { selected: 'is-active' }, kinds: LOOK, loose: true },
    'list-row': { unit: '.list', states: ['default', 'hover', 'drag'], kinds: LOOK, grown: { drag: 'scale-list-row-dragging' } },
    'nav-menu': { states: CLICKED, kinds: LOOK, loose: true }, 'nav-text': { states: CLICKED, kinds: LOOK, loose: true }, 'nav-breadcrumb': { states: CLICKED, kinds: LOOK, loose: true },
    'nav-link': { states: ['default', 'hover', 'active'], kinds: LOOK, loose: true },
    'view-tabs': { root: '.view-tab', unit: '.view-tabs', states: CLICKED, kinds: LOOK.concat('position'), timed: 'selected', act: 'next', loose: true, once: true, what: { position: 'line below' } },
    'view-expander': { states: ['default', 'hover', 'open'], kinds: ['color', 'opacity', 'size', 'rotation'], timed: 'open', act: 'click', hit: '.header', what: { size: 'content', rotation: 'arrow' } },
    'chat-user': { states: ['default', 'hover'], kinds: ['color', 'show'], timed: 'hover', what: { show: 'icons' } },
    'chat-answer': { states: ['default', 'hover'], kinds: ['color', 'show'], timed: 'hover', what: { show: 'icons' } },
    'color-swatch': { states: CLICKED, kinds: LOOK },
    'setting-row': { states: CLICKED, kinds: LOOK }
  };
  /* Scenes: what moves as a whole and by a script. The canvas holds the working thing itself
     (js/base.js, js/vocab-lab.js), not a copy of its motion.
     at     state -> kind -> [today's ms, ease, what it is called, the easing it has today]
     says   the line under the states;  css(state, kind, time, ease) writes what the kind sets
     play   brings the state about and returns what takes it back;  hold  how long it is watched */
  var SPRINGS = 'cubic-bezier(.3, 1.6, .5, 1)';
  function steps(d) { return Array.prototype.slice.call(d.querySelectorAll('.lab-chain > .vocab, .lab-chain > .gate')); }
  function tap(d, e) {   // the chain listens to the pointer, not to a click
    var b = e.getBoundingClientRect(), o = { bubbles: true, cancelable: true, button: 0, pointerId: 1, clientX: b.left + b.width / 2, clientY: b.top + b.height / 2 }, P = d.defaultView.PointerEvent;
    e.dispatchEvent(new P('pointerdown', o)); e.dispatchEvent(new P('pointerup', o));
  }
  function fold(d) {   // the first step that has a large face: open it, or close it
    var big = d.querySelector('.lab-chain > .vocab--large > .panel > .header'); if (big) { big.click(); return; }
    var e = steps(d).filter(function (x) { return x.dataset.op !== 'gate'; })[0]; if (e) tap(d, e.querySelector('.name') || e);
  }
  function around(go) { return function (d) { go(d); return function () { go(d); }; }; }   // goes and comes back: it ends as it stood
  function closeAll(d) { var big = d.querySelectorAll('.lab-chain > * > .panel > .header'); big.forEach(function (h) { h.click(); }); return big.length; }
  function calm(d, then) {   // what carries or runs starts from a flow that is closed
    if (!closeAll(d)) return then(d);
    var back = null, t = setTimeout(function () { back = then(d); }, Math.max(now('vocab', 'closed', 'size').ms, now('vocab', 'closed', 'width').ms) / rate() + 400);
    return function () { clearTimeout(t); if (back) back(); };
  }
  function carry(d) {   // the first step is taken below the second and let go a little beside its place
    var list = steps(d); if (list.length < 2) return null;
    var a = list[0].getBoundingClientRect(), b = list[1].getBoundingClientRect(), P = d.defaultView.PointerEvent, x = a.left + a.width / 2, y = a.top + a.height / 2, n = 0;
    var ev = function (type, on, X, Y) { on.dispatchEvent(new P(type, { bubbles: true, cancelable: true, button: 0, buttons: 1, pointerId: 1, clientX: X, clientY: Y })); };
    var path = function (i) { return [x + 70 * Math.sin(Math.PI * Math.min(i, 9) / 12), y + (b.bottom - y + 10) * i / 12]; };
    ev('pointerdown', list[0].querySelector('.name') || list[0], x, y);
    var go = setInterval(function () { var p = path(++n); if (n <= 12) ev('pointermove', d, p[0], p[1]); else { clearInterval(go); ev('pointerup', d, p[0], path(12)[1]); } }, 40);
    return function () { if (n <= 12) { clearInterval(go); ev('pointerup', d, x, y); n = 13; } };
  }
  function runs(d) {
    var key = function (v) { var k = d.querySelector('.lab-head [data-value=' + v + ']'); if (k) k.click(); }; key('builder'); key('runner'); return function () { key('builder'); closeAll(d); };   // the gate has opened by itself
  }
  function shy(d) {
    var ports = Array.prototype.filter.call(d.querySelectorAll('.lab-chain > * > [class*=port-in], .lab-chain > * > [class*=port-out]'), function (e) { return !e.classList.contains('lab-shy'); });
    ports.forEach(function (e) { e.classList.add('lab-shy'); }); return function () { ports.forEach(function (e) { e.classList.remove('lab-shy'); }); };
  }
  var PORTS = '#m .lab-chain [class*=static-port],#m .lab-chain .gate > [class*=ico-port]';
  FAMILY.sidebar = { scene: 'menu', states: ['open', 'closed'], at: { open: { width: ['motion-sidebar-width', 'live'] }, closed: { width: ['motion-sidebar-width', 'live'] } },
    says: { open: 'The menu gets wide.', closed: 'The menu folds to its icons.' },
    css: function (s, k, t, e) { return '#m .sidebar' + (s === 'closed' ? '.sidebar--collapsed' : ':not(.sidebar--collapsed)') + '{transition:width ' + t + ' ' + e + '}'; },
    play: around(function (d) { d.querySelector('.sidebar > .collapse .trigger').click(); }) };
  FAMILY['sidebar-vocab'] = { scene: 'chain', states: ['open', 'closed'], at: { open: { width: ['motion-base', 'live'] }, closed: { width: ['motion-base', 'live'] } },
    says: { open: 'The list of vocabs opens, the flow makes room.', closed: 'The list of vocabs folds to its icon.' },
    css: function (s, k, t, e) { var on = '.lab[data-vocabs=' + s + ']:not(.is-resizing) '; return '#m ' + on + '.lab-vocabs{transition:width ' + t + ' ' + e + '}#m ' + on + '.lab-canvas,#m ' + on + '.lab-head{transition:padding-right ' + t + ' ' + e + '}'; },
    play: around(function (d) { var l = d.querySelector('.lab'); l.dataset.vocabs = l.dataset.vocabs === 'open' ? 'closed' : 'open'; }) };
  FAMILY.vocab = { scene: 'chain', states: ['open', 'closed', 'ports', 'drop', 'run'],
    at: { open: { size: [300, 'live', 'height'], width: [140, 'live'] }, closed: { size: [300, 'live', 'height'], width: [140, 'live'] },
      ports: { position: [280, 'spring', 'ports', SPRINGS] }, drop: { position: ['motion-base', 'live', 'glides into its place'] }, run: { color: ['motion-base', 'live'] } },
    says: { open: 'From medium to large.', closed: 'From large to medium.', ports: 'Two ports that do not fit draw back into their vocab.', drop: 'A vocab is let go in the flow, and the others make room.', run: 'The flow runs: the vocabs change their colour.' },
    hold: { ports: 500, drop: 1500, run: 5600 },
    css: function (s, k, t, e) {
      if (s === 'open' || s === 'closed') { var n = 'vocab-' + (s === 'open' ? 'open' : 'close') + (k === 'size' ? '-height' : '-width'); return ':root{--motion-' + n + ':' + t + ';--curve-' + n + ':' + e + '}'; }
      if (s === 'ports') return PORTS + '{transition:color var(--motion-base),transform ' + t + ' ' + e + ',clip-path ' + t + ' ' + e + '}';
      if (s === 'drop') return ':root{--motion-vocab-drop:' + t + ';--curve-vocab-drop:' + e + '}#m .lab-slot{transition:height ' + t + ' ' + e + '}';
      return '#m .lab-chain :is(.vocab,.gate) :is(.body,.panel,.name,.static-dot),#m .lab-chain .vocab > [class*=static-port] > .ico{transition:' + ['color', 'background-color', 'outline-color', 'box-shadow'].map(function (p) { return p + ' ' + t + ' ' + e; }).join(',') + '}';
    },
    play: function (d) {
      return at.state === 'ports' ? shy(d) : at.state === 'drop' ? calm(d, carry) : at.state === 'run' ? calm(d, runs) : around(fold)(d);
    } };
  /* The gate stands in the same flow and moves as a vocab does, until it gets values of its own. */
  var VOCAB = FAMILY.vocab, only = function (o, keys) { var x = {}; keys.forEach(function (k) { x[k] = o[k]; }); return x; };
  FAMILY.gate = { scene: 'chain', follows: 'vocab', states: ['open', 'closed'], at: only(VOCAB.at, ['open', 'closed']), says: { open: 'From medium to large. As a vocab, until you set something here.', closed: 'From large to medium. As a vocab, until you set something here.' },
    css: function (s, k, t, e) { return VOCAB.css(s, k, t, e).replace(/-vocab-/g, '-gate-'); },
    play: around(function (d) { var big = d.querySelector('.lab-chain > .gate--large > .panel > .header'), g = d.querySelector('.lab-chain > .gate'); if (big) big.click(); else if (g) tap(d, g.querySelector('.name') || g); }) };

  /* ── scenes on a page: the shell as it is drawn, run by js/base.js (and js/phone.js) ── */
  function icons(d, name) { return d.querySelector('.iconsright > .trigger[aria-label=' + name + '], .iconsright > .notify .trigger[aria-label=' + name + ']'); }
  var turn = 0;
  // open and closing look the same to CSS but for the size: a panel that closes is told to be as small as its icon
  FAMILY.panel = { scene: 'page', group: 'OPEN', forms: ['bucket', 'inbox', 'feedback'], states: ['open', 'closed'],
    at: { open: { size: ['motion-base', 'live'] }, closed: { size: ['motion-base', 'live'] } }, says: { open: 'The panel grows out of its icon.', closed: 'The panel goes back into its icon.' },
    css: function (s, k, t, e, v) { return '#m .iconsright > .panel-holder' + (s === 'closed' ? '[style*="width: 40px"]' : ':not([style*="width: 40px"])') + ':has(> .sidebar-' + v + ')' + '{transition:width ' + t + ' ' + e + ',height ' + t + ' ' + e + '!important}'; },
    play: function (d) { var w = d.defaultView, t = icons(d, form(at.target) || this.forms[turn++ % 3]); if (t) t.click(); return function () { w.iconPanels.closeAll(); }; } };
  FAMILY.drawer = { scene: 'page', group: 'OPEN', states: ['open', 'closed'], at: { open: { width: ['motion-base', 'live'] }, closed: { width: ['motion-base', 'live'] } },
    says: { open: 'The drawer at the right edge opens (agent builder).', closed: 'The drawer folds to its icon.' },
    css: function (s, k, t, e) { return 'body#m[data-drawer=' + s + '] .edge-drawer{transition:width ' + t + ' ' + e + '}body#m[data-drawer=' + s + '] .content{transition:padding-right ' + t + ' ' + e + '}'; },
    ready: function (w) { var el = w.document.importNode(gallery.querySelector('.sidebar-vocab:not(.sidebar-vocab--closed)'), true); w.drawer = w.edgeDrawer(el, { min: '.vocab' }); w.drawer.close(); },
    play: function (d) { var x = d.defaultView.drawer; if (!x) return null; if (x.isOpen()) { x.close(); return x.open; } x.open(); return x.close; } };
  FAMILY.page = { scene: 'page', states: ['open'], at: { open: { show: ['motion-page-fade', 'live', '', 'ease-out'] } }, says: { open: 'Another page or view comes in.' },
    css: function (s, k, t, e) { return ':root{--motion-page-fade:' + t + '!important;--curve-page-fade:' + e + '}'; },
    play: function (d) { d.defaultView.pageFade(d.querySelector('.page > .main .content')); return null; } };
  FAMILY['overlay-asset'] = { scene: 'page', follows: 'page', states: ['open'], at: FAMILY.page.at, says: { open: 'An asset opens over the page. As the page, until you set something here.' },
    css: function (s, k, t, e) { return '#m > .overlay-asset{position:fixed;inset:0;z-index:50;width:auto;height:auto;animation:page-fade ' + t + ' ' + e + '!important}'; },
    play: function (d) { var o = d.importNode(gallery.querySelector('.overlay-asset:not(.overlay-asset--text)'), true); d.body.appendChild(o); return function () { o.remove(); }; } };
  FAMILY['phone-page'] = { scene: 'phone', group: 'OPEN', states: ['open', 'closed'], at: { open: { position: [220, 'out', '', 'ease-out'] }, closed: { position: [220, 'out', '', 'ease-out'] } },
    says: { open: 'On a phone the menu or a panel pushes the page aside.', closed: 'On a phone the page comes back.' },
    css: function (s, k, t, e) { var on = 'html.is-phone' + (s === 'open' ? '[data-side]' : ':not([data-side])'); return on + '{--phone-move:' + t + '}' + on + ' body#m > .page{transition:translate ' + t + ' ' + e + '!important}'; },
    play: around(function (d) { var b = d.querySelector('.phone-left'); if (b) b.click(); }) };

  /* ── scenes of a few parts ── */
  function span(s, k) { var c = now(at.target, s, k); return { duration: (c.on && !still(k) ? c.asIs ? c.real : c.ms : 0) / rate(), easing: c.asIs && c.bent ? c.bent : bend(c.ease) }; }
  function one(sel) { var e = gallery.querySelector(sel); return e ? e.outerHTML : ''; }
  FAMILY['agent-card'] = { scene: 'parts', group: 'OPEN', states: ['open', 'closed'], at: { open: { size: ['motion-base', 'out', 'height', 'ease-out'] }, closed: { size: ['motion-base', 'out', 'height', 'ease-out'] } },
    says: { open: 'A small card unfolds to what it does.', closed: 'It folds again.' }, css: function () { return ''; },   // moved by a script, as js/screen-agents.js does it
    html: function () { var c = one('.card-mini--medium:not(.is-hover):not(.is-active)'); return '<div class="set tall" style="flex-direction:column;width:200px">' + c + c + c + '</div>'; },
    play: around(function (d) {
      var old = d.querySelector('.card-mini'), h = old.offsetHeight, opens = old.classList.contains('card-mini--medium'), el = d.importNode(gallery.querySelector(opens ? '.card-mini--large' : '.card-mini--medium:not(.is-hover):not(.is-active)'), true);
      old.replaceWith(el); var to = el.offsetHeight, extra = opens ? [] : Array.prototype.slice.call(old.children, el.children.length);
      var time = span(opens ? 'open' : 'closed', 'size'); extra.forEach(function (n) { el.appendChild(n); });
      el.animate([{ height: h + 'px', overflow: 'hidden' }, { height: to + 'px', overflow: 'hidden' }], time).onfinish = function () { extra.forEach(function (n) { n.remove(); }); };
    }) };
  FAMILY['chat-command'] = { scene: 'parts', group: 'OPEN', states: ['open', 'closed'], at: { open: { size: ['motion-view-expander-content', 'inout', 'height'] }, closed: { size: ['motion-view-expander-content', 'inout', 'height'] } },
    says: { open: 'A command in the chat opens.', closed: 'A command in the chat folds to its title.' }, css: function () { return ''; },   // as js/screen-chat.js does it
    html: function () { return '<div class="set tall wide">' + one('.vocab--command[data-command="image.upscale"][data-face="default"]') + '</div>'; },
    play: around(function (d) {
      var el = d.querySelector('.vocab--command'), panel = el.querySelector('.panel'), from = panel.offsetHeight, shuts = !el.classList.contains('is-collapsed');
      el.classList.toggle('is-collapsed', shuts); var to = panel.offsetHeight; el.classList.remove('is-collapsed');
      panel.animate([{ height: from + 'px', overflow: 'hidden' }, { height: to + 'px', overflow: 'hidden' }], span(shuts ? 'closed' : 'open', 'size')).onfinish = function () { el.classList.toggle('is-collapsed', shuts); };
    }) };
  FAMILY['card-columns'] = { scene: 'parts', group: 'MOVE', states: ['move'], at: { move: { position: ['motion-base', 'live'] } }, says: { move: 'The window changes its width: the cards glide into other columns.' },
    css: function (s, k, t, e) { return ':root{--motion-masonry-glide:' + t + ';--curve-masonry-glide:' + e + '}'; },
    html: function () { var c = ['.card-tile', '.card-teaser', '.card-tile', '.card-mini--large', '.card-tile', '.card-mini--medium', '.card-teaser'].map(function (x) { return one(x); }).join(''); return '<div class="masonry" style="display:flex;column-gap:16px;width:640px;max-width:100%;margin:0 auto;justify-content:center;align-items:flex-start"><div class="column" style="display:flex;flex-direction:column;row-gap:16px;width:180px;flex:none">' + c + '</div></div>'; },
    play: around(function (d) { var m = d.querySelector('.masonry'); m.style.width = m.style.width === '640px' ? '400px' : '640px'; }) };
  FAMILY.list = { scene: 'parts', states: ['move'], at: { move: { position: ['motion-list-reorder', 'live'] } }, says: { move: 'A row is carried, the others make room.' }, hold: { move: 1300 },
    css: function (s, k, t, e) { return ':root{--motion-list-reorder:' + t + ' ' + e + '!important}'; },
    html: function () { var row = gallery.querySelector('.list-row .ico-drag:not(.is-hidden)').closest('.list-row').cloneNode(true), h = ''; ['is-hover', 'is-dragging'].forEach(function (c) { row.classList.remove(c); }); ['First', 'Second', 'Third', 'Fourth'].forEach(function (n) { var x = row.cloneNode(true), t = x.querySelector('.title'); if (t) t.textContent = n; h += x.outerHTML; }); return '<div class="set wide"><div class="list" style="width:100%">' + h + '</div></div>'; },
    play: function (d) {
      var carryRow = function (down) {
        var all = d.querySelectorAll('.list > .list-row'), row = all[down ? 0 : 2], grip = row.querySelector('.ico-drag'), b = grip.getBoundingClientRect(), far = all[1].getBoundingClientRect().top - all[0].getBoundingClientRect().top, n = 0, P = d.defaultView.PointerEvent;
        var ev = function (type, on, y) { on.dispatchEvent(new P(type, { bubbles: true, cancelable: true, button: 0, buttons: 1, pointerId: 1, clientX: b.left + 5, clientY: b.top + b.height / 2 + y })); };
        ev('pointerdown', grip, 0);
        var go = setInterval(function () { n++; if (n <= 14) ev('pointermove', d, (down ? 1 : -1) * 2.1 * far * n / 14); else { clearInterval(go); ev('pointerup', d, 0); } }, 45);
        return function () { if (n <= 14) { clearInterval(go); n = 15; ev('pointerup', d, 0); } };
      }, stopIt = carryRow(true); return function () { stopIt(); carryRow(false); };
    } };
  FAMILY['input-source'] = { scene: 'parts', states: ['turn', 'open', 'closed'], at: { turn: { position: ['motion-input-source-menu', 'live', 'menu'] }, open: { size: ['motion-input-source-cut', 'live', 'text'] }, closed: { size: ['motion-input-source-cut', 'live', 'text'] } },
    says: { turn: 'The menu of sources is turned with the wheel or the arrows.', open: 'SEE ALL: a long text opens.', closed: 'SEE LESS: it is cut again.' }, hold: { turn: 1500 },
    css: function (s, k, t, e) { return s === 'turn' ? '#m .input-source > .menu{transition:opacity ' + t + ' ' + e + ',transform ' + t + ' ' + e + '}' : '#m .input-source' + (s === 'open' ? '.is-all' : ':not(.is-all)') + ' > .body{transition:max-height ' + t + ' ' + e + '}'; },
    html: function () { return '<div class="set wide" style="align-items:stretch">' + one('.input-source:not(.is-media):not(.is-step)') + '</div>'; },
    ready: function (w) { var f = w.document.querySelector('.input-source'); w.inputSourceSet(f, 'custom', 'custom', new Array(9).join('A long text that says exactly how the picture should look, what stands in it and in which light. ')); },
    play: function (d) {
      var press = function (s) { var e = d.querySelector('.input-source > .body > ' + s); if (e) e.click(); };
      if (at.state !== 'turn') return around(function () { press(d.querySelector('.input-source').classList.contains('is-all') ? '.less' : '.all'); })(d);
      press('.select-chip-step'); var n = 0, key = function (k) { d.dispatchEvent(new d.defaultView.KeyboardEvent('keydown', { key: k, bubbles: true, cancelable: true })); };
      var go = setInterval(function () { key(n++ < 3 ? 'ArrowDown' : 'ArrowUp'); if (n > 5) clearInterval(go); }, Math.max(260, now(at.target, 'turn', 'position').ms / rate()));
      return function () { clearInterval(go); key('Escape'); };
    } };
  FAMILY['view-tooltip'] = { scene: 'parts', states: ['open', 'closed'], at: { open: { show: ['motion-view-tooltip-show', 'live'] }, closed: { show: ['motion-view-tooltip-show', 'live'] } },
    says: { open: 'The tooltip comes.', closed: 'The tooltip goes.' },
    css: function (s, k, t, e) { return '.view-tooltip' + (s === 'open' ? '.is-visible' : ':not(.is-visible)') + '{transition:' + ['opacity', 'transform', 'visibility'].map(function (p) { return p + ' ' + t + ' ' + e; }).join(',') + '!important}'; },
    html: function () { return '<div class="set"><button type="button" class="prim-reset trigger typo-btn" data-tooltip="This is what it does.">Trigger</button></div>'; },
    play: function (d) { var b = d.querySelector('[data-tooltip]'), M = d.defaultView.MouseEvent, ev = function (n) { b.dispatchEvent(new M(n, { bubbles: true, relatedTarget: d.body })); }; ev('mouseover'); return function () { ev('mouseout'); }; } };
  FAMILY['asset-swipe'] = { scene: 'parts', group: 'MOVE', states: ['next', 'back'], at: { next: { position: [300, 'out', '', 'ease-out'] }, back: { position: [160, 'out', '', 'ease-out'] } },
    says: { next: 'A swipe on a phone: the asset leaves, its neighbour comes in.', back: 'Not swiped far enough: the asset springs back.' }, css: function () { return ''; },   // as js/asset-view.js does it
    html: function () { return '<div class="swipe" style="width:300px;height:300px;overflow:hidden;display:flex;outline:2px solid var(--outline-control-default)"><div class="media" style="flex:1;display:grid;place-items:center;background:var(--surface-control-active);color:var(--ink-primary)"><span class="typo-h1">1</span></div></div>'; },
    play: function (d) {
      var m = d.querySelector('.media'), n = m.firstChild, t = span(at.state, 'position'), go = function (a, b, share) { return m.animate([{ translate: a + 'px 0' }, { translate: b + 'px 0' }], { duration: t.duration * share, easing: t.easing, fill: 'none' }); };
      n.textContent = '1'; if (at.state === 'back') { go(-60, 0, 1); return null; }
      go(-60, -300, 0.4).onfinish = function () { n.textContent = '2'; go(300, 0, 0.6); }; return function () { n.textContent = '1'; };
    } };
  FAMILY['phone-new-step'] = { scene: 'parts', phone: true, group: 'LOOP', states: ['new'], at: { 'new': { color: [1600, 'out', 'line around it', 'ease-out'] } }, says: { 'new': 'On a phone a step that was just added lights up once.' },
    css: function (s, k, t, e) { return '#m .phone-new > .body{animation-duration:' + t + ';animation-timing-function:' + e + '}'; },
    html: function () { return '<div class="set">' + one('.vocab--medium:not([class*=is-])') + '</div>'; },
    play: function (d) { var v = d.querySelector('.vocab'); v.classList.remove('phone-new'); void v.offsetWidth; v.classList.add('phone-new'); return function () { v.classList.remove('phone-new'); }; } };
  function none() { return null; }   // it runs by itself
  function dotAt(s) { return { pulse: ['motion-static-dot-' + s + '|motion-static-dot-pulse', 'inout', '', 'ease-in-out', 'alpha-static-dot-' + s + '|alpha-static-dot-pulse'] }; }
  FAMILY['static-dot'] = { scene: 'parts', states: ['pulse', 'busy', 'waiting'], at: { pulse: dotAt('pulse'), busy: dotAt('busy'), waiting: dotAt('waiting') }, like: { busy: 'pulse', waiting: 'pulse' }, hold: { pulse: 2000, busy: 2000, waiting: 2000 },
    says: { pulse: 'Something new is there, as in the bucket or the inbox: the dot breathes.', busy: 'A vocab runs: the dot blinks. As pulse, until you set something here.', waiting: 'A gate asks and waits for you. As pulse, until you set something here.' },
    dials: { amount: ['Surface fades to', SHARE, '%', '100 %: the surface stays as it is.'], glow: ['Glow fades to', SHARE, '%', '100 %: the glow stays as it is.'] },
    // surface and glow go down each to its own share, in the same beat; the dot's colours are read off it (ready)
    morse: true,
    css: function (s, k, t, e, v, low, glow, signs) {
      if (signs && t !== '0ms') {   // lit by the signs: a short one is one beat, a long one three; one beat between them, three for a pause, seven at the end
        var on = '{background-color:var(--dot-surface);box-shadow:var(--dot-lit)}', off = '{background-color:color-mix(in srgb,var(--dot-surface) ' + low + '%,transparent);box-shadow:var(--dot-glow)}', beat = 0, keys = [[0, off]];
        signs.split('').forEach(function (c) { if (c === ' ') { beat += 2; return; } var long = c === '-' ? 3 : 1; keys.push([beat, off], [beat + 0.25, on], [beat + long, on], [beat + long + 0.25, off]); beat += long + 1; });
        beat += 6; keys.push([beat, off]);
        return '@keyframes dot-' + s + '{' + keys.map(function (x) { return plain(x[0] / beat * 100) + '%' + x[1]; }).join('') + '}#m .static-dot.is-' + s + '{--dot-share:' + glow + '%;animation:dot-' + s + ' ' + Math.round(parseFloat(t) * beat) + 'ms ' + e + ' infinite}';
      }
      return '@keyframes dot-' + s + '{to{background-color:color-mix(in srgb,var(--dot-surface) ' + low + '%,transparent);box-shadow:var(--dot-glow)}}' +
        '#m .static-dot.is-' + s + '{--dot-share:' + glow + '%;animation:' + (t === '0ms' ? 'none' : 'dot-' + s + ' ' + t + ' ' + e + ' infinite alternate') + '}';
    },
    ready: function (w) {
      w.document.querySelectorAll('.static-dot').forEach(function (d) {
        var c = w.getComputedStyle(d); d.style.setProperty('--dot-surface', c.backgroundColor); d.style.setProperty('--dot-lit', c.boxShadow); if (c.boxShadow === 'none') return;
        d.style.setProperty('--dot-glow', c.boxShadow.split(/,(?![^(]*\))/).map(function (x) { return x.replace(/[a-z]+\([^)]*\)/, function (col) { return 'color-mix(in srgb, ' + col + ' var(--dot-share), transparent)'; }); }).join(','));
      });
    },
    html: function () {   // both beside each other: how they differ is what is set here
      var d = document.createElement('div'); d.innerHTML = one('.notify') + one('.vocab--medium.is-busy') + one('.gate--medium.is-busy');
      var b = d.querySelector('.vocab .static-dot'); if (b) b.classList.add('is-busy'); b = d.querySelector('.gate .static-dot'); if (b) b.classList.add('is-waiting');
      return '<div class="set" style="width:320px"><span class="what typo-meta">pulse</span>' + d.children[0].outerHTML + '</div><div class="set" style="width:320px"><span class="what typo-meta">busy</span>' + d.children[1].outerHTML + '</div><div class="set" style="width:320px"><span class="what typo-meta">waiting</span>' + d.children[2].outerHTML + '</div>'; }, play: none };
  FAMILY['trigger-busy'] = { scene: 'parts', group: 'LOOP', states: ['pulse'], at: { pulse: { pulse: [1200, 'inout', '', 'ease-in-out', 35] } }, says: { pulse: 'The trigger was pressed and its work still runs (pixel studio).' }, hold: { pulse: 2400 },
    css: function (s, k, t, e, v, low) { return '@keyframes busy{to{opacity:' + low / 100 + '}}#m .trigger[aria-busy]{animation:' + (t === '0ms' ? 'none' : 'busy ' + t + ' ' + e + ' infinite alternate') + '}'; },
    html: function () { return '<div class="set"><button type="button" class="prim-reset trigger tone-blue typo-btn" aria-busy="true">Paint QR</button></div>'; }, play: none };
  // moved by a script of the UI: it asks for these names
  function named(f) { return function (s, k, t, e) { return ':root{--motion-' + f + '-' + s + ':' + t + ';--curve-' + f + '-' + s + ':' + e + '}'; }; }
  ['agent-card', 'chat-command', 'asset-swipe'].forEach(function (f) { FAMILY[f].live = named(f); });
  FAMILY['overlay-asset'].live = function (s, k, t, e) { return '#m > .overlay-asset{animation:page-fade ' + t + ' ' + e + '!important}'; };
  FAMILY['phone-new-step'].live = function (s, k, t, e) { return ':root{--motion-phone-new-step:' + t + '}' + this.css(s, k, t, e); };
  /* what counts for every component */
  var GLOBAL = {
    glowColorsOnly: { name: 'Glow colors only', on: true, say: 'Black, gray and white never glow.' },
    speed: { name: 'Speed', on: 1, ladder: [0.5, 0.6, 0.7, 0.8, 0.9, 1, 1.1, 1.25, 1.5, 1.75, 2], unit: 'x', say: 'All motion together. 2 x is twice as fast.' },
    reduceMotion: { name: 'Reduce motion', on: false, say: 'Nothing moves, grows or turns. Colours, opacity and glow still fade.' }
  };
  function rate() { return at.speed * globally('speed'); }   // the slow motion above the canvas, and the UI's own speed
  function plain(n) { return Math.round(n * 1000) / 1000; }
  var MOVING = ['scale', 'position', 'rotation', 'size', 'width'];
  function still(kind) { return MOVING.indexOf(kind) >= 0 && globally('reduceMotion'); }
  // 'a|b': b counts as long as the library has no a
  function real(v) { return typeof v === 'string' ? v.split('|').reduce(function (a, n) { return a == null ? token(n) : a; }, null) : v; }
  function globally(k) { return k in sheet.global ? sheet.global[k] : GLOBAL[k].on; }
  function kindsAt(F, s) { return F.scene ? Object.keys(F.at[s]) : F.kinds; }
  Object.keys(FAMILY).forEach(function (f) { var F = FAMILY[f]; F.forms = F.forms || []; if (F.scene) return; if (f !== 'trigger') { F.root = F.root || '.' + f; F.generic = true; } });

  /* ── what moves in code only: no component of the library, or not by a token ── */
  var CODE = [
    ['pixel studio: pair joins', 'MOVE', 'set for each pair in the Pixel Studio', 'css/screen-pixel.css']
  ];
  var DRAWN = { 'static-loader': 'A pixel animation: how it moves is set in the Pixel Studio, under loader.', 'pixel studio: pair joins': 'A port and its counterpart: how they join is set in the Pixel Studio, with Duration.' };
  var ALSO = {   // what a component does beside its states
    OPEN: ['select-pulldown', 'select-pulldown-icon', 'view-expander', 'view-tooltip', 'input-source', 'sidebar', 'sidebar-vocab', 'page', 'vocab', 'gate', 'overlay-asset', 'chat-answer', 'chat-user'],
    MOVE: ['view-tabs', 'toggle', 'list', 'list-row', 'input-source', 'sidebar-vocab', 'vocab', 'select-switch', 'input', 'input-title', 'input-slider', 'input-slider-labeled'],
    LOOP: ['static-dot', 'static-loader']
  };
  // parts that have motion of their own but no headline in the gallery
  var PARTS = ['list-row', 'chat-user'];
  Object.keys(FAMILY).forEach(function (f) { var g = FAMILY[f].group; if (g) { PARTS.push(f); ALSO[g].push(f); } });
  var INSIDE = ['sidebar-bucket', 'sidebar-inbox', 'sidebar-feedback'];   // the three are the forms of `panel`
  // the tokens are named by the bare type, the gallery by the row that carries it
  var TYPE = { 'select-check-option': 'select-check', 'select-radio-option': 'select-radio', 'select-chip-row': 'select-chip', 'select-chip-step': 'select-chip', 'select-pulldown-icon': 'select-pulldown' };
  var BOTH = { 'view-tabs': 'view-tab' };   // the row and what stands in it, two types in the library

  var tokens = {}, items = [], gallery = null, tagged = null, sheets = [];
  var at = { target: 'trigger', state: 'hover', filter: 'ALL', find: '', open: { trigger: true }, ground: 'page', speed: 1, loop: false };
  var sheet = { over: {}, own: {}, global: {}, base: {} }, saved = '', reach = true, timers = [], beat = 0, undo = null;

  /* ── today's values ───────────────────────────────────────────────────── */
  function source(name) { var n = 0; while (tokens[name] && tokens[name].ref && n++ < 9) name = tokens[name].ref; return name; }
  function token(name) { name = source(name); if (name in sheet.base) return sheet.base[name]; return typeof tokens[name] === 'number' ? tokens[name] : null; }
  function parse(css) {
    css.replace(/^\s*--([\w-]+):\s*(?:var\(--([\w-]+)\)|(-?[\d.]+)(?:ms)?);/gm, function (_, name, ref, n) { if (!(name in tokens)) tokens[name] = ref ? { ref: ref } : Number(n); });
  }
  function family(t) { return t.split('.')[0]; }
  function form(t) { return t.split('.')[1] || ''; }
  // the library may give a form its own scale (scale.trigger.icon.hover)
  function drawnApart(t) { return !!form(t) && ('scale-' + t.replace('.', '-') + '-hover') in tokens; }
  function near(ladder, v) { return ladder.reduce(function (a, b) { return Math.abs(b - v) < Math.abs(a - v) ? b : a; }); }
  function today(t, state, kind) {
    var F0 = FAMILY[family(t)];
    if (F0.scene) {
      // a state may do as another one does, until it is set itself or the library knows it
      if (F0.like && F0.like[state] && !(F0.at[state][kind][0].split('|')[0] in tokens)) return now(t, F0.like[state], kind);
      var x = F0.at[state][kind], v0 = real(x[0]), o = { on: true, ms: near(MS, v0), ease: x[1], asIs: MS.indexOf(v0) < 0 || !!x[3], real: v0, bent: x[3] };
      if (F0.follows && (set(F0.follows, state, kind) || !F0.at[state][kind])) { var g = now(F0.follows, state, kind); return g; }
      if (x.length > 4) { var low = typeof x[4] === 'string' ? plain(real(x[4]) * 100) : x[4]; o.amount = near(SHARE, low); if (o.amount !== low) o.exact = low; if (F0.dials) o.glow = o.amount; if (F0.morse) o.pattern = ''; }   // today surface and glow fade as one
      return o;
    }
    if (F0.generic) return asCompiled(family(t), state, kind);
    var f = family(t), ms = function (a) { var v = token('motion-' + f + '-' + a); return v == null ? 0 : v; };
    if (kind === 'color') return { on: true, ms: near(MS, ms('background')), ease: 'live', asIs: true, parts: { color: ms('color'), background: ms('background'), outline: ms('outline') } };
    if (kind === 'scale') {
      var v = state === 'default' ? 1 : token('scale-' + (drawnApart(t) ? t.replace('.', '-') : f) + '-' + state);
      return { on: state === 'default' || (v != null && v !== 1), amount: v == null || v === 1 ? (state === 'default' ? 1 : state === 'hover' ? 1.05 : 0.95) : near(SCALE, v), ms: near(MS, ms('scale')), ease: 'live' };
    }
    if (kind === 'opacity') return { on: state === 'default', amount: state === 'default' ? 100 : 80, ms: 300, ease: 'live' };
    return { on: state === 'default', amount: state === 'default' ? 0 : 100, size: 12, ms: state === 'active' ? 0 : 300, ease: 'live' };
  }
  function asCompiled(f, state, kind) {
    var F = FAMILY[f], had = facts(f)[kind + (state === 'selected' || state === 'open' ? '+' : '')] || facts(f)[kind], times = had ? Object.keys(had).map(function (k) { return had[k]; }) : [], most = Math.max.apply(null, times);
    var rest = state === 'default', o = { on: times.length > 0, ms: times.length ? near(MS, most) : 300, ease: 'live' };
    if (kind === 'color' || KINDS[kind].timed) {
      if (kind === 'color' && times.some(function (v) { return v !== most; })) { o.asIs = true; o.parts = had; }
      else if (times.length && MS.indexOf(most) < 0) { o.asIs = true; o.real = most; }
      return o;
    }
    var grown = F.grown && F.grown[state] && token(F.grown[state]);
    if (kind === 'scale') return { on: rest || !!grown, amount: rest ? 1 : grown ? near(SCALE, grown) : state === 'active' ? 0.95 : 1.05, ms: times.length ? o.ms : 120, ease: 'live' };
    if (kind === 'opacity') return { on: rest, amount: rest ? 100 : 80, ms: 300, ease: 'live' };
    var lit = state === 'selected' && F.lit;
    return { on: rest || !!lit, amount: rest ? 0 : 100, size: lit || 12, ms: state === 'active' ? 0 : 300, ease: 'live' };
  }
  function isOwn(t) { return t in sheet.own ? sheet.own[t] : drawnApart(t); }
  function set(t, state, kind) { return ((sheet.over[t] || {})[state] || {})[kind]; }
  function from(t, state, kind) {   // whose setting counts: the form's or the family's
    return form(t) && isOwn(t) && (set(t, state, kind) || (kind === 'scale' && drawnApart(t))) ? t : family(t);
  }
  function now(t, state, kind) {
    var src = from(t, state, kind), base = today(src, state, kind), o = set(src, state, kind) || {};
    // a kind that is set on a form for the first time starts from the family's
    for (var k in o) { base[k] = o[k]; if (k === 'ms' || k === 'ease') base.asIs = false; if (k === 'amount') delete base.exact; }
    return base;
  }
  function change(t, state, kind, key, v) {
    if (form(t) && !isOwn(t)) return;
    var had = now(t, state, kind), src = from(t, state, kind);
    var o = (((sheet.over[t] = sheet.over[t] || {})[state] = sheet.over[t][state] || {}));
    if (!o[kind]) { o[kind] = {}; if (src !== t) Object.keys(had).forEach(function (k) { if (['asIs', 'parts', 'real', 'bent', 'exact'].indexOf(k) < 0) o[kind][k] = had[k]; }); }
    o[kind][key] = v;
    var base = today(t, state, kind);   // back on today's value is no change (three durations at once are never one step)
    if (!form(t) && !(base.asIs && key === 'ms') && !(base.exact != null && key === 'amount') && base[key] === v) delete o[kind][key];
    if (!Object.keys(o[kind]).length) delete o[kind];
  }

  /* ── the rules of one form ────────────────────────────────────────────── */
  function differs(t) {
    var f = family(t), F = FAMILY[f], mine = isOwn(t);
    if (form(t) && mine !== drawnApart(t)) return true;
    return F.states.some(function (s) { return kindsAt(F, s).some(function (k) { return set(f, s, k) || (mine && set(t, s, k)); }); });
  }
  function cssOf(t) {
    var f = family(t), F = FAMILY[f], v = form(t), out = '', loose = v === 'icon', ms = function (n) { return Math.round(n / rate()) + 'ms'; };
    var me = 'body .' + f + (v && v !== 'default' ? '.' + f + '--' + v : F.forms.filter(function (x) { return x !== 'default'; }).map(function (x) { return ':not(.' + f + '--' + x + ')'; }).join(''));
    // what no state of this form has is not written at all: neither the look nor its transition
    var ever = function (k, none) { return F.states.some(function (s) { var x = now(t, s, k); return x.on && x.amount !== none; }); }, dims = ever('opacity', 100), glows = ever('glow', 0);
    F.states.forEach(function (s) {
      var c = {}, move = [], ico = [], look = '', icoLook = '';
      F.kinds.forEach(function (k) { c[k] = now(t, s, k); });
      var say = function (k, prop, list, time) { var x = c[k]; list.push(prop + ' ' + ms(x.on && !still(k) ? (time == null ? x.ms : time) : 0) + ' ' + bend(x.ease)); };
      var col = function (a) { return c.color.asIs ? token('motion-' + f + '-' + a) || 0 : null; };
      say('color', 'color', move, col('color')); say('color', 'background-color', move, col('background'));
      ['outline-width', 'outline-color', 'outline-offset'].forEach(function (p) { say('color', p, move, col('outline')); });
      say('color', 'color', ico, col('color'));
      say('scale', 'transform', move); if (dims) say('opacity', 'opacity', move); if (glows) say('glow', loose ? 'filter' : 'box-shadow', loose ? ico : move);
      if (s !== 'default') look += 'transform:' + (c.scale.on && c.scale.amount !== 1 ? 'scale(' + c.scale.amount + ')' : 'none') + ';';
      // a state in which a kind is off stays as the resting state is
      var o = s !== 'default' && !c.opacity.on ? now(t, 'default', 'opacity') : c.opacity, g = s !== 'default' && !c.glow.on ? now(t, 'default', 'glow') : c.glow;
      if (dims) look += 'opacity:' + o.amount / 100 + ';';
      var light = 'color-mix(in srgb, var(--glow-' + s + ', transparent) ' + g.amount + '%, transparent)';
      if (glows && loose) icoLook += 'filter:drop-shadow(0 0 ' + g.size / 2 + 'px ' + light + ');'; else if (glows) look += 'box-shadow:0 0 ' + g.size + 'px 3px ' + light + ';';
      var write = function (sel) { return sel + '{' + look + 'transition:' + move.join(',') + '}' + sel + ' > .ico{' + icoLook + 'transition:' + ico.join(',') + '}'; };
      var on = me + ':not(:disabled)';
      if (s === 'default') out += write(on);
      else if (s === 'hover') out += write(on + '.is-hover') + '@media(hover:hover){' + write(on + ':hover:not(.is-settled)') + '}';
      else out += write(on + '.is-active') + write(on + ':active:active');   // twice: stronger than the hover rule
    });
    return out;
  }

  /* ── the other families: read from the compiled CSS, not written down here ── */
  var RULES = [];   // [selector, transition] in the order of the cascade
  var ASPECT = { color: 'color', background: 'color', outline: 'color', shadow: 'color', radius: 'color', lamp: 'color', afterglow: 'color', scale: 'scale', mark: 'mark', knob: 'position', highlighter: 'position',
    label: 'position', chevron: 'rotation', content: 'size', cut: 'size', width: 'size', show: 'show', menu: 'show' };
  var COLOURS = ['color', 'background-color', 'outline-color', 'outline-width', 'outline-offset', 'border-color', 'fill'];
  function pieces(text) { return text ? text.split(/,(?![^(]*\))/).map(function (p) {   // "color var(--motion-x-color)" -> prop, what follows, kind
    p = p.trim(); var i = p.indexOf(' '), prop = p.slice(0, i), rest = p.slice(i + 1).trim(), m = /var\(--(motion-[\w-]+)\)/.exec(rest), last = m && m[1].split('-').pop(), lit = /^([\d.]+)s/.exec(rest);
    return { prop: prop, rest: rest, aspect: m ? last : prop, ms: m ? token(m[1]) : lit ? lit[1] * 1000 : 0, kind: m ? ASPECT[last] : /color|background|shadow|outline|fill/.test(prop) ? 'color' : null, lit: !m && lit ? lit[1] * 1000 : null };
  }) : []; }
  function moves(el) { var t = ''; RULES.forEach(function (r) { try { if (el.matches(r[0])) t = r[1]; } catch (e) { /* a selector this document cannot ask */ } }); return t; }
  function inside(root, F) {   // the root and its own parts; what is a component of its own keeps its motion
    return [root].concat(Array.prototype.filter.call(root.querySelectorAll('*'), function (e) { return !e.closest('use, option') && !(e.closest('.trigger, .static-badge, .toggle, .select-switch, .input-value, .menu') && root.contains(e.closest('.trigger, .static-badge, .toggle, .select-switch, .input-value, .menu')) && e.closest('.trigger, .static-badge, .toggle, .select-switch, .input-value, .menu') !== root); }));
  }
  function sign(e, root) { var s = []; for (var n = e; n; n = n === root ? null : n.parentElement) s.push(n.tagName + '.' + Array.prototype.filter.call(n.classList, function (c) { return !/^(is-|typo-|tone-|prim-)/.test(c); }).join('.')); return s.join('<'); }
  // where a part stands, said by classes: what holds outside the canvas, where nothing is numbered
  function path(e, root) {
    var s = ''; for (var n = e; n !== root; n = n.parentElement) { var c = Array.prototype.filter.call(n.classList, function (x) { return !/^(is-|typo-|tone-|prim-)/.test(x); }); s = ' > ' + (c.length ? '.' + c.join('.') : n.tagName.toLowerCase()) + s; } return s;
  }
  function stands(root, F, state) { return ways(F, state).some(function (w) { return w && root.matches(w); }); }
  function ways(F, state) { return (F.sel && F.sel[state]) || USUAL[state]; }
  var known = {};
  function facts(f) {   // {kind: {aspect: ms}}; with "+" what counts while it is selected or open
    if (known[f]) return known[f];
    var F = FAMILY[f], out = known[f] = {}, late = F.states.indexOf('open') >= 0 ? 'open' : 'selected';
    Array.prototype.slice.call(gallery.querySelectorAll(F.root), 0, 60).forEach(function (root) {
      var plus = F.states.indexOf(late) >= 0 && stands(root, F, late) ? '+' : '';
      inside(root, F).forEach(function (e) { pieces(moves(e)).forEach(function (p) { if (!p.kind || !p.ms) return; (out[p.kind + plus] = out[p.kind + plus] || {})[p.aspect] = p.ms; }); });
    });
    if (f === 'select-switch') out.position = out['position+'] = { label: token('motion-select-switch-label') };   // a keyframe, not a transition
    if (f === 'view-tabs') out.position = out['position+'] = { line: token('motion-view-tabs-highlighter') };        // stands beside the tabs, not in them
    return out;
  }
  function moved(t, state, kind) { var o = set(from(t, state, kind), state, kind); return !!o; }
  function tag(d, F) {   // every part of a family on the canvas gets a number per place, so a rule can name it
    var seen = {}, list = [];
    d.querySelectorAll(F.root).forEach(function (root) {
      root.dataset.r = formOf(root, F); var plus = ['selected', 'open'].some(function (s) { return F.states.indexOf(s) >= 0 && stands(root, F, s); });
      inside(root, F).forEach(function (e) {
        var k = root.dataset.r + '|' + sign(e, root), n = seen[k]; if (n == null) { n = seen[k] = list.length; list.push({ form: root.dataset.r, root: e === root, rest: '', late: '' }); }
        var p = list[n]; e.dataset.m = n; p.path = p.path || path(e, root); p[plus ? 'late' : 'rest'] = moves(e); if (F.scale && e.matches(F.scale)) p.scale = true; if (F.glow && e.matches(F.glow)) p.glow = true;
      });
    });
    list.forEach(function (p) { p.rest = p.rest || p.late; p.late = p.late || p.rest; if (p.root) { p.opacity = true; if (!F.scale) p.scale = true; if (!F.glow) p.glow = true; } });
    return list;
  }
  /* A glow has the colour of the surface it goes out from, in that state (user 2026-12-29): a
     black key glows black, which on a dark page is as good as none. What has no surface (an
     icon, a menu entry) glows in the colour of its mark. Read from the live element: it is
     put into each state for a moment, with every motion off. */
  function force(root, F, s) {
    var late = F.states.filter(function (x) { return x === 'selected' || x === 'open'; })[0], on = s === late, i = root.querySelector('input[type=checkbox], input[type=radio]');
    [root].concat(Array.prototype.slice.call(root.querySelectorAll('.select-check, .select-radio'))).forEach(function (e) { e.classList.toggle('is-hover', s === 'hover'); e.classList.toggle('is-active', s === 'active'); });
    root.classList.toggle('is-dragging', s === 'drag');
    if (!late) return;
    if (i) i.checked = on;
    else if (root.hasAttribute('aria-checked')) root.setAttribute('aria-checked', String(on));
    else if (root.hasAttribute('aria-pressed')) root.setAttribute('aria-pressed', String(on));
    else { if (root.hasAttribute('aria-selected')) root.setAttribute('aria-selected', String(on)); if (!on) root.removeAttribute('aria-current'); root.classList.toggle((F.cls && F.cls[late]) || 'is-' + late, on); }
  }
  function hued(c) {   // is it a colour, or black, gray, white
    var n = (c.match(/-?[\d.]+/g) || []).map(Number); if (/^okl/.test(c)) return /^oklch/.test(c) ? n[1] > 0.03 : Math.hypot(n[1], n[2]) > 0.03;
    if (/^color/.test(c)) n = n.slice(0, 3).map(function (v) { return v * 255; });
    return Math.max(n[0], n[1], n[2]) - Math.min(n[0], n[1], n[2]) > 16;
  }
  function surfaces(d, F) {
    var still = d.createElement('style'), clear = /^(transparent|rgba\(.*, 0\))$/, ticks = Array.prototype.map.call(d.querySelectorAll('input'), function (i) { return [i, i.checked]; });
    still.textContent = '*{transition:none!important;animation:none!important}'; d.head.appendChild(still); d.getElementById('rules').textContent = '';
    d.querySelectorAll(F.root || '.set > .trigger').forEach(function (root) {
      var was = root.cloneNode(false), inner = Array.prototype.map.call(root.querySelectorAll('.select-check, .select-radio'), function (e) { return [e, e.className]; }), found = {};
      F.states.forEach(function (s) {
        force(root, F, s);
        var part = (F.glow && root.querySelector(F.glow)) || root, c = getComputedStyle(part).backgroundColor;
        if (clear.test(c)) c = F.loose || root.matches('.trigger--icon') ? getComputedStyle(root.querySelector('.ico, .label') || root).color : 'transparent';
        found[s] = globally('glowColorsOnly') && !hued(c) ? 'transparent' : c;
      });
      ['class', 'aria-checked', 'aria-pressed', 'aria-selected', 'aria-current'].forEach(function (a) { if (was.hasAttribute(a)) root.setAttribute(a, was.getAttribute(a)); else root.removeAttribute(a); });
      inner.forEach(function (x) { x[0].className = x[1]; });
      F.states.forEach(function (s) { root.style.setProperty('--glow-' + s, found[s]); });
    });
    ticks.forEach(function (t) { t[0].checked = t[1]; });
    void d.body.offsetWidth; still.remove();
  }
  function formOf(root, F) { var base = F.root.slice(1) + '--', c = Array.prototype.filter.call(root.classList, function (x) { return x.indexOf(base) === 0; })[0]; return c ? c.slice(base.length) : 'default'; }
  var ALIVE = ':where(:not(:disabled,.is-disabled,[aria-disabled=true],:has(input:disabled)))';
  function formed(F, v) {   // the root in one of its forms, by class
    return F.root + (v === 'default' ? F.forms.filter(function (x) { return x !== 'default'; }).map(function (x) { return ':not(' + F.root + '--' + x + ')'; }).join('') : F.root + '--' + v);
  }
  function rulesOf(t, list, live) {   // live: for the UI, not for the canvas
    var f = family(t), F = FAMILY[f], v = form(t), out = '', mine = live ? formed(F, v) : F.root + '[data-r="' + v + '"]', ms = function (n) { return Math.round(n / rate()) + 'ms'; };
    // every state weighs the same (:where), the later one wins: pressed over selected over hover
    var order = ['default', 'hover', 'filled', 'selected', 'open', 'active', 'drag'];
    F.states.slice().sort(function (a, b) { return order.indexOf(a) - order.indexOf(b); }).forEach(function (s) {
      var c = {}, was = {}, where = {};
      F.kinds.forEach(function (k) { where[k] = KINDS[k].timed && s !== F.timed ? 'default' : s; c[k] = now(t, where[k], k); was[k] = moved(t, where[k], k); });
      var say = function (prop, k) { return prop + ' ' + ms(c[k].on && !still(k) ? c[k].ms : 0) + ' ' + bend(c[k].ease); };
      var rule = function (tail, css) { return ways(F, s).map(function (w) {
        var sel = '#m ' + mine + (live ? ALIVE : '') + (w ? ':where(' + w + ')' : '') + tail; return /:hover/.test(w) ? '@media(hover:hover){' + sel + '{' + css + '}}' : sel + '{' + css + '}'; }).join(''); };
      list.forEach(function (p, n) {
        if (p.form !== v) return;
        var done = {}, tr = [], css = '';
        pieces(s === 'selected' || s === 'open' ? p.late : p.rest).forEach(function (x) {
          if (x.prop === 'box-shadow' && p.glow && was.glow) return;
          done[x.prop] = 1; tr.push(x.kind && was[x.kind] ? say(x.prop, x.kind) : x.prop + ' ' + (x.lit ? ms(x.lit) : x.rest));
        });
        if (was.color && c.color.on) COLOURS.forEach(function (q) { if (!done[q] && !(done.background && q === 'background-color')) tr.push(say(q, 'color')); });
        var light = F.loose ? 'filter' : 'box-shadow', first = { };
        ['scale', 'opacity', 'glow'].forEach(function (k) { if (!p[k] || F.kinds.indexOf(k) < 0) return; first[k] = 1; var q = k === 'glow' ? light : k; if (!done[q]) tr.push(say(q, k)); });
        if (tr.length) css += 'transition:' + tr.join(',') + ';';
        if (first.scale && s !== 'default' && was.scale) css += 'transform:none;scale:' + (c.scale.on ? c.scale.amount : 1) + ';';
        if (first.opacity && was.opacity && c.opacity.on) css += 'opacity:' + c.opacity.amount / 100 + ';';
        if (first.glow && was.glow) {
          var g = c.glow, a = 'color-mix(in srgb, var(--glow-' + s + ', transparent) ' + g.amount + '%, transparent)', drawn = today(t, s, 'glow');
          if (g.on && g.amount) css += F.loose ? 'filter:drop-shadow(0 0 ' + g.size / 2 + 'px ' + a + ');' : 'box-shadow:0 0 ' + g.size + 'px 3px ' + a + ';';
          else if (drawn.on && drawn.amount) css += 'box-shadow:none;';
        }
        if (css) out += rule(p.root ? '' : live ? p.path : ' [data-m="' + n + '"]', css);
      });
      if (f === 'select-switch' && s === 'selected') {   // the lamp flares up and the word slides in: keyframes
        if (was.color) out += rule('.is-in', 'animation-duration:' + ms(c.color.on ? c.color.ms * 1.2 : 0));
        if (was.position) out += rule('.is-in > .label', 'animation-duration:' + ms(c.position.on ? c.position.ms : 0) + ';animation-timing-function:' + bend(c.position.ease));
      }
      if (F.menu && s === 'open') {   // the menu has no motion of its own today: where it stands it is hidden at once
        var both = [['open', '.is-open'], ['default', ':not(.is-open)']].map(function (w) { return { state: w[0], sel: '#m ' + mine + w[1] + ' > ', set: now(t, w[0], 'show') }; });
        if (both[0].set.on || both[1].set.on) both.forEach(function (w) {
          var time = ' ' + ms(w.set.on ? w.set.ms : 0) + ' ' + bend(w.set.ease), away = 'opacity:0' + (globally('reduceMotion') ? '' : ';transform:translateY(-6px)');
          out += w.sel + F.menu + '{transition:opacity' + time + ',transform' + time + ',display' + time + ' allow-discrete;' + (w.state === 'open' ? 'opacity:1}@starting-style{' + w.sel + F.menu + '{' + away + '}}' : away + '}');
          if (/slot/.test(F.menu)) out += w.sel + '.menu-slot{overflow:visible;transition:visibility' + time + '}';
        });
      }
      if (f === 'view-tabs' && s === 'selected' && was.position) out += '#m .view-tabs .indicator{transition:' + ['left', 'width', 'transform'].map(function (q) { return say(q, 'position'); }).join(',') + '}';
    });
    return out;
  }

  function sceneOf(f, live) {   // live: only what is set, and as the UI's own scripts and sheets take it
    var F = FAMILY[f], all = !live || globally('speed') !== 1 || globally('reduceMotion');
    return (F.forms.length ? F.forms : ['']).map(function (v) { return F.states.map(function (s) { return kindsAt(F, s).map(function (k) {
      var t = v ? f + '.' + v : f, c = now(t, s, k);
      if (!all && !moved(t, s, k) && !(F.like && F.like[s] && moved(f, F.like[s], k))) return '';   // what follows another family needs no rule: the UI does so by itself
      return (live && F.live ? F.live : F.css).call(F, s, k, Math.round((c.on && !still(k) ? c.asIs ? c.real : c.ms : 0) / rate()) + 'ms', c.asIs && c.bent ? c.bent : bend(c.ease), v, c.exact != null ? c.exact : c.amount, c.glow, c.pattern); }).join(''); }).join('\n'); }).join('\n');
  }

  /* ── canvas ───────────────────────────────────────────────────────────── */
  function part(name) {   // the gallery's rows of one component, by the headline of the form
    var h = gallery.getElementById(name), out = [], label = ''; if (!h) return out;
    for (var n = h.nextElementSibling; n && n.tagName !== 'H2'; n = n.nextElementSibling) {
      if (n.tagName === 'H3') label = n.textContent.trim();
      else if (n.classList.contains('row')) out.push({ label: label, row: n });
    }
    return out;
  }
  function samples(t) {
    var f = family(t), v = form(t), html = '', F = FAMILY[f];
    if (F && F.scene) return F.html ? F.html() : stage(F.scene);
    if (F && F.generic) {
      (v ? [v] : F.forms).forEach(function (fm) {
        var is = function (e) { return formOf(e, F) === fm && !e.matches(':disabled, .is-disabled, [aria-disabled=true]') && !e.querySelector('input:disabled, textarea:disabled, .field:disabled'); }, got = [];
        part(f).forEach(function (p) { p.row.querySelectorAll('.cell').forEach(function (c) { if (got.length < 2 && Array.prototype.some.call(c.querySelectorAll(F.root), is)) got.push(c); }); });
        if (got.length) got = got.map(function (c) {
          c = c.cloneNode(true); c.querySelectorAll('.cap').forEach(function (x) { x.remove(); });
          // the gallery shows states side by side, here the pointer brings them about
          c.querySelectorAll(F.root).forEach(function (e) { if (e.matches('.is-hover, .is-focus, .is-disabled, .is-dragging, [aria-disabled=true]') && c.querySelectorAll(F.root).length > 1) e.remove(); else e.classList.remove('is-hover', 'is-focus', 'is-dragging'); });
          var grid = c.querySelector('.comp-grid'); if (grid) Array.prototype.slice.call(grid.children, 3).forEach(function (e) { e.remove(); });
          return '<div class="cell">' + c.innerHTML + '</div>';
        });
        else { var one = Array.prototype.filter.call(gallery.querySelectorAll(F.root), is)[0]; if (one) got = ['<div class="cell full">' + ((F.unit && one.closest(F.unit)) || one).outerHTML + '</div>']; }
        if (got.length) html += '<div class="set' + (F.forms.length > 1 && !v ? '' : ' alone') + '">' + (F.forms.length > 1 && !v ? '<span class="what typo-meta">' + fm + '</span>' : '') + '<div class="cells">' + got.join('') + '</div></div>';
      });
      return html;
    }
    if (F) {
      var by = {};
      part(f).forEach(function (p) {
        var fm = p.label.split(' · ')[0]; if (fm === 'base') fm = 'default'; if (v && v !== fm) return;
        var el = p.row.querySelector('.cell > .' + f + ':not(:disabled)'); if (el) (by[fm] = by[fm] || []).push(el.outerHTML);
      });
      Object.keys(by).forEach(function (fm) { html += '<div class="set">' + (v ? '' : '<span class="what typo-meta">' + fm + '</span>') + by[fm].join('') + '</div>'; });
      return html;
    }
    var it = item(t); if (it.code) return '';
    if (PARTS.indexOf(t) >= 0) { var one = gallery.querySelector('.' + t); return one ? '<div class="set wide">' + one.outerHTML + '</div>' : ''; }
    part(t).slice(0, 4).forEach(function (p) {
      var cell = p.row.querySelector('.cell').cloneNode(true); cell.querySelectorAll('.cap').forEach(function (c) { c.remove(); });
      html += '<div class="set wide">' + cell.innerHTML + '</div>';
    });
    return html;
  }
  /* The working thing. The menu stands in a page as high as the canvas. The chain is what
     js/vocab-lab.js needs around it (the page it comes from: vocab-lab.html). */
  function stage(which) {
    if (which === 'page' || which === 'phone') {
      var p = gallery.querySelector('article.page').cloneNode(true);
      p.querySelectorAll('.iconsright > .trigger').forEach(function (b) { b.setAttribute('aria-label', b.getAttribute('aria-label').replace('-pix', '')); });
      p.querySelector('.main .content').innerHTML = '<div class="some">' + ['.card-tile', '.card-teaser', '.card-tile', '.card-teaser'].map(one).join('') + '</div>'; return p.outerHTML;
    }
    if (which === 'menu') { var m = gallery.querySelector('article.sidebar:not(.sidebar--collapsed)'); return '<div class="page">' + m.outerHTML + '<div class="rest"></div></div>'; }
    var key = function (v, on) { return '<button type="button" role="radio" class="prim-reset select-switch-option typo-btn" aria-checked="' + on + '" data-value="' + v.toLowerCase() + '"><span class="label">' + v + '</span></button>'; };
    return '<div class="lab" data-vocabs="' + (at.target === 'sidebar-vocab' ? 'open' : 'closed') + '" data-mode="space"><main class="lab-main"><section class="lab-canvas"><div class="lab-chain"></div></section>' +
      '<header class="lab-head"><div class="select-switch" role="radiogroup" aria-label="Mode">' + key('Builder', true) + key('Runner', false) + '</div></header><aside class="lab-vocabs"><div class="lab-grip"></div></aside></main></div>';
  }
  var ROOM = 'body.is-scene .some{display:grid;grid-template-columns:repeat(auto-fill,minmax(180px,1fr));gap:16px;padding:0 40px;align-items:start}';
  var STAGE = {   // the room around it, in the canvas only
    parts: ['<script src="js/pixel-player.js" defer><\/script>', ''],
    page: ['<script src="js/pixel-player.js" defer><\/script>', ROOM + 'body[data-drawer=open] .content{padding-right:var(--edge-drawer-w)!important}'],
    phone: ['<script src="js/pixel-player.js" defer><\/script><script src="js/phone.js" defer><\/script>', ROOM + 'body.is-scene .some{padding:16px}'],
    menu: ['', 'body.is-scene > .page{flex:1;width:100%;height:100vh;background:none}body.is-scene .sidebar{height:100vh}body.is-scene .rest{flex:1}'],
    chain: ['<script src="js/vocab-form.js" defer><\/script><script src="js/vocab-lab.js" defer><\/script>',
      '.lab{--lab-head-h:80px;display:flex;width:100%;height:100vh}.lab-main{position:relative;flex:1 1 0;min-width:0}.lab-canvas{position:absolute;inset:0;overflow:hidden auto;scrollbar-gutter:stable;scrollbar-width:thin;scrollbar-color:var(--ink-muted) transparent;display:flex;flex-direction:column;align-items:center;padding:120px 0 80px;box-sizing:border-box;transition:padding-right var(--motion-base)}' +
      '.lab[data-vocabs=open] .lab-canvas,.lab[data-vocabs=open] .lab-head{padding-right:var(--lab-vocabs-w)}.lab[data-vocabs=closed] .lab-canvas,.lab[data-vocabs=closed] .lab-head{padding-right:var(--lab-rail-w)}' +
      '.lab-head{position:absolute;top:0;left:0;right:var(--lab-scrollbar-w);height:var(--lab-head-h);display:flex;align-items:center;justify-content:center;pointer-events:none;z-index:2;box-sizing:border-box;transition:padding-right var(--motion-base)}.lab-head>*{pointer-events:auto}.lab .lab-vocabs{top:80px}']
  };
  function chainReady() {   // a flow that shows it all: a prompt, a picture, a person, a film
    var w = $('canvas').contentWindow; if (!w.vocabLab) return;
    w.vocabLab.load({ steps: [{ 'image.generate': {} }, { 'image.upscale': {} }, { gate: 'Is the picture good?' }, { 'video.generate': {} }] }); w.vocabLab.measure();
  }
  function show() {
    stop(); var F = FAMILY[family(at.target)] || {}, S = F.scene, room = S ? STAGE[S] : STAGE.parts, shell = S === 'page' || S === 'phone', whole = S && S !== 'parts', calls = S === 'chain' || shell;
    $('canvas').classList.toggle('is-phone', S === 'phone');
    $('canvas').onload = function () {
      tagged = null; if (F.ready) F.ready($('canvas').contentWindow); paint(); if (!at.loop) return;
      if (whole) timers.push(setTimeout(loop, 1500)); else loop();   // the chain fills first
    };
    $('canvas').srcdoc = '<!doctype html><html lang="en" data-theme="dark"><head><base href="' + document.baseURI + '">' +
      ['fonts', 'base', 'tokens', 'primitives', 'components'].concat(S === 'chain' ? 'vocab-lab' : shell ? ['screen', 'phone'] : F.phone ? 'phone' : []).map(function (c) { return '<link rel="stylesheet" href="css/' + c + '.css">'; }).join('') +
      // what is folded or typed here is the canvas's own: it must not reach the real UI's storage
      '<script>["localStorage","sessionStorage"].forEach(function(n){var m={};Object.defineProperty(window,n,{value:{getItem:function(k){return k in m?m[k]:null},setItem:function(k,v){m[k]=String(v)},removeItem:function(k){delete m[k]}}})});' +
      // a pointer that a scene plays is none the browser knows
      '(function(P){var own=P.setPointerCapture;P.setPointerCapture=function(i){try{own.call(this,i)}catch(e){}}})(Element.prototype);' +
      (calls ? 'var API_BASE=' + JSON.stringify(API_BASE) + ';window.fetch=function(u,o){' + (shell ? 'if(o&&o.method&&o.method!=="GET")return Promise.reject(new Error("Only a stage: nothing is sent."));' : '') + 'return parent.fetch(new URL(u,document.baseURI).href,o)};document.addEventListener("lab-ready",function(){parent.dispatchEvent(new Event("chain-ready"))});' : '') + '<\/script>' +
      '<script src="js/base.js" defer><\/script>' + room[0] + '<style>body{margin:0;min-height:100vh;box-sizing:border-box;padding:40px 24px;display:flex;flex-direction:column;gap:32px;align-items:' + (F.forms && F.forms.length > 1 && !S ? 'flex-start' : 'center') + ';justify-content:safe center;color:var(--ink-secondary)}' +
      '.set{display:flex;flex-wrap:wrap;gap:24px;align-items:center}.set.wide{width:min(560px,100%);flex-direction:column}.set.wide>*{max-width:100%}.set>.what{width:72px}.comp-grid{display:grid;gap:16px;width:100%}' +
      '.cells{display:flex;flex-wrap:wrap;gap:24px;align-items:center;flex:1;min-width:0}.set:has(>.cells){flex-wrap:nowrap;width:100%;align-items:flex-start}.set.alone{justify-content:center}.set.alone>.cells{justify-content:center}.cells>.cell{max-width:100%}.cell:has(>.comp-grid,>.view-tabs,>.view-expander,>.input,>.input-title,>.input-drop,>.setting-row,>[role=slider]),.cell.full:has(>.list){width:min(560px,100%)}.cell.full>.list{width:100%}' +
      room[1] + (whole ? 'body.is-scene{padding:0;gap:0;height:100vh;overflow:hidden}' : '') +
      '</style><style id="rules"></style><style id="calm"></style></head><body id="m"' + (whole ? ' class="is-scene' + (shell ? ' screen typo-body" data-screen="stage' : '') + '"' : '') + '>' + samples(at.target) + '</body></html>';
  }
  function doc() { var d = $('canvas').contentDocument; return d && d.getElementById('rules') ? d : null; }
  function paint() {
    var d = doc(); if (!d) return;
    d.body.style.background = 'var(--surface-' + at.ground + ')';
    Object.keys(tokens).forEach(function (n) { if (/^motion-/.test(n)) d.documentElement.style.setProperty('--' + n, (still(ASPECT[n.split('-').pop()]) ? 0 : token(n) / rate()) + 'ms'); });
    d.getElementById('calm').textContent = still('scale') ? '#m *{scale:none!important}#m .trigger{transform:none!important}' : '';
    var f = family(at.target), F = FAMILY[f];
    if (F && F.scene) {   // with today's values it writes them out as well, so the speed counts for what a script times
      d.getElementById('rules').textContent = sceneOf(f); return;
    }
    if (F && !tagged) { surfaces(d, F); tagged = F.generic ? tag(d, F) : []; }
    if (F && F.generic) {
      d.getElementById('rules').textContent = F.forms.map(function (v) { return f + '.' + v; }).filter(differs).map(function (t) { return rulesOf(t, tagged); }).join('\n'); return;
    }
    d.getElementById('rules').textContent = F ? FAMILY[f].forms.map(function (v) { return f + '.' + v; }).filter(differs).map(cssOf).join('\n') : '';
  }
  function stop() { timers.forEach(clearTimeout); timers = []; clearInterval(beat); beat = 0; if (undo) { undo(); undo = null; } }
  function longest(s) { var F = FAMILY[family(at.target)]; return Math.max.apply(null, kindsAt(F, s in (F.at || {}) || !F.scene ? s : at.state).map(function (k) { var x = now(at.target, s in (F.at || {}) || !F.scene ? s : at.state, k); return x.on ? x.ms : 0; })) / rate(); }
  function playScene(d, F) { undo = F.play(d); timers.push(setTimeout(function () { if (undo) undo(); undo = null; }, watched(F))); }
  function watched(F) { return longest(at.state) + (F.hold && F.hold[at.state] || 700); }
  function play() {   // the chosen state comes and goes, as if the pointer did it
    var d = doc(), F = FAMILY[family(at.target)]; if (!d || !F) return; timers.forEach(clearTimeout); timers = []; if (undo) { undo(); undo = null; }
    if (F.scene) { playScene(d, F); return; }
    var all = Array.prototype.filter.call(d.querySelectorAll(F.root || '.set > .trigger'), function (e) { return !e.matches(':disabled'); }), s = at.state;
    if (s === 'default') s = F.timed || 'hover';
    void d.body.offsetWidth;
    var press = function (e) { var h = F.hit ? e.querySelector(F.hit) : e; if (h) h.click(); d.querySelectorAll('.is-settled').forEach(function (x) { x.classList.remove('is-settled'); }); };
    if (s === F.timed && F.act === 'next') {   // the next one of every row
      var rows = []; all.forEach(function (e) { var p = e.closest(F.unit || 'span') || e.parentElement; if (F.hit) p = e.parentElement; if (rows.indexOf(p) < 0) rows.push(p); });
      rows.forEach(function (p) { var row = all.filter(function (e) { return p.contains(e); }), i = row.findIndex(function (e) { return stands(e, F, s); }); press(row[(i + 1) % row.length]); }); return;
    }
    if ((s === 'selected' || s === 'open') && F.act === 'click') {
      if (F.menu) {   // one menu at a time is open on a page, so they take turns
        var e = all[turn++ % all.length]; if (!stands(e, F, s)) press(e); undo = function () { if (stands(e, F, s)) press(e); };
      } else { all.forEach(press); undo = function () { all.forEach(press); }; }
    } else if (s === 'filled') {
      var fields = all.map(function (e) { return e.querySelector('.input-field'); }).filter(function (i) { return i && !i.value; });
      fields.forEach(function (i) { i.value = 'Some text'; }); undo = function () { fields.forEach(function (i) { i.value = ''; }); };
    } else {
      var cls = (F.cls && F.cls[s]) || { hover: 'is-hover', active: 'is-active', selected: 'is-selected', drag: 'is-dragging' }[s], set = [];
      all.forEach(function (e) { [e].concat(Array.prototype.slice.call(e.querySelectorAll('.select-check, .select-radio'))).forEach(function (x) { if (!x.classList.contains(cls)) { x.classList.add(cls); set.push(x); } }); });
      undo = function () { set.forEach(function (x) { x.classList.remove(cls); }); };
    }
    timers.push(setTimeout(function () { if (undo) undo(); undo = null; }, Math.max(s === 'active' ? 160 : 350, longest(s) + 150)));
  }
  function loop() { clearInterval(beat); beat = 0; if (!at.loop || !FAMILY[family(at.target)]) return; var F = FAMILY[family(at.target)]; play(); beat = setInterval(play, F.scene ? watched(F) + longest(at.state) + 900 : longest(at.state) + longest('default') + 900); }

  /* ── small builders: the compiled markup of the library ───────────────── */
  function el(tag, cls, text, into) { var e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; if (into) into.appendChild(e); return e; }
  function icon(name) { return '<svg class="ico" aria-hidden="true"><use href="icons/icons.svg#' + name + '"/></svg>'; }
  function lamps(values, value, label, fn, id, name) {   // name: the word a value is shown with
    var s = el('div', 'select-switch select-switch--compact tone-gray'); s.setAttribute('role', 'radiogroup'); s.setAttribute('aria-label', label); if (id) s.id = id;
    values.forEach(function (v) {
      var k = el('button', 'prim-reset select-switch-option select-switch-option--compact tone-gray typo-badge', null, s); k.type = 'button'; k.dataset.value = v;
      k.setAttribute('role', 'radio'); k.setAttribute('aria-checked', String(v === value)); k.tabIndex = v === value ? 0 : -1; el('span', 'label', (name ? name(v) : v).toUpperCase(), k);
    });
    s.addEventListener('switch-change', function (e) { fn(e.detail.value); }); return s;
  }
  function tick(text, on, fn, strong) {
    var l = el('label', 'select-check-option'); el('span', 'label ' + (strong ? 'typo-small-strong' : 'typo-small'), text, l);
    var w = el('span', 'select-check', null, l), i = el('input', 'select-check-input', null, w), b = el('span', 'box', null, w); i.type = 'checkbox'; i.checked = on; b.innerHTML = icon('check').replace('class="ico"', 'class="mark ico"');
    i.onchange = function () { fn(i.checked); }; return l;
  }
  function tip(e, text) { if (text) e.dataset.tooltip = text; else delete e.dataset.tooltip; return e; }   // what explains stands in a tooltip, never as text on the page (user 2026-12-29)
  function flip(text, on, fn) {   // a line with its name and the toggle at the end
    var r = el('div', 'flip'); el('span', 'typo-small-strong', text, r); var l = el('label', 'toggle', null, r), i = el('input', 'toggle-input', null, l);
    i.type = 'checkbox'; i.checked = on; i.setAttribute('aria-label', text); el('span', 'knob', null, el('span', 'track', null, l)); i.onchange = function () { fn(i.checked); }; return r;
  }
  function signs(value, fn) {   // short and long, typed; what is neither is left out
    var l = el('label', 'input signs'), i = el('input', 'input-field', null, l); i.type = 'text'; i.placeholder = ' '; i.value = value; i.maxLength = 60; i.autocomplete = 'off'; i.spellcheck = false; el('span', 'label', 'Pattern, like --. .-', l);
    i.oninput = function () {
      var end = i.value.length - i.selectionStart, v = i.value.replace(/…/g, '...').replace(/—/g, '--').replace(/[–−_]/g, '-').replace(/[·•*]/g, '.').replace(/[^.\- ]/g, '').replace(/ +/g, ' ');
      if (v !== i.value) { i.value = v; i.setSelectionRange(Math.max(0, v.length - end), Math.max(0, v.length - end)); } fn(v.trim());
    };
    return tip(l, '. is short, - is long, a space is a pause. Duration is the length of a short one. Empty: it blinks evenly.');
  }
  function dial(label, ladder, unit, value, fn, as) {   // as: the words for a value that is no step
      // eleven steps; the shown number is the ladder's
    var r = el('div', 'input-slider-labeled'); r.tabIndex = 0; r.setAttribute('role', 'slider'); r.setAttribute('aria-label', label); r.dataset.min = 0; r.dataset.max = ladder.length - 1; r.dataset.value = ladder.indexOf(value);
    var h = el('div', 'head', null, r); el('span', 'label typo-meta', label, h); var n = el('span', 'value typo-meta', null, h), t = el('div', 'track', null, r); el('div', 'fill', null, t); el('div', 'knob', null, t);
    var say = function (i) { n.textContent = ladder[i] + (unit ? ' ' + unit : ''); r.setAttribute('aria-valuetext', n.textContent); };
    window.inputSliderSet(r); say(ladder.indexOf(value)); if (as) n.textContent = as;
    r.addEventListener('value-change', function (e) { say(e.detail.value); fn(ladder[e.detail.value]); }); return r;
  }

  /* ── right column ─────────────────────────────────────────────────────── */
  function side() {
    var box = $('side'), y = $('right').scrollTop, t = at.target, F = FAMILY[family(t)]; box.textContent = '';
    if (!F) { about(box, item(t)); return; }
    if (at.state && F.states.indexOf(at.state) < 0) at.state = F.states[0];
    if (form(t)) {
      var fam = family(t); box.appendChild(tick('Own settings, apart from ' + fam, isOwn(t), function (on) { if (on === drawnApart(t)) delete sheet.own[t]; else sheet.own[t] = on; side(); touch(); }, true)); tip(box.lastChild, 'Off: ' + form(t) + ' follows ' + fam + '. On: ' + form(t) + ' gets settings that count for it alone.');
      if (!isOwn(t)) return;
    }
    box.appendChild(lamps(F.states, at.state, 'State', function (v) { at.state = v; side(); if (at.loop) loop(); else play(); }, 'state'));
    var says = F.scene ? F.says : { 'default': 'The way back to rest, and how it looks at rest.', hover: 'The way to hover, and how it looks there.', active: 'The way to pressed, and how it looks there.', selected: 'The way to selected, and how it looks there.', open: 'The way to open, and how it looks there.', filled: 'The way to a field that is typed in, and how it looks there.', drag: 'The way to being carried, and how it looks there.' };
    box.querySelectorAll('#state > button').forEach(function (b) { tip(b, says[b.dataset.value]); });
    kindsAt(F, at.state).forEach(function (k) { if (F.scene || !KINDS[k].timed || (at.state === 'default' && !F.once) || at.state === F.timed) box.appendChild(kind(t, k)); });
    $('right').scrollTop = y;
  }
  function kind(t, k) {
    var K = KINDS[k], c = now(t, at.state, k), box = el('div', 'kind'), head = el('div', 'head', null, box), rest = at.state === 'default';
    var put = function (key, v) { change(t, at.state, k, key, v); touch(); if (at.loop) loop(); else play(); };
    var F = FAMILY[family(t)], what = F.scene ? F.at[at.state][k][2] : (F.what || {})[k];
    head.appendChild(tick(K.name + (what ? ' (' + what + ')' : ''), c.on, function (on) { put('on', on); side(); }, true));
    if (form(t)) el('span', 'typo-meta', from(t, at.state, k) === t ? 'own' : 'from ' + family(t), head);
    if (!c.on) return box;
    var d = el('div', 'dials', null, box);
    if (k === 'glow' && globally('glowColorsOnly')) tip(head.firstChild, 'Only colours glow. Change that below in Global settings: Glow colors only.');
    var dials = F.dials || K.dials;
    Object.keys(dials).forEach(function (key) {
      if (rest && k === 'scale') return;   // at rest a component has its own size
      var x = dials[key]; d.appendChild(dial(x[0], x[1], x[2], c[key], function (v) { put(key, v); }, key === 'amount' && c.exact != null ? c.exact + ' ' + x[2] : '')); if (x[3]) tip(d.lastChild, x[3]);
    });
    // what stands between two steps, or several durations at once, is shown as it is until a step is chosen
    var list = c.parts ? Object.keys(c.parts).map(function (a) { return c.parts[a]; }) : [], low = Math.min.apply(null, list), high = Math.max.apply(null, list);
    var time = dial('Duration', MS, 'ms', c.ms, function (v) { put('ms', v); note(); }, !c.asIs ? '' : c.parts ? low + ' to ' + high + ' ms' : c.real + ' ms');
    d.appendChild(time);
    if (F.morse) d.appendChild(signs(c.pattern, function (v) { put('pattern', v); }));
    var e = el('div', 'ease', null, box); el('span', 'typo-meta', 'Ease', e);
    e.appendChild(lamps(Object.keys(EASE), c.ease, K.name + ', ease', function (v) { put('ease', v); note(); }, '', function (v) { return EASE[v][0]; }));
    var note = function () { tip(time, ''); var t = document.querySelector('.view-tooltip'); if (t) t.classList.remove('is-visible'); };   // what it said counts no more
    if (c.asIs) tip(time, c.parts ? 'Today: ' + Object.keys(c.parts).map(function (a) { return ({ color: 'text', background: 'ground' }[a] || a) + ' ' + c.parts[a]; }).join(', ') + ' ms. Set a duration and they all get the same.'
      : 'Today: ' + c.real + ' ms' + (MS.indexOf(c.real) < 0 ? ', between two steps' : '') + (c.bent ? ', with a curve of its own (' + (c.bent === SPRINGS ? 'a spring' : c.bent.replace('ease-', '')) + ')' : '') + '. It stays so until you set something here.');
    return box;
  }
  function aboutIt() {
    var F = FAMILY[at.target], it = item(at.target);
    return F ? F.forms.length > 1 ? 'What you set here counts for every form that has no settings of its own.' : '' : !it || form(at.target) ? '' : DRAWN[it.id] || (it.tokens.length ? 'On the right what it has today.' : 'It does not move.');
  }
  function about(box, it) {
    var g = el('div', 'today', null, box), row = function (a, b) { el('span', '', a, g); el('span', '', b, g); };
    if (it.code) { row('today', it.code[2]); row('where', it.code[3]); }
    it.tokens.forEach(function (n) { var v = tokens[n], r = v && v.ref; row(n.replace('motion-' + it.type + '-', '').replace(/-/g, ' '), token(n) + ' ms' + (r ? ' (' + r.replace('motion-', '') + ')' : '')); });
    if (!it.code && !it.tokens.length) row('motion', DRAWN[it.id] ? 'set in the Pixel Studio' : 'none');
  }

  /* ── left column ──────────────────────────────────────────────────────── */
  function item(id) { return items.filter(function (i) { return i.id === id; })[0]; }
  function collect() {
    var names = []; gallery.querySelectorAll('h2[id]').forEach(function (h) { if (h.id !== 'icons' && names.indexOf(h.id) < 0) names.push(h.id); });
    PARTS.forEach(function (p) { if (names.indexOf(p) < 0) names.push(p); });
    names = names.filter(function (n) { return INSIDE.indexOf(n) < 0; });
    var types = names.map(function (n) { return TYPE[n] || n; }), owner = function (tok) { return types.filter(function (t) { return tok.indexOf('motion-' + t + '-') === 0; }).sort(function (a, b) { return b.length - a.length; })[0]; };
    var moving = Object.keys(tokens).filter(function (n) { return /^motion-/.test(n); }), rules = [];
    sheets.forEach(function (s) {
      var walk = function (list) { Array.prototype.forEach.call(list, function (r) { if (r.selectorText) { rules.push(r.selectorText); if (r.style.transition || r.style.getPropertyValue('transition')) RULES.push([r.selectorText, r.style.getPropertyValue('transition')]); } else if (r.cssRules) walk(r.cssRules); }); };
      walk(s.cssRules);
    });
    var all = rules.join(',\n');
    items = names.sort().map(function (n) {
      var type = TYPE[n] || n, groups = [];
      if (new RegExp('\\.' + n + '(--[\\w-]+)?(\\.tone-\\w+)?(:hover|\\.is-(hover|active|selected)|\\[aria-|:has\\([^)]*checked)').test(all)) groups.push('STATES');
      if (FAMILY[n] && !groups.length) groups.push('STATES');
      Object.keys(ALSO).forEach(function (g) { if (ALSO[g].indexOf(n) >= 0) groups.push(g); });
      return { id: n, type: type, groups: groups, tokens: moving.filter(function (m) { return owner(m) === type || (BOTH[n] && m.indexOf('motion-' + BOTH[n] + '-') === 0); }) };
    }).concat(CODE.map(function (c) { return { id: c[0], groups: [c[1]], tokens: [], code: c }; }));
    Object.keys(FAMILY).forEach(function (f) {
      var F = FAMILY[f]; if (!F.generic) return;
      gallery.querySelectorAll(F.root).forEach(function (e) { var v = formOf(e, F); if (F.forms.indexOf(v) < 0) F.forms.push(v); });
      F.forms.sort(function (a, b) { return a === 'default' ? -1 : b === 'default' ? 1 : a < b ? -1 : 1; });
    });
    part('trigger').forEach(function (p) { var v = p.label.split(' · ')[0]; if (v === 'base') v = 'default'; if (FAMILY.trigger.forms.indexOf(v) < 0) FAMILY.trigger.forms.push(v); });
  }
  function touched(t) { return !!sheet.over[t] && Object.keys(sheet.over[t]).some(function (s) { return Object.keys(sheet.over[t][s]).length; }) && (!form(t) || isOwn(t)) || t in sheet.own; }
  function list() {
    var box = $('list'), y = box.scrollTop, seek = at.find.trim().toLowerCase(), hits = 0; box.textContent = '';
    var row = function (id, name, cls, note) {
      var b = el('button', 'prim-reset item ' + cls, null, box); b.type = 'button'; b.setAttribute('aria-current', String(at.target === id)); b.innerHTML = icon('chevron-right');
      el('span', 'name typo-small-strong', name, b); if (note) el('span', 'note typo-meta', note, b); if (touched(id)) { var d = el('span', 'dot', null, b); tip(d, 'Changed'); }
      b.onclick = function () { if (FAMILY[id]) at.open[id] = at.target === id ? !at.open[id] : true; at.target = id; list(); all(); }; return b;
    };
    items.forEach(function (i) {
      var forms = FAMILY[i.id] && FAMILY[i.id].forms.length > 1 ? FAMILY[i.id].forms : [], hit = function (n) { return n.toLowerCase().indexOf(seek) >= 0; };
      if ((at.filter !== 'ALL' && i.groups.indexOf(at.filter) < 0) || !(hit(i.id) || forms.some(function (f) { return hit(i.id + ' ' + f); }))) return;
      hits++;
      var b = row(i.id, i.id, forms.length ? 'has-forms' : '', DRAWN[i.id] ? 'pixel studio' : i.code ? 'no token' : !i.tokens.length ? (i.groups.length ? 'no token' : 'still') : '');
      if (forms.length) { b.setAttribute('aria-expanded', String(!!at.open[i.id])); if (at.open[i.id]) forms.forEach(function (f) { row(i.id + '.' + f, f, 'is-form', isOwn(i.id + '.' + f) ? 'own' : ''); }); }
    });
    if (!hits) el('p', '', 'Nothing found.', box).id = 'none';
    box.scrollTop = y;
  }

  /* ── what is changed, and saving it ───────────────────────────────────── */
  function clean(s) {   // without the empty places changes leave behind
    var o = {}; Object.keys(s.over).sort().forEach(function (t) { Object.keys(s.over[t]).sort().forEach(function (st) { Object.keys(s.over[t][st]).sort().forEach(function (k) {
      Object.keys(s.over[t][st][k]).sort().forEach(function (key) { (((o[t] = o[t] || {})[st] = o[t][st] || {})[k] = o[t][st][k] || {})[key] = s.over[t][st][k][key]; });
    }); }); });
    var own = {}; Object.keys(s.own).sort().forEach(function (t) { own[t] = s.own[t]; });
    var g = {}; Object.keys(GLOBAL).forEach(function (k) { if (k in s.global && s.global[k] !== GLOBAL[k].on) g[k] = s.global[k]; }); 
    var b = {}; Object.keys(s.base).sort().forEach(function (n) { if (s.base[n] !== tokens[n]) b[n] = s.base[n]; }); return { over: o, own: own, global: g, base: b };
  }
  function flat(s) {
    var out = {}; s = clean(s);
    Object.keys(s.own).forEach(function (t) { out[t + '||own'] = s.own[t]; });
    Object.keys(s.global).forEach(function (k) { out['|global|' + k] = s.global[k]; });
    Object.keys(s.base).forEach(function (n) { out['|base|' + n] = s.base[n]; });
    Object.keys(s.over).forEach(function (t) { Object.keys(s.over[t]).forEach(function (st) { Object.keys(s.over[t][st]).forEach(function (k) { Object.keys(s.over[t][st][k]).forEach(function (key) {
      // what a form copied from its family when it left it, and is as today, is no change to show
      var fam = form(t) && ((s.over[family(t)] || {})[st] || {})[k], is = form(t) && today(t, st, k); if (is && !(fam && key in fam) && is[key] === s.over[t][st][k][key] && !(key === 'ms' && is.asIs)) return;
      out[[t, st, k, key].join('|')] = s.over[t][st][k][key]; }); }); }); });
    return out;
  }
  function read(text) { try { var s = JSON.parse(text); return { over: s.over || {}, own: s.own || {}, global: s.global || {}, base: s.base || {} }; } catch (e) { return { over: {}, own: {}, global: {}, base: {} }; } }
  function unsaved() { var a = flat(sheet), b = flat(read(saved)), n = {}; Object.keys(a).concat(Object.keys(b)).forEach(function (k) { if (a[k] !== b[k]) n[k] = 1; }); return n; }
  /* What is live is what the last compile wrote down (motion.json, scripts/motion-to-css.py). */
  var live = null, sending = false;   // live null: not known, then it is not spoken of
  function readLive() { return fetch('motion.json', { cache: 'no-cache' }).then(function (r) { if (!r.ok) throw 0; return r.text(); }).then(function (t) { JSON.parse(t); live = t; }).catch(function () { live = null; }); }
  function waiting() { if (live === null) return -1; var a = flat(sheet), b = flat(read(live)), n = {}; Object.keys(a).concat(Object.keys(b)).forEach(function (k) { if (a[k] !== b[k]) n[k] = 1; }); return Object.keys(n).length; }
  function word(key, v) { return key === 'pattern' ? v || 'even' : v === true ? 'on' : v === false ? 'off' : key === 'ms' ? v + ' ms' : key === 'ease' ? EASE[v][0] : String(v); }
  function status(text, bad) {
    var n = Object.keys(unsaved()).length, all = Object.keys(flat(sheet)).length, b = $('said');
    var w = waiting(), many = function (x) { return x + (x === 1 ? ' change' : ' changes'); };
    if (!sending || text) { b.textContent = text || (n ? many(n) + ' not saved' : w > 0 ? many(w) + ' not live' : all ? many(all) + (w ? '' : ', all live') : 'No changes'); b.classList.toggle('is-bad', !!bad); }
    $('save').disabled = !n || sending; $('save').textContent = n ? 'Save' : 'Saved';
    $('export').disabled = sending || (!n && !w); $('export').textContent = !n && !w && all ? 'Exported' : 'Export';
  }
  function changes() {
    var box = $('changes'), a = flat(sheet), fresh = unsaved(), keys = Object.keys(a); if (box.hidden) return; box.textContent = '';
    if (!keys.length) el('p', '', 'Nothing is set: everything moves as Penpot has it.', box);
    if (!reach) el('p', '', 'Save does not reach Pilot yet, so everything is kept in this browser only.', box);
    keys.forEach(function (id) {
      var p = id.split('|'), r = el('div', 'change', null, box), far = p[1] === 'global' || p[1] === 'base';
      if (far) {
        var G = GLOBAL[p[2]], w = function (v) { return G ? word('', v) + (G.unit ? ' ' + G.unit : '') : v + ' ms'; };
        el('span', '', G ? 'Global settings' : 'Base tokens', r); el('small', '', (G ? G.name : p[2].replace('-', '.')) + ': ' + w(G ? G.on : tokens[p[2]]) + ' → ' + w(a[id]) + (fresh[id] ? ', not saved' : ''), r);
        var ug = el('button', 'prim-reset trigger trigger--compact typo-small-strong', 'Undo', r); ug.type = 'button'; ug.onclick = function (e) { e.stopPropagation(); delete sheet[p[1]][p[2]]; globals(); everywhere(); }; return;
      } el('span', '', p[0] + (p[1] ? ', ' + p[1] : ''), r);
      var was = p[1] ? today(p[0], p[1], p[2])[p[3]] : drawnApart(p[0]);
      el('small', '', (p[1] ? KINDS[p[2]].name + { on: '', amount: ' amount', glow: ' of the glow', pattern: ' pattern', size: ' size', ms: ' duration', ease: ' ease' }[p[3]] : 'own settings') + ': ' + word(p[3], was) + ' → ' + word(p[3], a[id]) + (fresh[id] ? ', not saved' : ''), r);
      var u = el('button', 'prim-reset trigger trigger--compact typo-small-strong', 'Undo', r); u.type = 'button';
      u.onclick = function (e) { e.stopPropagation(); if (p[1]) delete sheet.over[p[0]][p[1]][p[2]][p[3]]; else delete sheet.own[p[0]]; sheet = clean(sheet); list(); side(); touch(); };
    });
  }
  function keep() { try { localStorage.setItem(DRAFT, JSON.stringify({ sheet: clean(sheet), saved: saved })); } catch (e) { /* a private window: just not kept */ } }
  function touch() { paint(); keep(); status(); changes(); list(); }
  function save() {   // -> null when it is saved, else what went wrong {status, text}
    var body = JSON.stringify(clean(sheet)); $('save').disabled = true;
    return fetch(API, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: body }).then(function (r) {
      if (!r.ok) { var bad = new Error(r.status === 404 || r.status === 405 ? 'Pilot needs a rebuild' : 'Not saved (' + r.status + ')'); bad.status = r.status; throw bad; }
      reach = true; saved = body; keep(); status(); changes(); return null;
    }).catch(function (e) { status(/^(Pilot|Not)/.test(e.message) ? e.message : 'Pilot does not answer', true); return { status: e.status || 0, text: e.message }; });
  }

  /* EXPORT means the same in every studio: into Penpot, and compiled into the UI. The service
     on this machine that has the access to Penpot does both; it writes what Save keeps, so it is
     saved first and nothing but the wish is sent (scripts/penpot-doctor-server.py). */
  var DOCTOR = 'http://' + (location.hostname || 'localhost') + ':8109';
  function doctor(path, body) {
    return fetch(DOCTOR + path, { method: body ? 'POST' : 'GET', headers: { 'Content-Type': 'application/json', 'X-Doctor': '1' }, body: body && JSON.stringify(body) })
      .catch(function () { throw new Error('the export service does not answer'); })
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (a) { if (!r.ok) { var bad = new Error(a.error || 'HTTP ' + r.status); bad.status = r.status; throw bad; } return a; }); });
  }
  function stopped(p) { sending = false; status('Not live', true); p.what = 'the motion settings'; window.exportHelp.show($('export'), p, send); }
  function settled() {   // a base duration that was exported is the token itself now, no change to it any more
    $('exported').href = 'css/motion.css?' + Date.now();   // the studio's own controls move the new way too
    return Promise.all([readLive(), fetch('css/tokens.css', { cache: 'no-cache' }).then(function (r) { return r.text(); }).then(function (css) { Object.keys(tokens).forEach(function (n) { delete tokens[n]; }); parse(css); })]).then(function () {
      var gone = Object.keys(sheet.base).filter(function (n) { return tokens[n] === sheet.base[n]; });
      gone.forEach(function (n) { delete sheet.base[n]; }); if (gone.length) { var only = !Object.keys(unsaved()).some(function (k) { return !/^\|base\|/.test(k); }); globals(); everywhere(); if (only) return save(); }
    });
  }
  function send() {
    if (sending) return null; window.exportHelp.close(); sending = true; var id = '';
    status('Saving…');
    return (reach && !Object.keys(unsaved()).length ? Promise.resolve(null) : save()).then(function (bad) {
      if (bad) { bad.step = 'save'; stopped(bad); return null; }
      status('Writing into Penpot…');
      return doctor('/api/motion', {}).then(function wait(job) {
        id = id || job.id;
        if (job.step === 'compile' && !job.done) status('In Penpot, compiling…');
        if (!job.done) return new Promise(function (go) { setTimeout(go, 700); }).then(function () { return doctor('/api/job/' + id); }).then(wait);
        if (job.code !== 0) { stopped({ step: job.step || 'draw', text: String(job.output || '').trim() }); return null; }
        return settled().then(function () { sending = false; status(); changes(); });
      });
    }).catch(function (e) { stopped({ step: 'service', status: e.status || 0, started: !!id, text: e.message }); });
  }
  function load() {   // unsaved work in this browser goes before what is saved
    var d = {}; try { d = JSON.parse(localStorage.getItem(DRAFT)) || {}; } catch (e) { /* nothing kept */ }
    saved = d.saved || ''; if (d.sheet) sheet = read(JSON.stringify(d.sheet));
    return fetch(API).then(function (r) { if (!r.ok) throw 0; return r.json(); }).then(function (s) {
      var dirty = Object.keys(unsaved()).length; saved = JSON.stringify(clean(read(JSON.stringify(s)))); if (!dirty) sheet = read(saved);
    }).catch(function () { reach = false; });
  }

  /* Global settings: an expander below the settings of the chosen component. It stands outside
     what side() writes anew, so it stays open while components are looked at. */
  var free = false;   // the base tokens are locked again with every load of the page
  function everywhere() { known = {}; tagged = null; side(); touch(); if (at.loop) loop(); }
  function globals() {
    var box = $('global-inner'); box.textContent = '';
    Object.keys(GLOBAL).forEach(function (k) {
      var G = GLOBAL[k], row = el('div', 'global-row', null, box), put = function (v) { sheet.global[k] = v; everywhere(); };
      row.appendChild(G.ladder ? dial(G.name, G.ladder, G.unit, globally(k), put) : flip(G.name, globally(k), put)); tip(row, G.say);
    });
    var b = el('div', 'global-row', null, box), key = function (text, fn, into) { var t = el('button', 'prim-reset trigger trigger--compact typo-small-strong', text, into); t.type = 'button'; t.onclick = fn; return t; };
    if (!free) {
      key('Edit base tokens', function () {
        b.textContent = ''; el('p', 'sure typo-small-strong', 'Are you really sure?', b); 
        var two = el('div', 'two', null, b); key('Yes, edit', function () { free = true; globals(); }, two); key('Cancel', globals, two).focus();
      }, b); tip(b.lastChild, 'The durations everything else is built on. A change here changes the whole UI.'); return;
    }
    el('p', 'sure typo-small-strong', 'Base tokens', b);
    Object.keys(tokens).filter(function (n) { return /^motion-[a-z]+$/.test(n) && typeof tokens[n] === 'number'; }).sort(function (x, y) { return tokens[x] - tokens[y]; }).forEach(function (n) {
      var row = el('div', 'base-row', null, b), used = Object.keys(tokens).filter(function (m) { return m !== n && source(m) === n; }).length;
      el('span', 'typo-small-strong', n.replace('-', '.') + ' (ms)', row); tip(row, used + (used === 1 ? ' token uses it.' : ' tokens use it.'));
      var f = el('div', 'input-value', null, row), arrow = function (way) { return '<button type="button" class="prim-reset trigger trigger--icon" aria-label="' + (way === 'up' ? 'more' : 'less') + '">' + icon('chevron-' + way) + '</button>'; }, v = token(n);
      f.dataset.step = 10; f.dataset.min = 0; f.dataset.max = 2000; f.dataset.value = v;
      f.innerHTML = arrow('up') + '<span class="value typo-small-strong"><span class="number" data-value="' + v + '"><input type="text" inputmode="decimal" autocomplete="off" value="' + v + '" aria-label="' + n.replace('-', '.') + ', ms"></span></span>' + arrow('down');
      f.addEventListener('value-change', function (e) { if (e.detail.value === tokens[n]) delete sheet.base[n]; else sheet.base[n] = e.detail.value; everywhere(); });
    });
    key('Done', function () { free = false; globals(); }, b);
  }

  /* ── the sheet for the UI ─────────────────────────────────────────────────
     scripts/motion-to-css.py opens this page, hands over the settings that stand in Penpot and
     writes what comes back to css/motion.css. So the UI moves by the very rules the canvas
     shows; they differ in how a part is named: numbered here, by its classes there. */
  function palette(d) {   // a colour as the library calls it: "rgb(...)" -> var(--color-blue-60)
    var e = d.createElement('i'), names = {}; d.body.appendChild(e);
    d.defaultView.getComputedStyle(d.documentElement); Array.prototype.forEach.call(d.styleSheets, function (s) { Array.prototype.forEach.call(s.cssRules, function (r) {
      if (r.selectorText === ':root') Array.prototype.forEach.call(r.style, function (n) { if (/^--color-/.test(n)) { e.style.color = 'var(' + n + ')'; var c = d.defaultView.getComputedStyle(e).color; if (!names[c]) names[c] = 'var(' + n + ')'; } }); }); });
    e.remove(); return function (text) { return text.replace(/(?:rgba?|color|okl\w+)\([^)]*\)/g, function (c) { return names[c] || c; }); };
  }
  function lights(d, F) {   // --glow-<state> of every form in every tone, as surfaces() found them
    var call = palette(d), seen = {}, out = '';
    d.querySelectorAll(F.root || '.set > .trigger').forEach(function (e) {
      var root = F.root || '.trigger', tone = Array.prototype.filter.call(e.classList, function (c) { return /^tone-/.test(c); })[0], v = formOf(e, { root: root });
      var sel = formed({ root: root, forms: F.forms }, v) + (tone ? '.' + tone : ':not([class*=tone-])'); if (seen[sel]) return; seen[sel] = 1;
      var say = F.states.map(function (s) { return [s, e.style.getPropertyValue('--glow-' + s)]; }).filter(function (x) { return x[1] && x[1] !== 'transparent'; });
      if (say.length) out += sel + '{' + say.map(function (x) { return '--glow-' + x[0] + ':' + call(x[1]); }).join(';') + '}';
    });
    return out;
  }
  function dots(d) {   // what F.ready reads off every dot in the canvas, said once per colour
    var call = palette(d), tones = {}, F = FAMILY['static-dot'], out = '';
    gallery.querySelectorAll('.static-dot.is-pulse, .static-dot.is-busy, .static-dot.is-waiting').forEach(function (e) { tones[e.className] = 1; });
    Object.keys(tones).sort().forEach(function (c) { var e = d.createElement('span'); e.className = c; e.dataset.dot = c.trim().replace(/\s+/g, '.'); d.body.appendChild(e); });
    d.getElementById('rules').textContent = ''; F.ready(d.defaultView);
    d.querySelectorAll('[data-dot]').forEach(function (e) { out += '.' + e.dataset.dot + '{' + ['--dot-surface', '--dot-lit', '--dot-glow'].map(function (n) { return n + ':' + call(e.style.getPropertyValue(n) || 'none'); }).join(';') + '}'; e.remove(); });
    return out;
  }
  window.motionSheet = function (given) {   // -> {css, notes}
    sheet = read(JSON.stringify(given)); at.speed = 1; at.loop = false; known = {}; var out = [], notes = [];
    var changed = Object.keys(FAMILY).filter(function (f) { var F = FAMILY[f]; return F.scene ? sceneOf(f, true).trim() : F.forms.some(function (v) { return differs(f + '.' + v); }); });
    Object.keys(sheet.over).forEach(function (t) { if (!FAMILY[family(t)]) notes.push(t + ': the studio knows no such component'); else if (form(t) && FAMILY[family(t)].forms.indexOf(form(t)) < 0) notes.push(t + ': there is no such form any more'); });
    if (globally('speed') !== 1 || globally('reduceMotion')) out.push(':root{' + Object.keys(tokens).filter(function (n) { return /^motion-/.test(n); }).sort().map(function (n) { return '--' + n + ':' + Math.round((still(ASPECT[n.split('-').pop()]) ? 0 : token(n)) / rate()) + 'ms'; }).join(';') + '}');
    if (globally('reduceMotion')) out.push('#m *{scale:none!important}#m .trigger{transform:none!important}');
    return changed.reduce(function (then, f) { return then.then(function () {
      var F = FAMILY[f], css = '';
      if (F.scene && f !== 'static-dot') { out.push('/* ' + f + ' */\n' + sceneOf(f, true)); return; }
      return new Promise(function (done) { at.target = f; show(); var first = $('canvas').onload; $('canvas').onload = function () { first(); done(doc()); }; }).then(function (d) {
        if (f === 'static-dot') {
          var drawn = F.states.filter(function (s) { return gallery.querySelector('.static-dot.is-' + s); });
          css = sceneOf(f, true); F.states.forEach(function (s) { if (drawn.indexOf(s) >= 0) return; css = css.replace(new RegExp('^.*#m \\.static-dot\\.is-' + s + '\\{.*$', 'm'), ''); if (set(f, s, 'pulse')) notes.push('static-dot, ' + s + ': set in the studio, but the library has no static-dot.' + s + ' yet'); });
          css = dots(d) + css + '@media(prefers-reduced-motion:reduce){#m .static-dot{animation:none}}';
        } else {
          css = F.forms.map(function (v) { return f + '.' + v; }).filter(differs).map(function (t) { return F.generic ? rulesOf(t, tagged, true) : cssOf(t); }).join('\n');
          if (css.indexOf('--glow-') >= 0) css = lights(d, F) + css;
        }
        out.push('/* ' + f + ' */\n' + css);
      });
    }); }, Promise.resolve()).then(function () { return { css: out.join('\n').replace(/body#m|#m(?![\w-])/g, 'body:not(#_)'), notes: notes }; });
  };

  /* ── start ────────────────────────────────────────────────────────────── */
  function all() { $('title').textContent = at.target.replace('.', ' / '); tip($('title'), aboutIt()); side(); show(); status(); }
  function over() {
    var u = $('over'), b = el('button', 'prim-reset trigger trigger--compact typo-small-strong', 'Play', u); b.type = 'button'; b.onclick = play;
    u.appendChild(tick('Repeat', false, function (on) { at.loop = on; if (on) loop(); else stop(); }));
    u.appendChild(lamps(['1x', '0.5x', '0.2x', '0.1x'], '1x', 'Speed', function (v) { at.speed = parseFloat(v); paint(); if (at.loop) loop(); }));
    u.appendChild(lamps(['page', 'panel'], 'page', 'Background', function (v) { at.ground = v; paint(); }));
  }
  // asked for afresh, so a compile shows after a plain reload of the page
  Promise.all(['css/tokens.css', 'gallery.html', 'css/base.css', 'css/primitives.css', 'css/components.css'].map(function (u) { return fetch(u, { cache: 'no-cache' }).then(function (r) { return r.text(); }); })).then(function (r) {
    sheets = r.slice(2).map(function (css) { var x = new CSSStyleSheet(); x.replaceSync(css); return x; });
    parse(r[0]); gallery = new DOMParser().parseFromString(r[1], 'text/html'); collect();
    $('filter').replaceWith(lamps(['ALL', 'STATES', 'OPEN', 'MOVE', 'LOOP'], 'ALL', 'Show', function (v) { at.filter = v; list(); }, 'filter'));
    $('find').oninput = function () { at.find = this.value; list(); };
    $('save').onclick = save; $('export').onclick = send;
    $('said').onclick = function (e) { e.stopPropagation(); var c = $('changes'); c.hidden = !c.hidden; this.setAttribute('aria-expanded', String(!c.hidden)); changes(); };
    var shut = function () { $('changes').hidden = true; $('said').setAttribute('aria-expanded', 'false'); };
    document.addEventListener('click', function (e) { if (!e.target.closest('#changes')) shut(); });
    document.addEventListener('keydown', function (e) { if (e.key === 'Escape') shut(); });
    window.addEventListener('blur', function () { if (document.activeElement === $('canvas')) shut(); });
    window.addEventListener('chain-ready', chainReady);
    over(); globals(); list(); all();
    window.motionReady = Promise.all([load(), readLive()]).then(function () { globals(); list(); all(); var c = $('list').querySelector('[aria-current=true]'); if (c) $('list').scrollTop = c.offsetTop - $('list').offsetTop - 80; });
  });
})();
