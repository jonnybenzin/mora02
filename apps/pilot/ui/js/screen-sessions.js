/* The page of all sessions (next/sessions.html): every kept chat as a row of the drawn list,
 * the one last written to first, and a field that sifts them while one types.
 *
 * Nothing here draws: the row is the sample from Penpot, cloned; the look is the compiled CSS.
 * What is typed is looked for twice: at once in what the page holds (title, summary, model),
 * and, when the typing pauses, by the pilot (GET /sessions?q=), which also knows sessions
 * beyond the ones loaded. A row opens its chat as the sidebar's list does. The address keeps
 * what was typed and chosen (#agent=...&q=...), so Back from a chat lands on the same rows.
 * The chips keep the chats without an agent or those with any, the pulldown one agent's; for one the
 * pilot also says how its turns went, and a row opens on that agent's own page. */
(function () {
  if (!document.body || document.body.dataset.screen !== 'sessions') return;
  var LIMIT = 200;   // the most the pilot hands out in one go (chat_archive.listing)
  var content = document.querySelector('.body > .content'), list = content && content.querySelector('.rows .list'), root = content && content.querySelector('.filter-bar');
  if (!list || !root) return;
  var note = content.querySelector('.copy'), intro = note && note.querySelector('.intro');
  var row = list.querySelector('.list-row').cloneNode(true), rule = list.querySelector('.static-divider').cloneNode(true);
  var all = [], found = null, ready = false, failed = '', turn = 0, pause = null;   // found: {q, ids} - what the pilot answered to the words typed

  var bar = window.filterBar(root, { search: 'Search sessions', change: function (what) {
    turn++; if (what === 'search') { draw(); keep(); clearTimeout(pause); pause = setTimeout(ask, 250); return; }
    found = null; ready = false; failed = ''; keep(); draw(); var mine = turn;
    read('').then(function (rows) { if (mine !== turn) return; ready = true; take(rows); draw(); if (bar.typed()) ask(); },
      function (err) { if (mine !== turn) return; ready = true; failed = 'The sessions could not be read (' + err.message + ').'; draw(); });
  } }), field = bar.field, fold = window.filterBar.fold;
  var who = bar.pull(0, 'Agent', [['', 'All agents']], function (v) { if (v && kinds.value() === 'chats') kinds.pick(''); });
  var kinds = bar.chips({ of: function (word) { return { chats: 'chats', agents: 'agents' }[word]; }, change: function (v) { if (v === 'chats') offer(''); } });
  list.textContent = ''; list.setAttribute('aria-label', 'Sessions');
  if (intro) intro.setAttribute('role', 'status');

  function two(n) { return String(n).padStart(2, '0'); }
  function when(ts) {
    var d = new Date(ts); if (!ts || isNaN(d)) return '';
    return two(d.getDate()) + '/' + two(d.getMonth() + 1) + '/' + d.getFullYear() + ' ' + two(d.getHours()) + ':' + two(d.getMinutes());
  }
  function set(el, sel, text) { var n = el.querySelector(sel); if (n) n.textContent = text; }
  /* Every model that answered in a chat has its badge, in the tones of the switcher: green the
   * local ones, pink Claude's (drawn there as tone-green / tone-pink). Local first, then
   * Claude's from small to large, whatever the order in the table. */
  var CLAUDE = ['haiku', 'sonnet', 'opus', 'fable'];
  function claude(name) { return CLAUDE.findIndex(function (c) { return name.toLowerCase().indexOf(c) >= 0; }); }
  var agentNames = {};
  if (window.agentTalk) agentTalk.roster().then(function (list) { list.forEach(function (a) { agentNames[a.id] = a.label; }); offer(); if (ready) draw(); }, function () { /* the ids then */ });
  function fillBadges(slot, s) {
    var pattern = slot.querySelector('.static-badge'); if (!pattern) return;
    // whose conversation it is, before what answered in it (blue: neither a local nor a cloud model)
    slot.textContent = '';
    if (s.agent) slot.appendChild(badge(pattern, 'blue', agentNames[s.agent] || s.agent));
    var names = String(s.models || s.model || '').split(',').map(function (n) { return n.trim(); })
      .filter(function (n, i, list) { return n && list.indexOf(n) === i; });
    names.sort(function (a, b) { return claude(a) - claude(b); });
    names.forEach(function (n) { slot.appendChild(badge(pattern, claude(n) < 0 ? 'green' : 'pink', n)); });
  }
  function badge(pattern, tone, word) {
    var b = pattern.cloneNode(true);
    Array.prototype.slice.call(b.classList).forEach(function (c) { if (c.indexOf('static-badge--') === 0) b.classList.remove(c); });
    b.classList.add('static-badge--' + tone); set(b, '.label', word); return b;
  }
  function of(s) { var k = kinds.value(), whose = who.value(); return (!k || (k === 'agents') === !!s.agent) && (!whose || s.agent === whose); }
  function offer(chosen) {   // every agent there is, and those that are gone but left talks
    if (chosen == null) chosen = who.value();
    var ids = Object.keys(agentNames); all.forEach(function (s) { if (s.agent && ids.indexOf(s.agent) < 0) ids.push(s.agent); });
    if (chosen && ids.indexOf(chosen) < 0) ids.push(chosen);
    ids.sort(function (a, b) { return (agentNames[a] || a).localeCompare(agentNames[b] || b); });
    who.fill([['', 'All agents']].concat(ids.map(function (id) { return [id, agentNames[id] || id]; })), chosen);
  }
  function rowOf(s) {
    var el = row.cloneNode(true), badge = el.querySelector('.badge'), said = [];
    el.dataset.sid = s.session_id; el.tabIndex = 0; el.setAttribute('role', 'link');
    set(el, ':scope > .title', s.title || 'New chat');
    if (s.summary) said.push(s.summary);
    if (s.messages) said.push(s.messages + (s.messages === 1 ? ' message' : ' messages'));
    if (s.seconds) said.push(agentTalk.span(s.seconds));
    if ((s.tools || []).length) said.push(s.tools.length + (s.tools.length === 1 ? ' tool' : ' tools'));
    if (s.last_failed) said.push('failed');
    if (s.cost_usd) said.push('$' + s.cost_usd.toFixed(s.cost_usd < 0.01 ? 4 : 2));
    set(el, ':scope > .text', said.join(' · '));
    set(el, ':scope > .meta', when(s.updated_at || s.started_at));
    if (badge) fillBadges(badge, s);
    return el;
  }
  function say(text) {
    if (!note) return;
    note.classList.toggle('is-hidden', !text); if (intro) intro.textContent = text;
  }
  function draw() {
    var ws = bar.words(), whose = who.value(), theirs = found && found.q === field.value.trim() ? found.ids : null;
    var shown = all.filter(function (s) {
      if (!of(s)) return false;
      if (!ws.length || (theirs && theirs[s.session_id])) return true;
      var hay = fold([s.title, s.summary, s.model, s.models, s.agent, agentNames[s.agent]].join(' '));
      return ws.every(function (w) { return hay.indexOf(w) >= 0; });
    });
    list.textContent = '';
    if (shown.length) list.appendChild(rule.cloneNode(true));
    shown.forEach(function (s) { list.appendChild(rowOf(s)); list.appendChild(rule.cloneNode(true)); });
    var widest = 0;
    list.querySelectorAll('.list-row > .badge').forEach(function (slot) {
      if (slot.firstElementChild) widest = Math.max(widest, slot.lastElementChild.getBoundingClientRect().right - slot.firstElementChild.getBoundingClientRect().left);
    });
    list.style.setProperty('--badges', Math.ceil(widest) + 'px');
    say(failed || (!ready ? 'Loading …' : shown.length ? '' : ws.length ? 'No session matches “' + field.value.trim() + '”.' : whose ? 'No talks with ' + (agentNames[whose] || whose) + ' yet.' : 'No sessions yet. A chat is kept here once something was said in it.'));
  }
  function read(q) {
    return fetch(API_BASE + '/sessions?limit=' + LIMIT + (q ? '&q=' + encodeURIComponent(q) : '') + (who.value() || kinds.value() === 'agents' ? '&agent=' + encodeURIComponent(who.value() || 'any') : ''))
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (d) { if (!r.ok) throw new Error(d.error || 'HTTP ' + r.status); return (d.sessions || []).filter(function (s) { return s.session_id; }); }); });
  }
  function take(rows) {   // new ones join, the order stays: last written to first
    var known = {}; all.forEach(function (s) { known[s.session_id] = s; });
    rows.forEach(function (s) { if (known[s.session_id]) Object.assign(known[s.session_id], s); else all.push(s); });   // asked for one agent a row says more
    all.sort(function (a, b) { return (Date.parse(b.updated_at || b.started_at) || 0) - (Date.parse(a.updated_at || a.started_at) || 0); });
  }
  function ask() {
    var q = field.value.trim(), mine = ++turn; if (!q) return;
    read(q).then(function (rows) {
      if (mine !== turn) return;   // typed on since
      take(rows); found = { q: q, ids: {} }; rows.forEach(function (s) { found.ids[s.session_id] = true; }); draw();
    }, function () { /* what the page holds is still sifted */ });
  }
  function keep() {
    var bits = []; if (kinds.value()) bits.push('kind=' + kinds.value()); if (who.value()) bits.push('agent=' + encodeURIComponent(who.value())); if (field.value.trim()) bits.push('q=' + encodeURIComponent(field.value.trim()));
    try { history.replaceState(null, '', location.pathname + location.search + (bits.length ? '#' + bits.join('&') : '')); } catch (e) { /* the address stays */ } }
  function open(el) {
    var whose = who.value(); if (whose) { location.href = new URL('next/agents.html#agent=' + encodeURIComponent(whose) + '&session=' + encodeURIComponent(el.dataset.sid), document.baseURI).href; return; }
    try { sessionStorage.setItem('pilot_next_sid', el.dataset.sid); } catch (e) { /* the chat then starts a new one */ }
    location.href = new URL('next/chat.html', document.baseURI).href;
  }

  field.addEventListener('keydown', function (e) {
    if (e.key === 'ArrowDown') { var first = list.querySelector('.list-row'); if (first) { e.preventDefault(); first.focus(); } }
  });
  list.addEventListener('click', function (e) {
    var el = e.target.closest('.list-row'); if (!el || String(window.getSelection())) return;   // marking a text is no click
    open(el);
  });
  list.addEventListener('keydown', function (e) {
    var el = e.target.closest('.list-row'); if (!el) return;
    if (e.key === 'Enter') { e.preventDefault(); open(el); return; }
    if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return;
    e.preventDefault();
    var rows = Array.prototype.slice.call(list.querySelectorAll('.list-row')), to = rows[rows.indexOf(el) + (e.key === 'ArrowDown' ? 1 : -1)];
    (to || (e.key === 'ArrowUp' ? field : el)).focus();
  });

  /* Back leads to where one came from; opened by its address there is nothing before it, then to the chat. */
  var back = Array.prototype.filter.call(document.querySelectorAll('.body > .header > .trigger'), function (t) { return t.textContent.trim().toLowerCase() === 'back'; })[0];
  if (back) back.addEventListener('click', function () {
    if (history.length > 1 && document.referrer.indexOf(location.origin + '/') === 0) history.back();
    else location.href = new URL('next/chat.html', document.baseURI).href;
  });

  function said(name) { var m = new RegExp('[#&]' + name + '=([^&]*)').exec(location.hash); try { return m ? decodeURIComponent(m[1]) : ''; } catch (e) { return ''; } }
  if (/^(chats|agents)$/.test(said('kind'))) kinds.pick(said('kind'));
  offer(said('agent'));
  field.value = said('q');
  draw();
  read('').then(function (rows) { ready = true; take(rows); offer(); draw(); if (field.value.trim()) ask(); },
    function (err) { failed = 'The sessions could not be read (' + err.message + ').'; draw(); });
})();
