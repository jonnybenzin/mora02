/* The flows screen (next/flows.html), first slice: the catalogue shows the real flows as
 * cards in the masonry, the runs view shows the real runs as rows of the list.
 *
 * Nothing here draws: the card and the row are the samples the designer drew in Penpot
 * (cloned once, then the drawn samples go), the look is the compiled CSS, the columns
 * and the view switch are base.js. This file only moves data into that markup:
 * GET /sr/pipeline/flows and GET /sr/pipeline/runs through the pilot (API_BASE and the
 * token wrapper come from js/auth.js).
 *
 * Second slice: a card opens its flow, a row its run, in the third view the designer drew
 * (`builder`: a headline and a column of steps). A step is the drawn medium form of a
 * vocabulary - its name, its two ports typed as the vocabulary takes and gives, its lamp.
 * A flow shows its steps as they are written; a run shows the same steps with what became
 * of each (the drawn states: busy, done green, done red) and is read again while it runs.
 * Nothing can be changed here yet: building and starting are the slices after this one.
 * "Back" in the header leads to the list one came from; the address says what is open
 * (#flow=<name>, #run=<id>), so a reload or a link lands on it again. */
(function () {
  if (!document.body || document.body.dataset.screen !== 'flows') return;
  var q = function (s, el) { return (el || document).querySelector(s); };
  var qa = function (s, el) { return Array.prototype.slice.call((el || document).querySelectorAll(s)); };
  var SR = API_BASE + '/sr';
  var catalogue = q('.content[data-view=catalogue]'), runsView = q('.content[data-view=runs]');

  function set(el, sel, text) { var n = q(sel, el); if (n) n.textContent = text == null ? '' : String(text); return n; }
  function tone(el, prefix, name) {   // one tone class of a family (static-dot--green) at a time
    el.className.split(/\s+/).forEach(function (c) { if (c.indexOf(prefix + '--') === 0) el.classList.remove(c); });
    if (name) el.classList.add(prefix + '--' + name);
  }
  function when(ts) {
    if (!ts) return '';
    var d = new Date(ts); if (isNaN(d)) return String(ts);
    var p = function (n) { return String(n).padStart(2, '0'); };
    return p(d.getDate()) + '/' + p(d.getMonth() + 1) + '/' + d.getFullYear() + ' ' + p(d.getHours()) + ':' + p(d.getMinutes());
  }

  /* catalogue: one card per flow, the badge counts its runs */
  function fillCatalogue(flows, runs) {
    var m = catalogue && q('.masonry', catalogue); if (!m) return;
    var samples = qa('.card-tile', m); if (!samples.length) return;
    var tpl = samples.slice().sort(function (a, b) { return b.children.length - a.children.length; })[0].cloneNode(true);   // the fullest sample has every part
    var counts = {};
    runs.forEach(function (r) { counts[r.pipeline] = (counts[r.pipeline] || 0) + 1; });
    samples.forEach(function (c) { c.remove(); });
    var column = q(':scope > .column', m);
    flows.forEach(function (f) {
      var el = tpl.cloneNode(true);
      el.dataset.flow = f.file || f.name;
      set(el, ':scope > .header > .title', f.name);
      set(el, ':scope > .header .static-badge .label', counts[f.name] || counts[f.file] || 0);
      set(el, ':scope > .text', f.description || '');
      set(el, ':scope > .meta', (f.steps || 0) + ' step' + (f.steps === 1 ? '' : 's') + (f.updated ? ' · ' + f.updated : ''));
      column.appendChild(el);
    });
    if (window.masonryLayout) window.masonryLayout(m);
  }

  /* runs: one row per run, newest first as the API lists them; dot and badge say the state */
  var STATE = { running: ['green', true], failed: ['red', false], waiting: ['orange', true], finished: ['green', false] };
  function fillRuns(runs) {
    // the drawing has a frame `list` holding the list copy: the one that holds the rows is the list
    var list = runsView && qa('.list', runsView).filter(function (l) { return q(':scope > .list-row', l); })[0]; if (!list) return;
    var rows = qa(':scope > .list-row', list), dividers = qa(':scope > .static-divider', list);
    var tplRow = (rows.filter(function (r) { return !r.classList.contains('is-disabled'); })[0] || rows[0]);
    if (!tplRow) return;
    tplRow = tplRow.cloneNode(true);
    // the sample's own forced states (is-active, is-pulse) are the drawing's; a row says its own
    qa('.static-dot, .static-badge', tplRow).forEach(function (n) {
      n.className.split(/\s+/).forEach(function (c) { if (c.indexOf('is-') === 0) n.classList.remove(c); });
    });
    var tplDiv = dividers.length ? dividers[0].cloneNode(true) : null;
    while (list.firstChild) list.removeChild(list.firstChild);
    if (tplDiv) list.appendChild(tplDiv.cloneNode(true));
    runs.forEach(function (r) {
      var el = tplRow.cloneNode(true);
      el.dataset.run = r.run_id;
      var state = r.waiting_gate ? 'waiting' : (r.state || (r.failed ? 'failed' : (r.active ? 'running' : 'finished')));
      var look = STATE[state] || ['gray', false];
      var dot = q('.static-dot', el);
      if (dot) { tone(dot, 'static-dot', look[0] === 'gray' ? '' : look[0]); dot.classList.toggle('is-pulse', look[1]); }
      var badge = q('.static-badge', el);
      if (badge) { tone(badge, 'static-badge', look[0]); badge.classList.toggle('is-pulse', look[1]); set(badge, '.label', state.toUpperCase()); }
      set(el, ':scope > .title', r.pipeline || r.run_id);
      var step = r.current || r.last_op || '';
      var count = (r.steps_total ? (r.steps_done || 0) + '/' + r.steps_total : (r.steps_done || 0)) + ' steps';
      set(el, ':scope > .text', step ? step + ' · ' + count : count);
      set(el, ':scope > .meta', when(r.ts) + (r.trigger ? ' · ' + r.trigger : ''));
      var media = q(':scope > .media', el); if (media) { media.style.backgroundImage = ''; media.removeAttribute('data-slot'); }
      list.appendChild(el);
      if (tplDiv) list.appendChild(tplDiv.cloneNode(true));
    });
  }

  /* ── a flow or a run, opened ─────────────────────────────────────────── */
  var builder = q('.content[data-view=builder]');
  var column = builder && q('.cards > .column', builder), headline = builder && q('.board > .h1', builder);
  var stepSample = column && q(':scope > .vocab--medium', column);
  if (stepSample) stepSample = stepSample.cloneNode(true);
  var PORTS = { text: 1, image: 1, video: 1, audio: 1, any: 1, 'image-many': 1 };
  var OPS = {};   // vocabulary name -> the vocabulary; without it a step still shows, its ports as "any"
  var opsLoaded = fetch(SR + '/pipeline/ops').then(function (r) { return r.ok ? r.json() : { ops: [] }; })
    .then(function (d) { (d.ops || []).forEach(function (op) { OPS[op.name] = op; }); }).catch(function () {});
  var cameFrom = 'catalogue', polling = null;

  function setPort(el, side, type) {
    var port = q(':scope > .static-port-' + side, el); if (!port) return;
    port.classList.toggle('is-hidden', !type);
    if (!type) return;
    type = PORTS[type] ? type : 'any';
    port.className.split(/\s+/).forEach(function (c) { if (c.indexOf('static-port-' + side + '--') === 0) port.classList.remove(c); });
    port.classList.add('static-port-' + side + '--' + type);
    var ico = q('.ico', port), use = ico && q('use', ico);
    if (ico) ico.setAttribute('class', 'ico-port-' + side + '-' + type + ' ico');
    if (use) use.setAttribute('href', 'icons/icons.svg#port-' + side + '-' + type);
  }
  /* A step as the flow writes it: {"<vocabulary>": {params}} - or a stop for a person,
   * {"gate": "question"} / {"review": ...}, which is no vocabulary and has no ports to type. */
  function stepOf(entry) {
    var op = Object.keys(entry || {})[0] || '', params = entry ? entry[op] : null, v = OPS[op];
    var asked = typeof params === 'string' ? params : (params && params.prompt) || '';
    var id = params && typeof params === 'object' ? params.id : '';
    return { op: op, name: id || (v && v.label) || (op ? op.charAt(0).toUpperCase() + op.slice(1) : 'Step'),
             says: v ? (v.label + (v.summary ? ': ' + v.summary : '')) : asked };
  }
  var LOOK = { ok: ['green', 'is-done', 'is-active'], done: ['green', 'is-done', 'is-active'],
               failed: ['red', 'is-done', 'is-active'], error: ['red', 'is-done', 'is-active'],
               running: ['green', 'is-busy', 'is-pulse'], active: ['green', 'is-busy', 'is-pulse'], waiting: ['green', 'is-busy', 'is-pulse'] };
  function stepCard(step, status, made) {
    var el = stepSample.cloneNode(true), v = OPS[step.op], look = LOOK[status] || null;
    set(el, ':scope > .body > .name', step.name);
    if (step.says) el.dataset.tooltip = step.says; else delete el.dataset.tooltip;
    var takes = !v ? 'any' : (v.consumes === 'none' || !v.consumes) ? '' : (v.consumes === 'many' && v.input_type === 'image' ? 'image-many' : (v.input_type || 'any'));
    setPort(el, 'in', takes);
    setPort(el, 'out', made || (!v ? 'any' : (v.output_type || 'any')));   // what a run's step really made says more than what its vocabulary may make
    ['is-busy', 'is-done', 'tone-green', 'tone-red', 'tone-pink'].forEach(function (c) { el.classList.remove(c); });
    var dot = q(':scope > .body > .static-dot', el);
    if (dot) { tone(dot, 'static-dot', look ? look[0] : 'gray'); dot.classList.remove('is-pulse', 'is-active'); }
    if (look) {
      el.classList.add(look[1]);
      if (look[1] === 'is-done') el.classList.add('tone-' + look[0]);
      if (dot) dot.classList.add(look[2]);
    }
    return el;
  }
  function showView(view) {
    document.body.dataset.view = view;
    if (view !== 'builder') {
      qa('.content[data-view] .view-tabs .view-tab').forEach(function (t) { t.setAttribute('aria-selected', String(t.dataset.value === view)); });
      if (window.viewTabsPlace) window.viewTabsPlace(false);
      var box = q('.content[data-view="' + view + '"]');
      if (box && window.masonryLayout) qa('.masonry', box).forEach(window.masonryLayout);
    }
  }
  function showSteps(title, cards) {
    if (!column || !stepSample) return false;
    if (headline) headline.textContent = title;
    while (column.firstChild) column.removeChild(column.firstChild);   // the drawn samples, or what was open before
    cards.forEach(function (c) { column.appendChild(c); });
    if (document.body.dataset.view !== 'builder') cameFrom = document.body.dataset.view || 'catalogue';
    showView('builder');
    return true;
  }
  /* What is open stands in the address, and opening is a step in the browser's history:
   * its Back button leads to the list again. (The drawn Back trigger of the screen is
   * switched off in all three views; where it is on, it does the same.) */
  function address(hash) {
    if ((location.hash || '') === (hash || '')) return;
    // the whole address, not the bare hash: the screens set <base href="../">, and a bare
    // "#run=..." would be read from the UI's root - a reload then lands on another page
    var here = location.pathname + location.search;
    try {
      if (hash && !location.hash) history.pushState({ opened: true }, '', here + hash);
      else history.replaceState(hash ? { opened: true } : null, '', here + (hash || ''));
    } catch (e) {}
  }
  async function openFlow(name) {
    clearTimeout(polling);
    await opsLoaded;
    var r = await fetch(SR + '/pipeline/flow/' + encodeURIComponent(name)); if (!r.ok) return false;
    var flow = await r.json();
    if (!showSteps(flow.name || name, (flow.steps || []).map(function (entry) { return stepCard(stepOf(entry), ''); }))) return false;
    address('#flow=' + encodeURIComponent(name));
    return true;
  }
  /* A run names its steps in `plan` (id, vocabulary, what became of it); one that is still
   * on its way is read again every few seconds until it has ended or the view is left. */
  async function openRun(id) {
    clearTimeout(polling);
    await opsLoaded;
    var r = await fetch(SR + '/pipeline/run/' + encodeURIComponent(id)); if (!r.ok) return false;
    var run = await r.json(), plan = run.plan || [];
    var state = run.waiting_gate ? 'waiting' : (run.state || '');
    var made = {};   // step id -> the type of what it made, from the run's log
    (run.steps || []).forEach(function (s) { if (s.step_id && s.out_type) made[s.step_id] = s.out_type; });
    var cards = plan.map(function (p) {
      var v = OPS[p.op], status = p.status || '';
      if (!status && run.current && (run.current === p.id || run.current === p.op)) status = 'running';
      if (p.kind === 'gate' || p.kind === 'review') status = status || (run.waiting_gate ? 'waiting' : '');
      return stepCard({ op: p.op || p.kind || '', name: p.id || (v && v.label) || p.op || p.kind || 'Step',
                        says: v ? (v.label + (v.summary ? ': ' + v.summary : '')) : '' }, status, made[p.id]);
    });
    var title = (run.pipeline || id) + ' · ' + when(run.ts) + (state ? ' · ' + state : '');
    if (!showSteps(title, cards)) return false;
    address('#run=' + encodeURIComponent(id));
    var over = { done: 1, failed: 1, cancelled: 1, finished: 1 };
    if (!over[state]) {
      polling = setTimeout(function () {
        if (document.body.dataset.view === 'builder' && location.hash === '#run=' + encodeURIComponent(id)) openRun(id);
      }, 2500);
    }
    return true;
  }
  function closeOpen() {
    clearTimeout(polling);
    if (history.state && history.state.opened && history.length > 1) { history.back(); return; }   // the list is one step back
    address('');
    showView(cameFrom || 'catalogue');
  }
  document.addEventListener('click', function (e) {
    if (!e.target.closest) return;
    var card = e.target.closest('.content[data-view=catalogue] .masonry .card-tile[data-flow]');
    if (card) { openFlow(card.dataset.flow); return; }
    var row = e.target.closest('.content[data-view=runs] .list-row[data-run]');
    if (row && !e.target.closest('.ico-drag, button, a')) { openRun(row.dataset.run); return; }
    var back = e.target.closest('.page > .main > .row > .body > .header > .trigger');
    if (back && back.textContent.trim().toLowerCase() === 'back' && document.body.dataset.view === 'builder') closeOpen();
  });
  function openFromAddress() {
    var m = /^#(flow|run)=(.+)$/.exec(location.hash || '');
    if (!m) {   // nothing is named any more: the browser went back to the list
      if (document.body.dataset.view === 'builder') { clearTimeout(polling); showView(cameFrom || 'catalogue'); }
      return;
    }
    var what = decodeURIComponent(m[2]);
    cameFrom = m[1] === 'run' ? 'runs' : 'catalogue';
    (m[1] === 'run' ? openRun(what) : openFlow(what)).then(function (ok) { if (!ok) address(''); });
  }
  window.addEventListener('hashchange', openFromAddress);
  window.addEventListener('popstate', openFromAddress);

  async function load() {
    try {
      var both = await Promise.all([fetch(SR + '/pipeline/flows'), fetch(SR + '/pipeline/runs')]);
      var flows = both[0].ok ? ((await both[0].json()).flows || []) : [];
      var runs = both[1].ok ? ((await both[1].json()).runs || []) : [];
      if (both[0].ok) fillCatalogue(flows, runs);
      if (both[1].ok) fillRuns(runs);
    } catch (err) { console.warn('flows: could not load', err); }
  }
  load();
  openFromAddress();
})();
