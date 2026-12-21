/* The flows screen (next/flows.html), first slice: the catalogue shows the real flows as
 * cards in the masonry, the runs view shows the real runs as rows of the list.
 *
 * Nothing here draws: the card and the row are the samples the designer drew in Penpot
 * (cloned once, then the drawn samples go), the look is the compiled CSS, the columns
 * and the view switch are base.js. This file only moves data into that markup:
 * GET /sr/pipeline/flows and GET /sr/pipeline/runs through the pilot (API_BASE and the
 * token wrapper come from js/auth.js).
 *
 * Second slice: a card opens its flow, a row its run, in the third view (`builder`). That
 * view holds the chain of the lab (js/vocab-lab.js): the flow's steps as the drawn
 * vocabularies, carried, reordered and opened as there, with the Builder / Runner switch
 * in the header. A run shows the flow it ran with what became of each step (busy, done,
 * failed, a stop that waits) and what it made, and is read again while it runs.
 * Saving the chain and starting a run from it are the slices after this one.
 * The address says what is open (#flow=<name>, #run=<id>), so a reload or a link lands on
 * it again, and the browser's Back leads to the list one came from. */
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

  /* ── a flow or a run, opened: the builder view holds the chain ─────────────
   * The chain, the sidebar of vocabularies and what a step does when it is carried, opened
   * or run are the lab's (js/vocab-lab.js, css/vocab-lab.css - built and tried out on
   * vocab-lab.html). This screen is its host: the body is the lab, the builder view's
   * scrolling content its canvas, the header holds the Builder / Runner switch. The lab is
   * fetched when the first flow or run is opened. A flow is loaded into the chain; a run
   * shows the flow it ran, each step in the state the run left it in, with what it made.
   *
   * Not here yet: saving the chain as the flow, and starting a run from it. */
  var bodyBox = q('.page > .main > .row > .body'), builder = q('.content[data-view=builder]');
  var board = builder && q(':scope > .board', builder), headline = board && q(':scope > .h1', board);
  var cameFrom = 'catalogue', polling = null, labReady = null, open = null, FLOWS = {};   // FLOWS: the names of the saved flows   // open: {flow} or {run, sig: what the chain was built from}

  function script(src) {
    return new Promise(function (ok, no) {
      var s = document.createElement('script');
      s.src = src; s.async = false;
      s.onload = ok; s.onerror = function () { no(new Error('could not load ' + src)); };
      document.head.appendChild(s);
    });
  }
  function lab() {
    if (labReady) return labReady;
    if (!bodyBox || !board) return (labReady = Promise.reject(new Error('the screen has no builder view')));
    var css = document.createElement('link');
    css.rel = 'stylesheet'; css.href = 'css/vocab-lab.css';
    document.head.appendChild(css);
    // the places the lab looks for: its root, its canvas, the chain, the sidebar's box, the switch's box
    bodyBox.classList.add('lab', 'lab--hosted', 'lab-main');
    bodyBox.dataset.vocabs = 'open'; bodyBox.dataset.mode = 'space';
    builder.classList.add('lab-canvas');
    qa(':scope > .cards', board).forEach(function (drawn) { drawn.classList.add('lab-out'); });   // the drawn samples of steps give way to the chain
    var make = function (tag, cls, into) { var el = document.createElement(tag); el.className = cls; into.appendChild(el); return el; };
    make('div', 'lab-chain', board);
    make('div', 'lab-grip', make('aside', 'lab-vocabs', bodyBox));
    // The sidebar stands under the icon column like one more of its entries: below the
    // last one, by the column's own gap. An open panel (bucket, feedback) makes the column
    // longer, its holder grows in motion and entries come and go - each of that is seen.
    var icons = q('.page > .main > .row > .iconsright');
    if (icons && 'ResizeObserver' in window) {
      var under = function () {
        var last = icons.lastElementChild; if (!last) return;
        var gap = parseFloat(getComputedStyle(icons).rowGap) || 0;
        var top = last.getBoundingClientRect().bottom - bodyBox.getBoundingClientRect().top + gap;
        bodyBox.style.setProperty('--lab-vocabs-top', Math.round(top) + 'px');
      };
      var sizes = new ResizeObserver(under);
      var entries = function () { sizes.disconnect(); sizes.observe(bodyBox); qa(':scope > *', icons).forEach(function (el) { sizes.observe(el); }); under(); };
      new MutationObserver(entries).observe(icons, { childList: true });
      entries();
    }
    make('div', 'lab-switch', q(':scope > .header', bodyBox));
    labReady = (window.vocabForm ? Promise.resolve() : script('js/vocab-form.js'))
      .then(function () { return script('js/vocab-lab.js'); })
      .then(function () {
        return new Promise(function (ok, no) {
          if (bodyBox.dataset.ready === 'true') return ok();
          document.addEventListener('lab-ready', ok, { once: true });
          setTimeout(function () { no(new Error('the chain did not start')); }, 15000);
        });
      })
      .then(function () { window.vocabLab.host({ mode: onMode, decide: onDecide }); return window.vocabLab; });
    return labReady;
  }
  function showOpen(title) {
    if (headline) headline.textContent = title;
    if (document.body.dataset.view !== 'builder') cameFrom = document.body.dataset.view || 'catalogue';
    showView('builder');
    window.vocabLab.measure();   // the canvas has a size only now
  }
  // an address of this machine by another name (mora02.local) is the same file here
  function sameOrigin(url) {
    try { var u = new URL(url); return u.port === location.port && location.port ? location.origin + u.pathname + u.search : url; }
    catch (e) { return url; }
  }

  async function openFlow(name) {
    clearTimeout(polling);
    var L = await lab();
    var r = await fetch(SR + '/pipeline/flow/' + encodeURIComponent(name)); if (!r.ok) return false;
    var flow = await r.json();
    L.load(flow);
    L.mode('builder');
    open = { flow: flow.name || name };
    showOpen(flow.name || name);
    address('#flow=' + encodeURIComponent(name));
    return true;
  }

  /* What a run says about each step of the chain. The run's plan lists its steps with what
   * became of them (a vocabulary: ok, failed, cancelled, running, pending; a stop for a
   * person: answered, waiting, pending); a `review` stands in it as two entries, the notice
   * that is sent and the stop. So the chain's steps are found by their id, its stops in
   * the order they come. */
  var STATE_OF = { ok: 'done', failed: 'failed', running: 'busy', answered: 'done', waiting: 'busy' };
  function statesOf(run, steps) {
    var plan = run.plan || [], byId = {}, gates = plan.filter(function (p) { return p.kind === 'gate'; }), made = {};
    plan.forEach(function (p) { if (p.kind !== 'gate') byId[p.id] = p; });
    (run.steps || []).forEach(function (s) {
      if (!s.step_id) return;
      made[s.step_id] = { error: s.error || '',
        made: s.url ? { url: sameOrigin(s.url), type: s.out_type || '' } : (typeof s.out === 'string' && s.out && s.out.indexOf('asset://') !== 0) ? { text: s.out } : null };
    });
    return steps.map(function (step) {
      var p = step.gate ? gates.shift() : byId[step.id], did = (!step.gate && made[step.id]) || {};
      return { state: (p && STATE_OF[p.status]) || 'idle', made: did.made || null, error: did.error || '' };
    });
  }
  // the flow a run ran, as far as the run itself tells it: its steps by vocabulary and id
  function flowOfPlan(run) {
    var steps = [];
    (run.plan || []).forEach(function (p) {
      var entry = {};
      if (p.kind === 'gate') entry.gate = p.prompt || '';
      else if (/_send$/.test(p.id) && p.op === 'notify') return;   // the notice of a review: part of the stop that follows
      else entry[p.op || 'step'] = { id: p.id };
      steps.push(entry);
    });
    return { name: run.pipeline || run.run_id, steps: steps };
  }
  /* A run is shown on the flow it ran: the run's own record of it (`spec`, written when it
   * started), so every step holds the values it really ran on. A run whose record is not
   * there (an older script-runner) falls back to the flow as it is saved now, where its
   * steps are still the run's, and else to the bare list of the run's plan. One that is
   * still on its way is read again every few seconds until it has ended or the view is left;
   * the chain is built once, so a step that was opened stays open. */
  async function openRun(id) {
    clearTimeout(polling);
    var L = await lab();
    var r = await fetch(SR + '/pipeline/run/' + encodeURIComponent(id)); if (!r.ok) return false;
    var run = await r.json(), bare = flowOfPlan(run);
    var sig = bare.steps.map(function (e) { var k = Object.keys(e)[0]; return k === 'gate' ? 'gate' : k + ':' + e[k].id; }).join('|');
    var signed = function () { return L.chain().map(function (s) { return s.op === 'gate' ? 'gate' : s.op + ':' + s.id; }).join('|') === sig; };
    if (!open || open.run !== id || open.sig !== sig) {
      var flow = run.spec && run.spec.steps ? run.spec : null;
      if (!flow && run.pipeline && FLOWS[run.pipeline]) {
        try { var f = await fetch(SR + '/pipeline/flow/' + encodeURIComponent(run.pipeline)); if (f.ok) flow = await f.json(); } catch (err) { flow = null; }
      }
      if (flow) L.load(flow);
      if (!flow || !signed()) L.load(bare);   // the chain has to be the run's: the same vocabularies under the same ids
      open = { run: id, sig: sig };
    }
    L.mode('runner');
    var state = run.waiting_gate ? 'waiting' : (run.state || '');
    open.state = state; open.data = run;
    showOpen((run.pipeline || id) + ' · ' + when(run.ts) + (state ? ' · ' + state : ''));
    L.show(statesOf(run, L.chain().map(function (s) { return { id: s.id, gate: s.op === 'gate' }; })));
    address('#run=' + encodeURIComponent(id));
    var over = { done: 1, failed: 1, cancelled: 1, finished: 1 };
    if (!over[state]) {
      polling = setTimeout(function () {
        if (document.body.dataset.view === 'builder' && open && open.run === id) openRun(id);
      }, 2500);
    }
    return true;
  }
  /* The switch in the header. Runner on an opened run shows the run again; on a flow it
   * shows the chain at rest and nothing can be changed (a run is not started from here yet).
   * Builder gives every step its resting look back: the flow, to be changed. */
  function onMode(mode) {
    clearTimeout(polling);
    if (mode === 'runner' && open && open.run) openRun(open.run);
  }
  /* A run that waits at a stop is decided where it stands: the decision goes the way of
   * the inbox (Pilot files every waiting run there and resumes it). */
  async function onDecide(approved) {
    if (!open || !open.run) return;
    try {
      var list = await fetch(API_BASE + '/inbox'); if (!list.ok) throw new Error('inbox: HTTP ' + list.status);
      var item = ((await list.json()).items || []).filter(function (it) { return it.run_id === open.run; })[0];
      if (!item) throw new Error('this run is not waiting in the inbox');
      // a stop that asks for more than yes or no (a text to go on with) is answered in the inbox
      var props = (item.response_schema && item.response_schema.properties) || {}, keys = Object.keys(props);
      if (keys.length > 1) throw new Error('this stop asks for more than yes or no: answer it in the inbox');
      var body = keys.length === 1 && props[keys[0]].type === 'boolean' ? { response: {} } : { approve: approved };
      if (body.response) body.response[keys[0]] = approved;
      var sent = await fetch(API_BASE + '/inbox/' + encodeURIComponent(item.id) + '/resolve',
        { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
      if (!sent.ok) throw new Error('HTTP ' + sent.status);
      openRun(open.run);
    } catch (err) {
      if (headline) headline.textContent = (open.data && open.data.pipeline || open.run) + ' · ' + err.message;
    }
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
      if (document.body.dataset.view === 'builder') { clearTimeout(polling); open = null; showView(cameFrom || 'catalogue'); }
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
      flows.forEach(function (f) { FLOWS[f.name] = true; });
      if (both[0].ok) fillCatalogue(flows, runs);
      if (both[1].ok) fillRuns(runs);
    } catch (err) { console.warn('flows: could not load', err); }
  }
  load();
  openFromAddress();
})();
