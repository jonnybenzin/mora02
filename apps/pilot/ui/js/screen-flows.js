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
  var catalogue = q('.content[data-view=catalogue]'), runsView = q('.content[data-view=runs]'), inboxView = q('.content[data-view=inbox]');

  function set(el, sel, text) { var n = q(sel, el); if (n) n.textContent = text == null ? '' : String(text); return n; }
  function when(ts) {
    if (!ts) return '';
    var d = new Date(ts); if (isNaN(d)) return String(ts);
    var p = function (n) { return String(n).padStart(2, '0'); };
    return p(d.getDate()) + '/' + p(d.getMonth() + 1) + '/' + d.getFullYear() + ' ' + p(d.getHours()) + ':' + p(d.getMinutes());
  }

  /* the filter bars (js/filter-bar.js); what they say is asked when a list is drawn */
  function barOf(view, search, change) { var root = view && q('.filter-bar', view); return root && window.filterBar(root, { search: search, change: change }); }
  var flowBar = barOf(catalogue, 'Search flows', function () { drawCatalogue(); }), flowTags = flowBar && flowBar.chips({ list: [['', 'All Flows']] });

  /* catalogue: one card per flow, the badge counts its runs; the chips are the tags that
   * more than one flow carries, the commonest first */
  var card = null;   // the drawn card, read once before the first fill
  var shelf = [[], []];   // the flows and the runs the catalogue was filled with
  function fillCatalogue(flows, runs) {
    shelf = [flows, runs]; var n = {}; flows.forEach(function (f) { (f.tags || []).forEach(function (t) { n[t] = (n[t] || 0) + 1; }); });
    if (flowTags) flowTags.fill([['', 'All Flows']].concat(Object.keys(n).filter(function (t) { return n[t] > 1; }).sort(function (a, b) { return n[b] - n[a] || a.localeCompare(b); }).map(function (t) { return [t, t]; })));
    drawCatalogue();
  }
  function drawCatalogue() {
    var runs = shelf[1], tag = flowTags ? flowTags.value() : '', ws = flowBar ? flowBar.words() : [];
    var flows = shelf[0].filter(function (f) { var hay = window.filterBar.fold([f.name, f.description, (f.tags || []).join(' ')].join(' ')); return (!tag || (f.tags || []).indexOf(tag) >= 0) && ws.every(function (w) { return hay.indexOf(w) >= 0; }); });
    var m = catalogue && q('.masonry', catalogue); if (!m) return;
    var samples = qa('.card-tile', m);
    var tpl = card = card || samples.length && samples.slice().sort(function (a, b) { return b.children.length - a.children.length; })[0].cloneNode(true);   // the fullest sample has every part
    if (!tpl) return;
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
    nothing(m, shelf[0].length && !flows.length ? 'No flow fits this choice.' : '');
  }

  /* runs: one row per run, newest first as the API lists them; the badge says the state.
   * The drawing holds one sample row per state; what a state looks like (tone, active) is
   * its sample's badge as drawn and is taken from there, never said here. LABEL is the one
   * thing this file knows: which drawn label stands for which state of the engine
   * (mora02_core/pipeline/runstate.py). A state without a sample gets the look of the
   * first sample and its own name. The filter chips carry the same labels. */
  var LABEL = { running: 'running', paused: 'paused', done: 'finished', failed: 'failed', cancelled: 'canceled', stale: 'stale', queued: 'queued' };
  var drawn = null;   // {row, divider, badges: {label: badge}} - the samples, read once before the first fill
  function key(text) { return String(text || '').trim().toLowerCase(); }
  function stateOf(r) { return r.waiting_gate ? 'paused' : (r.state || (r.failed ? 'failed' : (r.active ? 'running' : 'done'))); }
  function listIn(view) { return view && qa('.list', view).filter(function (l) { return q(':scope > .list-row, :scope > .static-divider', l); })[0]; }
  function runList() { return listIn(runsView); }
  var runBar = barOf(runsView, 'Search runs', function () { filterRuns(); }), runFlows = runBar && runBar.pull(0, 'Flow', [['', 'All flows']]);
  var runStates = runBar && runBar.chips({ of: function (word) { return Object.keys(LABEL).filter(function (st) { return LABEL[st] === word; })[0]; } });
  function fillRuns(runs) {
    // the drawing has a frame `list` holding the list copy: the one that holds the rows is the list
    var list = runList(); if (!list) return;
    if (!drawn) {
      var rows = qa(':scope > .list-row', list), dividers = qa(':scope > .static-divider', list);
      if (!rows.length) return;
      drawn = { row: rows[0].cloneNode(true), divider: dividers.length ? dividers[0].cloneNode(true) : null, badges: {}, first: null };
      rows.forEach(function (r) {
        var b = q('.static-badge', r); if (!b) return;
        drawn.badges[key(b.textContent)] = b.cloneNode(true);
        drawn.first = drawn.first || drawn.badges[key(b.textContent)];
      });
    }
    while (list.firstChild) list.removeChild(list.firstChild);
    if (drawn.divider) list.appendChild(drawn.divider.cloneNode(true));
    runs.forEach(function (r) {
      var el = drawn.row.cloneNode(true), state = stateOf(r);
      el.dataset.run = r.run_id; el.dataset.state = state; el.dataset.flow = r.pipeline || r.run_id;
      var badge = q('.static-badge', el), sample = drawn.badges[LABEL[state] || state];
      if (badge) {
        var look = (sample || drawn.first).cloneNode(true);
        if (!sample) set(look, '.label', state);
        badge.parentNode.replaceChild(look, badge);
      }
      set(el, ':scope > .title', r.pipeline || r.run_id);
      var step = (r.current && (r.current.id || r.current.op)) || r.last_op || '';   // `current` is the step's record
      var count = (r.steps_total ? (r.steps_done || 0) + '/' + r.steps_total : (r.steps_done || 0)) + ' steps';
      set(el, ':scope > .text', step ? step + ' · ' + count : count);
      set(el, ':scope > .meta', when(r.ts) + (r.trigger ? ' · ' + r.trigger : ''));
      // the sample's picture is the drawing's, not this run's: the place stays, empty, until
      // the list of runs says what a run made (its detail does; the list does not yet)
      var thumb = q(':scope > .static-thumb, :scope > .media', el); if (thumb) { thumb.style.backgroundImage = 'none'; }
      list.appendChild(el);
      if (drawn.divider) list.appendChild(drawn.divider.cloneNode(true));
    });
    if (runFlows) { var names = runs.map(function (r) { return r.pipeline; }).filter(function (n, i, l) { return n && l.indexOf(n) === i; }).sort(); runFlows.fill([['', 'All flows']].concat(names.map(function (n) { return [n, n]; })), runFlows.value()); }
    filterRuns();
  }
  /* inbox: the runs that wait for a person, as rows like the runs' - what is asked in the
   * place of the step, and a picture of what it is about. A click opens the run, where it is
   * decided. Read again whenever the view comes up; what the tab saw last stands until then. */
  var INBOX = 'flows_inbox', inboxList = listIn(inboxView), inboxKnown = null;
  function fillInbox(items) {
    var text = JSON.stringify(items); if (!inboxList || !drawn || text === inboxKnown) return;
    inboxKnown = text;
    inboxList.textContent = '';
    if (!items) return;   // not asked yet: neither the samples nor "nothing"
    if (!items.length) { var none = document.createElement('span'); none.className = 'typo-small'; none.style.color = 'var(--ink-tertiary)'; none.textContent = 'Nothing is waiting for you.'; inboxList.appendChild(none); return; }
    if (drawn.divider) inboxList.appendChild(drawn.divider.cloneNode(true));
    items.forEach(function (item) {
      var el = drawn.row.cloneNode(true), badge = q('.static-badge', el), paused = drawn.badges[LABEL.paused];
      if (item.run_id) el.dataset.run = item.run_id;
      if (badge && paused) badge.parentNode.replaceChild(paused.cloneNode(true), badge);
      set(el, ':scope > .title', item.title || 'Untitled');
      set(el, ':scope > .text', item.prompt || '');
      set(el, ':scope > .meta', item.created_at ? when(item.created_at * 1000) : '');
      window.inboxFace(q(':scope > .static-thumb, :scope > .media', el), item);
      inboxList.appendChild(el);
      if (drawn.divider) inboxList.appendChild(drawn.divider.cloneNode(true));
    });
  }
  function loadInbox() {
    if (!inboxList || !window.inboxItems) return;
    window.inboxItems().then(function (items) {
      fillInbox(items); try { sessionStorage.setItem(INBOX, JSON.stringify(items)); } catch (e) { /* full or off */ }
    }, function (err) { console.warn('flows: the inbox could not be read', err); });
  }
  document.addEventListener('tab-change', function (e) {
    var v = e.detail && e.detail.value;
    if (v === 'inbox') loadInbox(); else if (location.hash === '#inbox') address('');
  });

  /* The filter bar of the runs: the chips carry the states' labels (any other shows all), the
   * pulldown names the flows that have run. A row that does not count is not there, with the
   * divider that follows it. */
  function filterRuns() {
    var list = runList(); if (!list || !runBar) return;
    var want = runStates.value(), flow = runFlows.value(), ws = runBar.words(), left = 0;
    qa(':scope > .list-row', list).forEach(function (row) {
      var hay = window.filterBar.fold(row.dataset.flow + ' ' + row.textContent);
      var out = (!!want && row.dataset.state !== want) || (!!flow && row.dataset.flow !== flow) || !ws.every(function (w) { return hay.indexOf(w) >= 0; });
      if (!out) left++;
      row.classList.toggle('is-hidden', out);   // the compiler's own class for what is not shown
      var div = row.nextElementSibling; if (div && div.classList.contains('static-divider')) div.classList.toggle('is-hidden', out);
    });
    nothing(list, !left && q(':scope > .list-row', list) ? 'No run fits this choice.' : '');
  }
  function nothing(box, text) {   // one line under a list that the filters emptied
    var p = box.nextElementSibling; if (!p || !p.classList.contains('none')) { if (!text) return; p = document.createElement('p'); p.className = 'none typo-small'; p.style.cssText = 'margin:0;color:var(--ink-secondary)'; p.setAttribute('role', 'status'); box.parentNode.insertBefore(p, box.nextSibling); }
    p.textContent = text; p.classList.toggle('is-hidden', !text);
  }

  /* ── a flow or a run, opened: the builder view holds the chain ─────────────
   * The chain, the sidebar of vocabularies and what a step does when it is carried, opened
   * or run are the lab's (js/vocab-lab.js, css/vocab-lab.css - built and tried out on
   * vocab-lab.html). This screen is its host: the body is the lab, the builder view's
   * scrolling content its canvas. The lab is fetched when the first flow or run is opened.
   * A flow is loaded into the chain; a run shows the flow it ran, each step in the state
   * the run left it in, with what it made.
   *
   * The builder view's header is drawn: the flow's name to the left (a title field, written
   * like a step's name), the Builder / Runner switch in the middle, one action to the right.
   * The runner view draws the same header with its own action; here the lab lives in the
   * builder view in both modes, so the Runner's action is taken from that drawing and
   * stands in the place of the Builder's while the Runner is on.
   *   Save Flow  writes the chain under the name in the title (the flow's own name: over
   *              it; another name: a new flow beside it - nothing is deleted from here)
   *   Run Flow   starts the chain as it stands, saved or not, and shows the run */
  var bodyBox = q('.page > .main > .row > .body'), builder = q('.content[data-view=builder]');
  var board = builder && q(':scope > .board', builder);
  var head = bodyBox && q(':scope > .header[data-view="builder"]', bodyBox);
  var titleField = head && q(':scope > .title .input-title-field', head), metaLine = head && q(':scope > .title > .meta', head);
  var actionBox = head && q(':scope > .action', head);
  // the two actions as drawn: the builder's own, and the runner view's from its header
  var ACTIONS = { builder: actionBox && q(':scope > .trigger', actionBox),
                  runner: (function () { var t = bodyBox && q(':scope > .header[data-view="runner"] > .action > .trigger', bodyBox); return t ? t.cloneNode(true) : null; })() };
  if (ACTIONS.builder) ACTIONS.builder.dataset.act = 'save';
  if (ACTIONS.runner) ACTIONS.runner.dataset.act = 'run';
  var descBox = null, descText = null;   // the drawn description above the chain, found when the lab is set up
  var cameFrom = 'catalogue', polling = null, labReady = null, open = null, FLOWS = {};   // FLOWS: the names of the saved flows   // open: {flow: its saved name or null, spec: what was loaded, run: the run that is shown or null, sig, state}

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
    // The drawn samples of steps give way to the chain. What is drawn above them stays: the
    // flow's description (a frame named `description`; `decription` as it was first drawn).
    var DESC = ':scope > .cards > .column > :is(.description, .decription)';
    qa(':scope > .cards', board).forEach(function (drawn) {
      if (!q(':scope > .column > :is(.description, .decription)', drawn)) { drawn.classList.add('lab-out'); return; }
      drawn.classList.add('lab-above');
      qa(':scope > .column > *', drawn).forEach(function (part) { if (!part.matches('.description, .decription')) part.classList.add('lab-out'); });
    });
    descBox = q(DESC, board);
    descText = descBox && q(':scope > :is(.description, .decription), :scope > .text', descBox);
    if (descText) {
      descText.setAttribute('role', 'textbox'); descText.setAttribute('aria-label', 'Description'); descText.setAttribute('aria-multiline', 'true');
      descText.addEventListener('keydown', function (e) { if (e.key === 'Escape') { e.preventDefault(); descText.textContent = descText.dataset.before || ''; descText.blur(); } });
      descText.addEventListener('focus', function () { descText.dataset.before = descText.textContent; });
      // what is pasted comes as plain text; a browser that knows no plaintext-only field would take the markup along
      descText.addEventListener('paste', function (e) {
        if (descText.contentEditable === 'plaintext-only') return;
        e.preventDefault(); document.execCommand('insertText', false, (e.clipboardData || window.clipboardData).getData('text'));
      });
    }
    var make = function (tag, cls, into) { var el = document.createElement(tag); el.className = cls; into.appendChild(el); return el; };
    make('div', 'lab-chain', board);
    make('div', 'lab-grip', make('aside', 'lab-vocabs', bodyBox));
    // The sidebar stands under the icon column like one more of its entries: below the
    // last one, by the column's own gap; entries come and go. An open panel (bucket, feedback)
    // lies over the page, this sidebar included: it stays where it is and as open as it is.
    var icons = q('.page > .main > .row > .iconsright');
    if (icons && 'ResizeObserver' in window) {
      var under = function () {
        var last = icons.lastElementChild; if (!last || icons.classList.contains('has-panel-open')) return;
        var gap = parseFloat(getComputedStyle(icons).rowGap) || 0;
        var top = last.getBoundingClientRect().bottom - bodyBox.getBoundingClientRect().top + gap;
        bodyBox.style.setProperty('--lab-vocabs-top', Math.round(top) + 'px');
      };
      var sizes = new ResizeObserver(under);
      var entries = function () { sizes.disconnect(); sizes.observe(bodyBox); qa(':scope > *', icons).forEach(function (el) { sizes.observe(el); }); under(); };
      new MutationObserver(entries).observe(icons, { childList: true });
      entries();
      // the sidebar, opened, sends an open panel back to its icon: it would lie under it
      new MutationObserver(function () {
        if (bodyBox.dataset.vocabs === 'open' && window.iconPanels && window.iconPanels.anyOpen()) window.iconPanels.closeAll();
      }).observe(bodyBox, { attributes: true, attributeFilter: ['data-vocabs'] });
    }
    // the drawn switch is the lab's: its box carries the name the lab listens under
    var switchBox = head && q(':scope > .switch', head);
    if (switchBox) switchBox.classList.add('lab-switch'); else make('div', 'lab-switch', q(':scope > .header', bodyBox));
    labReady = (window.vocabForm ? Promise.resolve() : script('js/vocab-form.js'))
      .then(function () { return script('js/pixel-ports.js').catch(function (e) { console.warn('flows: the ports stay empty', e); }); })
      .then(function () { return script('js/vocab-lab.js'); })
      .then(function () {
        return new Promise(function (ok, no) {
          if (bodyBox.dataset.ready === 'true') return ok();
          document.addEventListener('lab-ready', ok, { once: true });
          setTimeout(function () { no(new Error('the chain did not start')); }, 15000);
        });
      })
      .then(function () { return window.pixelPorts && window.pixelPorts.ready; })   // the chain does not change its spacing under a flow
      .then(function () { window.vocabLab.host({ mode: onMode, decide: onDecide }); return window.vocabLab; });
    return labReady;
  }
  /* The header of what is open: its name in the title field, a line about it below. A run
   * is not renamed and not saved: its name is read only. */
  function slug(text) {   // a flow's name is its file's name: lowercase letters, digits, dashes
    return String(text || '').toLowerCase().trim().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 64);
  }
  function say(text) { if (metaLine) metaLine.textContent = text || ''; }
  function action(mode) {
    var want = ACTIONS[mode === 'runner' ? 'runner' : 'builder']; if (!actionBox || !want) return;
    var now = q(':scope > .trigger', actionBox);
    if (now !== want) { if (now) actionBox.replaceChild(want, now); else actionBox.appendChild(want); }
    // Save belongs to the Builder and is always there. Run starts the chain as it stands,
    // again and again; only while a run of it is still on its way there is nothing to start.
    want.disabled = mode === 'runner' && !!(open && open.run && !OVER[open.state || '']);
  }
  /* The description stands above the chain, in the frame drawn for it: written in the
   * Builder on a flow, read otherwise; without a text and nothing to write it is not there. */
  function describe(text, writable) {
    if (!descBox || !descText) return;
    descText.textContent = text || '';
    descText.contentEditable = writable ? 'plaintext-only' : 'false';
    if (writable && descText.contentEditable !== 'plaintext-only') descText.contentEditable = 'true';
    descText.dataset.placeholder = writable ? 'Describe what this flow does…' : '';
    // nothing to read and nothing to write: the whole frame is out, with the room it takes
    descBox.closest('.cards').classList.toggle('lab-out', !writable && !text);
  }
  function stepsOf(spec) { var n = (spec && spec.steps || []).length; return n + (n === 1 ? ' step' : ' steps'); }
  var OVER = { done: 1, failed: 1, cancelled: 1, finished: 1 };   // a run in one of these has ended
  function showOpen(title, about) {
    if (titleField) {
      titleField.value = title; titleField.dataset.before = title;
      titleField.readOnly = !!(open && open.run);
    }
    say(about);
    action(open && open.run ? 'runner' : 'builder');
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
    open = { flow: flow.name || name, spec: flow };
    describe(flow.description || '', true);
    showOpen(flow.name || name, stepsOf(flow));
    address('#flow=' + encodeURIComponent(name));
    return true;
  }

  /* Create New Flow: the Builder with an empty chain and no name yet. Nothing is written
   * until Save Flow, which asks for the name in the title. */
  async function newFlow() {
    clearTimeout(polling);
    var L = await lab(), flow = { name: '', steps: [] };
    L.load(flow);
    L.mode('builder');
    open = { flow: null, spec: flow };
    describe('', true);
    showOpen('', 'new flow · not saved');
    address('');
    if (titleField) titleField.focus();
  }
  document.addEventListener('click', function (e) {
    // the plus trigger in a list view's headline (drawn once per view that has it)
    var t = e.target.closest && e.target.closest('.content[data-view] > .board > .headline > .trigger--iconlabel');
    if (t && !t.disabled && t.querySelector('use[href$="#plus"]')) newFlow().catch(function (err) { console.warn('new flow failed', err); });
  });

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
        made: s.url ? { url: sameOrigin(s.url), type: s.out_type || '', urls: s.urls && s.urls.length > 1 ? s.urls.map(sameOrigin) : undefined } : (typeof s.out === 'string' && s.out && s.out.indexOf('asset://') !== 0) ? { text: s.out } : null };
    });
    return steps.map(function (step) {
      var p = step.gate ? gates.shift() : byId[step.id], did = (!step.gate && made[step.id]) || {};
      // a stop shows the text as it stands there: whole while it waits, corrected once somebody did
      var said = !step.gate || !p ? null : p.status === 'waiting' ? (run.waiting_gate || {}).text : p.text;
      if (typeof said === 'string') did = { made: { text: said, editable: p.status === 'waiting' } };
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
  function mine_(id) { return open && open.starting === id; }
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
      // The run is shown on its flow, and the flow stays what is open: the Builder leads
      // back to it, to be changed and run again. A run started from here keeps the flow it
      // was started from; one opened from the list brings its own (saved under that name or not).
      var mine = open && open.starting === id;
      // ... and what a run records is the engine's reading of the flow, steps only: the
      // description and the tags are the saved flow's, and a Save after such a run wrote
      // the flow back without them (user 2026-12-21)
      if (!mine && flow && run.pipeline) {
        try {
          var kept = await fetch(SR + '/pipeline/flow/' + encodeURIComponent(run.pipeline));
          if (kept.ok) { kept = await kept.json(); flow = Object.assign({}, kept, { steps: flow.steps }); }
        } catch (err) { /* not in the library: the run's own spec is all there is */ }
      }
      open = { run: id, sig: sig,
               flow: mine ? open.flow : (run.pipeline && FLOWS[run.pipeline] ? run.pipeline : null),
               spec: mine ? open.spec : (flow || { name: run.pipeline || id }) };
    }
    L.mode('runner');
    var state = run.waiting_gate ? 'waiting' : (run.state || '');
    open.state = state; open.data = run;
    describe((open.spec && open.spec.description) || (run.spec && run.spec.description) || '', false);
    showOpen(run.pipeline || id, when(run.ts) + (state ? ' · ' + state : '') + (state === 'queued' && run.ahead ? ', ' + run.ahead + (run.ahead === 1 ? ' run' : ' runs') + ' before it' : ''));
    if (run.args && !mine_(id)) L.given(run.args);   // what this run was given at its start
    L.show(statesOf(run, L.chain().map(function (s) { return { id: s.id, gate: s.op === 'gate' }; })));
    address('#run=' + encodeURIComponent(id));
    if (!OVER[state]) {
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
    if (mode !== 'runner' && open && open.run) {
      // Back in the Builder the chain is the flow again, at rest: what the last run made
      // and what a stop asked to approve are the run's and have no place here.
      var L = window.vocabLab;
      L.show(L.chain().map(function () { return { state: 'idle', made: null, error: '' }; }));
      open.run = null; open.state = ''; open.data = null;
      // a run read from the address may have come before the list of flows: its flow is known by now
      if (!open.flow && open.spec && FLOWS[open.spec.name]) open.flow = open.spec.name;
      if (titleField) titleField.value = open.flow || (open.spec && open.spec.name) || titleField.value;
      say(stepsOf({ steps: L.chain() }));
      address(open.flow ? '#flow=' + encodeURIComponent(open.flow) : '');
    }
    action(mode);
    if (titleField) titleField.readOnly = mode === 'runner';
    if (descText && open) describe(descText.textContent || (open.spec && open.spec.description) || '', mode !== 'runner');
    if (mode === 'runner' && open && !open.run) window.vocabLab.openAsks();   // what the start asks for is seen before it is needed
  }
  /* Writing the flow's name, as a step's name is written (js/vocab-lab.js): Enter leaves
   * the field, Escape brings back the name it had, leaving tidies what was typed - here
   * into a name a file can have. */
  if (titleField) {
    titleField.addEventListener('focus', function () { titleField.dataset.before = titleField.value; });
    titleField.addEventListener('keydown', function (e) {
      if (e.key === 'Enter') { e.preventDefault(); titleField.blur(); }
      if (e.key === 'Escape') { e.preventDefault(); titleField.value = titleField.dataset.before || ''; titleField.blur(); }
    });
    titleField.addEventListener('blur', function () {
      titleField.value = slug(titleField.value) || titleField.dataset.before || '';
    });
  }
  // the chain as a flow: what was loaded (its description, its tags) with the steps as they stand
  function specNow() {
    var spec = {}, was = (open && open.spec) || {};
    Object.keys(was).forEach(function (k) { spec[k] = was[k]; });
    spec.name = slug(titleField && titleField.value) || was.name || '';
    if (descText) { var told = descText.textContent.trim(); if (told || 'description' in was) spec.description = told; }
    spec.steps = window.vocabLab.flow();
    return spec;
  }
  async function reply(r) {
    var d = await r.json().catch(function () { return {}; });
    if (!r.ok) throw new Error(typeof d.detail === 'string' ? d.detail : (d.error || ('HTTP ' + r.status)));
    return d;
  }
  async function saveFlow() {
    if (!open) return;
    var spec = specNow(); if (!spec.name) { say('The flow needs a name.'); return; }
    var own = spec.name === open.flow;
    try {
      await reply(await fetch(SR + '/pipeline/flow/' + encodeURIComponent(spec.name) + (own ? '?overwrite=true' : ''),
        { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(spec) }));
      FLOWS[spec.name] = true;
      open = { flow: spec.name, spec: spec };
      address('#flow=' + encodeURIComponent(spec.name));
      say(stepsOf(spec) + ' · saved ' + when(new Date()) + (own ? '' : ' as a new flow'));
      load();   // the catalogue behind shows it
    } catch (err) { say('Not saved: ' + err.message); }
  }
  /* Run Flow: the chain as it stands is started through Pilot (which files a run that stops
   * for a person in the inbox). The call only answers when the run is over or waits, so the
   * run is named here and shown at once; what the call says in the end matters only when
   * the run never started. */
  function newRunId() {   // YYYYMMDD_HHMMSS_<8 hex>, as the runner makes them
    var d = new Date(), two = function (n) { return (n < 10 ? '0' : '') + n; }, hex = '';
    var bytes = new Uint8Array(4); window.crypto.getRandomValues(bytes);
    for (var i = 0; i < bytes.length; i++) hex += (bytes[i] < 16 ? '0' : '') + bytes[i].toString(16);
    return '' + d.getFullYear() + two(d.getMonth() + 1) + two(d.getDate()) + '_' + two(d.getHours()) + two(d.getMinutes()) + two(d.getSeconds()) + '_' + hex;
  }
  async function runFlow() {
    if (!open) return;
    var spec = specNow(), id = newRunId(), btn = ACTIONS.runner, asked = window.vocabLab.asked();
    if (asked.missing.length) {   // a flow that asks for something at its start gets it first
      window.vocabLab.openAsks(asked.missing);
      say('Fill in what this flow asks for, then run it.');
      return;
    }
    if (btn) btn.disabled = true;
    clearTimeout(polling);
    // what is started is the chain as it stands: it stays the flow that is open, the run is shown on it
    open.spec = spec; open.starting = id; open.run = null; open.sig = '';
    say('Starting…');
    fetch(API_BASE + '/pipeline/run', { method: 'POST', headers: { 'Content-Type': 'application/json' },
                                        body: JSON.stringify({ spec: spec, title: spec.name, run_id: id, args: asked.args }) })
      .then(reply).catch(function (err) { if (open && open.starting === id && open.run !== id) { say('Not started: ' + err.message); if (btn) btn.disabled = false; } });
    // the run's record is written when it starts: a moment, then it can be shown
    for (var tries = 0; tries < 10; tries++) {
      await new Promise(function (ok) { setTimeout(ok, 700); });
      if (!open || open.starting !== id) return;   // something else was opened or started meanwhile
      if (await openRun(id).catch(function () { return false; })) return;
    }
    if (btn) btn.disabled = false;
  }
  document.addEventListener('click', function (e) {
    var act = e.target.closest && e.target.closest('.page > .main > .row > .body > .header > .action > .trigger'); if (!act || act.disabled) return;
    if (act.dataset.act === 'save') saveFlow(); else if (act.dataset.act === 'run') runFlow();
  });
  /* A run that waits at a stop is decided where it stands: the decision goes the way of
   * the inbox (Pilot files every waiting run there and resumes it). */
  async function onDecide(approved, text) {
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
      if (approved && text != null) body.text = text;   // corrected where it stood
      var sent = await fetch(API_BASE + '/inbox/' + encodeURIComponent(item.id) + '/resolve',
        { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
      if (!sent.ok) throw new Error('HTTP ' + sent.status);
      if (window.inboxNews) window.inboxNews();   // one less that waits
      openRun(open.run);
    } catch (err) {
      say(err.message);
    }
  }
  function showView(view) {
    window.viewTurn(view);
    if (view === 'inbox') loadInbox();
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
      if (hash && (!location.hash || location.hash === '#inbox')) history.pushState({ opened: true }, '', here + hash);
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
    var row = e.target.closest('.content[data-view=runs] .list-row[data-run], .content[data-view=inbox] .list-row[data-run]');
    if (row && !e.target.closest('.ico-drag, button, a')) { openRun(row.dataset.run); return; }
    var back = e.target.closest('.page > .main > .row > .body > .header > .trigger');
    if (back && back.textContent.trim().toLowerCase() === 'back' && document.body.dataset.view === 'builder') closeOpen();
  });
  function openFromAddress() {
    if (location.hash === '#inbox') { clearTimeout(polling); open = null; showView('inbox'); return; }   // "See all" of the inbox panel
    var m = /^#(flow|run)=(.+)$/.exec(location.hash || '');
    if (!m) {   // nothing is named any more: the browser went back to the list
      if (document.body.dataset.view === 'builder') { clearTimeout(polling); open = null; showView(cameFrom || 'catalogue'); }
      return;
    }
    var what = decodeURIComponent(m[2]);
    cameFrom = m[1] === 'run' ? 'runs' : 'catalogue';
    var again = m[1] === 'run' && open && open.run === what;   // asked for once more: what waits is brought back into view
    (m[1] === 'run' ? openRun(what) : openFlow(what)).then(function (ok) { if (!ok) address(''); else if (again) window.vocabLab.toGate(); });
  }
  window.addEventListener('hashchange', openFromAddress);
  window.addEventListener('popstate', openFromAddress);

  /* What the tab last knew stands at once, before the first paint, instead of the drawing's
   * sample cards; the answer is drawn only when it says something else (user 2026-12-23). */
  var KEEP = 'flows_lists', known = '';
  function show(flows, runs) {
    var text = JSON.stringify([flows, runs]); if (text === known) return;
    known = text;
    if (flows) { flows.forEach(function (f) { FLOWS[f.name] = true; }); fillCatalogue(flows, runs || []); }
    if (runs) fillRuns(runs);
    if (flows && runs) try { sessionStorage.setItem(KEEP, text); } catch (e) { /* full or off: the lists come with the answer */ }
  }
  function showLast() {
    fillCatalogue([], []); fillRuns([]); fillInbox(null);   // the samples go in any case: a first visit starts empty
    try { var waits = JSON.parse(sessionStorage.getItem(INBOX) || 'null'); if (waits) fillInbox(waits); } catch (e) { /* not ours */ }
    try { var last = JSON.parse(sessionStorage.getItem(KEEP) || 'null'); if (last) show(last[0], last[1]); } catch (e) { /* not ours */ }
  }
  async function load() {
    try {
      var both = await Promise.all([fetch(SR + '/pipeline/flows'), fetch(SR + '/pipeline/runs')]);
      var flows = both[0].ok ? ((await both[0].json()).flows || []) : null;
      var runs = both[1].ok ? ((await both[1].json()).runs || []) : null;
      show(flows, runs);
    } catch (err) { console.warn('flows: could not load', err); }
  }
  showLast(); load();
  openFromAddress();
})();
