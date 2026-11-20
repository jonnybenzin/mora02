/* The flows screen (next/flows.html), first slice: the catalogue shows the real flows as
 * cards in the masonry, the runs view shows the real runs as rows of the list.
 *
 * Nothing here draws: the card and the row are the samples the designer drew in Penpot
 * (cloned once, then the drawn samples go), the look is the compiled CSS, the columns
 * and the view switch are base.js. This file only moves data into that markup:
 * GET /sr/pipeline/flows and GET /sr/pipeline/runs through the pilot (API_BASE and the
 * token wrapper come from js/auth.js). Opening a flow or a run is the next slice. */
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
})();
