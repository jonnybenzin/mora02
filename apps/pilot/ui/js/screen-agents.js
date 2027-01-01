/* The agents (next/agents.html): who there is, what each is made of, and talking to one.
 *
 * Seven views of one page: the agents as cards, the skills and the tools as lists, one
 * agent's conversation, the same agent in the builder, one skill, one tool. The address
 * says which (#skills, #tools, #agent=recherche, #agent=recherche&session=ab12, #build=...,
 * #new, #skill=..., #tool=...), so a reload, a link and the browser's Back land right.
 *
 * Nothing here draws: cards, rows, blocks and pills are the samples from Penpot (screen /
 * agents), read once and cloned. Mechanics Penpot cannot draw: css/screen-agents.css.
 *
 * What an agent is lives in its folder (agent.json, SOUL.md); script-runner reads and
 * writes it (/sr/agents...). Saving writes the folder and nothing else; the gateway takes it
 * over with the rollout, a step of its own. What the page does not show of a manifest (the
 * `_why` comments, limits borrowed from another agent) is carried through as it was. */
(function () {
  if (!document.body || document.body.dataset.screen !== 'agents') return;
  var q = function (s, el) { return (el || document).querySelector(s); };
  var qa = function (s, el) { return Array.prototype.slice.call((el || document).querySelectorAll(s)); };
  var body = document.body, view = {}, talk = window.agentTalk, json = talk.json, plain = talk.plain, count = talk.count;
  ['agents', 'skills', 'tools', 'chat', 'builder', 'skill', 'tool'].forEach(function (v) { view[v] = q('.content[data-view="' + v + '"]'); });
  if (!view.agents || !view.chat || !view.builder) return;

  function set(el, sel, text) { var n = q(sel, el); if (n) n.textContent = text == null ? '' : String(text); return n; }
  function show(el, on) { if (el) el.classList.toggle('is-hidden', !on); }
  function fold(text) { return String(text || '').toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, ''); }
  function button(box, word) { return qa('.trigger', box).filter(function (t) { return t.textContent.trim().toLowerCase() === word; })[0]; }
  function head(v) { return q('.header[data-view="' + v + '"]'); }
  function when(ts) {
    var d = new Date(ts); if (!ts || isNaN(d)) return ''; var two = function (n) { return String(n).padStart(2, '0'); };
    return two(d.getDate()) + '/' + two(d.getMonth() + 1) + '/' + d.getFullYear() + ' ' + two(d.getHours()) + ':' + two(d.getMinutes());
  }
  function tone(badge, name, word) {
    Array.prototype.slice.call(badge.classList).forEach(function (c) { if (c.indexOf('static-badge--') === 0) badge.classList.remove(c); });
    badge.classList.add('static-badge--' + name); set(badge, '.label', word); return badge;
  }
  function send(url, method, data) { return json(url, { method: method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) }); }
  /* The service hands out the first 220 characters of a long description: what is shown ends with
   * its last whole sentence, or with a word and dots. The tool's page has all of it. */
  function whole(t) {
    t = t.trim(); if (!t || /[.!?]$/.test(t)) return t; if (t.length < 200) return t;
    var m = /^[\s\S]{40,}[.!?](?=\s)/.exec(t); return m ? m[0] : t.replace(/[\s,;:—-]+\S*$/, '') + ' …';
  }
  function pressable(el, name) { el.tabIndex = 0; el.setAttribute('role', 'link'); if (name) el.setAttribute('aria-label', name); return el; }

  /* ---- what there is ---- */
  var RISK = { read: ['green', 'read'], write: ['orange', 'write'], act: ['red', 'acts'] };
  var agents = [], skills = [], tools = [], models = null, limits = [], talks = [], drift = null, ready = false, failed = '';
  function agentOf(id) { return agents.filter(function (a) { return a.id === id; })[0]; }
  function toolOf(id) { return tools.filter(function (t) { return t.id === id; })[0]; }
  function users(what, name) {   // the agents that have it; "unrestricted" has every tool
    return agents.filter(function (a) { var has = a[what]; return has === 'unrestricted' || (Array.isArray(has) && has.indexOf(name) >= 0); });
  }
  function readAgents() { return json('/sr/agents/roster?include_inactive=true').then(function (d) { agents = d.agents || []; }); }
  function readSkills() { return json('/sr/agents/skills').then(function (d) { skills = d.skills || []; skills.forEach(function (s) { s.what = s.does || s.description; }); }); }
  function readTalks() { return json('/sessions?agent=any&limit=200').then(function (d) { talks = (d.sessions || []).filter(function (s) { return s.agent; }); }, function () { talks = []; }); }
  /* What the gateway does not have yet. Asked aside, it takes some seconds; a page without the
   * answer is complete, it only does not say "not rolled out". */
  function readDrift() { return json('/sr/agents/drift').then(function (d) { drift = d.drift || []; }, function () { drift = null; }); }
  function pending(id) { return !!drift && drift.some(function (l) { return l.split(/[\/:\s]+/).indexOf(id) >= 0; }); }

  /* ---- the overview: cards ---- */
  var cards = q('.cards', view.agents), card = q('.card-teaser', cards).cloneNode(true);
  cards.textContent = '';
  /* A face of twelve by twelve pixels, mirrored, out of the agent's name and in its colour: the
   * card has a picture's place and an agent has no picture. The same name gives the same face. */
  function face(a) {
    var N = 12, c = document.createElement('canvas'), x = c.getContext('2d'), h = 2166136261, i, k;
    c.width = c.height = N;
    for (i = 0; i < a.id.length; i++) h = Math.imul(h ^ a.id.charCodeAt(i), 16777619);
    function next() { h ^= h << 13; h ^= h >>> 17; h ^= h << 5; return (h >>> 0) / 4294967296; }
    x.fillStyle = /^#[0-9a-f]{6}$/i.test(a.colour || '') ? a.colour : '#8a8a8a';
    for (i = 1; i < N - 1; i++) for (k = 1; k < N / 2; k++) {
      var r = next(); if (r > .5) continue;
      x.globalAlpha = (r < .2 ? 1 : r < .35 ? .55 : .25) * Math.max(.12, 1 - Math.max(0, i - 3) / 5);   // fades out where the words stand
      x.fillRect(k, i, 1, 1); x.fillRect(N - 1 - k, i, 1, 1);
    }
    return c.toDataURL();
  }
  function stateOf(a) {
    if (!a.active) return ['gray', 'Off'];
    if (talks.some(function (s) { return s.agent === a.id && s.busy; })) return ['orange', 'Working'];
    return pending(a.id) ? ['blue', 'Not rolled out'] : ['green', 'Ready'];
  }
  function drawAgents() {
    cards.textContent = '';
    agents.forEach(function (a) {
      var el = pressable(card.cloneNode(true), a.label), st = stateOf(a), last = talks.filter(function (s) { return s.agent === a.id; })[0];
      set(el, '.title', a.label); var text = set(el, '.content > .text', a.description);
      tone(q('.static-badge', el), st[0], st[1]); q('.media', el).style.cssText = 'background-image:url(' + face(a) + ')';
      var line = text.cloneNode(false); line.classList.add('last'); line.textContent = last ? 'Last talked to ' + when(last.updated_at) : 'Not talked to yet'; text.parentNode.appendChild(line);
      el.dataset.id = a.id; cards.appendChild(el);
    });
    say(view.agents, failed || (ready && !agents.length ? 'No agents yet.' : ready ? '' : 'Loading …'));
  }
  function say(v, text) {   // one line at the end of a list
    var n = q('.board > .none', v); if (!n) { n = document.createElement('p'); n.className = 'none typo-small'; n.setAttribute('role', 'status'); q('.board', v).appendChild(n); }
    n.textContent = text; show(n, !!text);
  }
  function pressed(box, sel, run) {
    box.addEventListener('click', function (e) { var el = e.target.closest(sel); if (el && box.contains(el) && !String(window.getSelection())) run(el, e); });
    box.addEventListener('keydown', function (e) { if (e.key === 'Enter' && e.target.matches(sel)) { e.preventDefault(); run(e.target, e); } });
  }
  pressed(cards, '.card-teaser', function (el) { go('#agent=' + el.dataset.id); });

  /* The small cards stand in columns, dealt out line by line: one that unfolds moves only what is
   * below it. It opens and closes in motion (motion.base): the card is redrawn in its new size and
   * grows or shrinks to it; closing, it keeps what it showed until it is shut. */
  function fits(box, least) { var gap = parseFloat(getComputedStyle(box).columnGap) || 0; return Math.max(1, Math.floor((box.clientWidth + gap) / (least + gap))); }
  function deal(box, els, across) {
    box.textContent = ''; var cols = [];
    for (var i = 0; i < across; i++) { cols[i] = document.createElement('div'); cols[i].className = 'mini-col'; box.appendChild(cols[i]); }
    els.forEach(function (el, i) { cols[i % across].appendChild(el); });
  }
  function turned(old, redraw, find) {   // redraws, and lets the card go from the size it had to the one it has now
    var from = old.getBoundingClientRect().height; redraw(); var el = find(); if (!el) return;
    q('.title', el).focus({ preventScroll: true }); var to = el.offsetHeight, extra = [];
    function rest() { extra.forEach(function (n) { n.remove(); }); }
    if (!el.animate || matchMedia('(prefers-reduced-motion: reduce)').matches) { el.scrollIntoView({ block: 'nearest' }); return; }
    if (to < from) extra = [].slice.call(old.children, el.children.length).map(function (n) { n.inert = true; return el.appendChild(n); });
    var way = motionOf('agent-card-' + (to > from ? 'open' : 'closed'), motionOf('base', 300).ms, 'ease-out');
    var a = el.animate([{ height: from + 'px', overflow: 'hidden' }, { height: to + 'px', overflow: 'hidden' }], { duration: way.ms, easing: way.bend });
    a.onfinish = function () { rest(); if (to > from) el.scrollIntoView({ block: 'nearest', behavior: 'smooth' }); }; a.oncancel = rest;
  }

  /* ---- skills and tools: all there are, as the small cards of the builder ----
   * A click unfolds one to what it does and who uses it, Open leads to its page. */
  function lister(v, o) {
    var list = q('.board > .minis', v), face = { medium: q('.card-mini--medium', list).cloneNode(true), large: q('.card-mini--large', list).cloneNode(true) }, field = q('.input-field', v), wide = {}, across = 0;
    new ResizeObserver(function () { if (list.clientWidth && fits(list, 190) !== across) draw(); }).observe(list);
    list.textContent = ''; field.type = 'search'; field.autocomplete = 'off'; field.spellcheck = false;
    function draw() {
      var ws = fold(field.value).split(/\s+/).filter(Boolean), items = o.items().filter(function (it) { var hay = fold(o.hay(it)); return ws.every(function (w) { return hay.indexOf(w) >= 0; }); });
      across = fits(list, 190); var els = [];
      items.forEach(function (it) {
        var c = o.card(it), big = !!wide[c.id], el = face[big ? 'large' : 'medium'].cloneNode(true), name = set(el, '.title', c.name), n = c.users.length, says = c.says + (n ? ' Used by ' + c.users.join(', ') + '.' : ' No agent uses it.');
        q('.static-dot', el).className = 'static-dot static-dot--' + c.tone; tone(q('.static-badge', el), c.tone, c.word); set(el, '.meta', c.from + (n ? ' · ' + count(n, 'agent') : ''));
        if (big) set(el, '.text', says); else el.title = says;
        el._item = it; el.dataset.id = c.id; name.tabIndex = 0; name.setAttribute('role', 'button'); name.setAttribute('aria-expanded', String(big)); els.push(el);
      });
      deal(list, els, across);
      say(v, failed || (!ready ? 'Loading …' : items.length ? '' : field.value.trim() ? 'Nothing matches “' + field.value.trim() + '”.' : 'Nothing here yet.'));
    }
    field.addEventListener('input', draw);
    field.addEventListener('keydown', function (e) { if (e.key === 'Escape' && field.value) { e.preventDefault(); field.value = ''; draw(); } });
    function press(e) {
      var el = e.target.closest('.card-mini'); if (!el || String(window.getSelection())) return false;
      if (e.target.closest('.trigger')) { o.open(el._item); return true; }
      var id = el.dataset.id; wide[id] = !wide[id];
      turned(el, draw, function () { return qa('.card-mini', list).filter(function (c) { return c.dataset.id === id; })[0]; }); return true;
    }
    list.addEventListener('click', press);
    list.addEventListener('keydown', function (e) { if ((e.key === 'Enter' || e.key === ' ') && e.target.matches('.title') && press(e)) e.preventDefault(); });
    return draw;
  }
  var names = function (what, name) { return users(what, name).map(function (a) { return a.label; }); };
  var drawSkills = lister(view.skills, {
    items: function () { return skills; }, hay: function (s) { return [s.name, s.what, s.description].concat(names('skills', s.name)).join(' '); },
    card: function (s) { return { id: s.name, name: s.name, tone: 'blue', word: count(s.files, 'file'), from: s.root === 'local' ? 'Local' : 'mora02', says: s.what, users: names('skills', s.name) }; }, open: function (s) { go('#skill=' + s.name); }
  });
  var ORDER = { read: 0, write: 1, act: 2 };
  var drawTools = lister(view.tools, {
    items: function () {   // what is in use first, then by what it may do
      return tools.slice().sort(function (a, b) { return (users('tools', b.id).length > 0) - (users('tools', a.id).length > 0) || ORDER[a.risk] - ORDER[b.risk] || plain(a.id).localeCompare(plain(b.id)); });
    },
    hay: function (t) { return [plain(t.id), t.what, RISK[t.risk][1]].concat(names('tools', t.id)).join(' '); },
    card: function (t) { return { id: t.id, name: plain(t.id), tone: RISK[t.risk][0], word: RISK[t.risk][1], from: t.source === 'mcp' ? 'House' : 'Gateway', says: t.what, users: names('tools', t.id) }; }, open: function (t) { go('#tool=' + t.id); }
  });

  /* ---- talking to one ---- */
  var T = window.chatThread(q('.chat-thread', view.chat), { scroller: view.chat, harmless: window.assetView && window.assetView.harmless });
  var composer = q('.chat-composer', view.chat), line = q('.field textarea', composer);
  [q('.suggestions', composer), q('.hint', composer)].forEach(function (n) { if (n) n.remove(); });   // commands belong to the chat
  qa('.actions .trigger', composer).forEach(function (t) { if (t.getAttribute('aria-label') !== 'send') t.style.visibility = 'hidden'; });
  var who = '', sid = '', busy = false, turn = 0;
  function here(mine) { return function () { return mine === turn; }; }
  function headAgent(v, a) { var h = head(v); set(h, ':scope > .title > .title', a ? a.label : who); set(h, ':scope > .title > .meta', a ? modelWords(a.model) : ''); }
  function modelWords(key) {
    var m = (models || []).filter(function (x) { return x.key === key; })[0];
    if (/^llama-local\//.test(key || '')) return ((m && m.loaded) || 'The loaded local model') + ' · on this machine';
    return ((m && m.name) || key || '') + ' · leaves the house';
  }
  function openTalk(id, session) {
    var a = agentOf(id); if (!a) { if (ready) swap(''); return; }
    var same = who === id && sid === (session || '') && body.dataset.view === 'chat'; who = id; headAgent('chat', a);
    line.setAttribute('placeholder', a.active ? 'Message ' + a.label + ' …' : a.label + ' is switched off'); line.disabled = !a.active;
    if (!same) sid = session || '';
    view_('chat'); if (same) return;
    readOutputs();
    var mine = ++turn; busy = false; T.clear();
    if (!sid) { empty(a); if (a.active) line.focus(); return; }
    json('/session/' + encodeURIComponent(sid) + '/messages').then(function (d) {
      if (mine !== turn) return;
      if (d.agent !== id) { swap('#agent=' + id); return; }
      (d.messages || []).forEach(function (m) {
        if ((m.kind || 'text') !== 'text') return;
        if (m.role === 'user') T.user(m.content, m.timestamp); else talk.say(T, T.answer(a.label, m.timestamp), m);
      });
      var last = d.messages[d.messages.length - 1];
      if (d.busy) attend(mine); else if (last && last.role === 'user') talk.gone(T, T.answer(a.label));
      window.pageFade(q('.talk', view.chat)); T.down(true);
    }, function () { if (mine === turn) swap('#agent=' + id); });
  }
  function empty(a) {   // before the first word: what this one is for
    var p = document.createElement('p'); p.className = 'lead typo-body'; p.textContent = a.description; q('.chat-thread', view.chat).appendChild(p);
  }
  function attend(mine, el) {
    var a = agentOf(who); busy = true; el = el || T.answer(a.label);
    talk.follow(T, el, sid, here(mine)).then(function (stood) {
      if (!stood) return;
      busy = false; readOutputs(); readTalks(); if (window.sidebarSessionsRefresh) window.sidebarSessionsRefresh();
    });
  }
  function tell(text) {
    var a = agentOf(who); if (busy || !a || !text.trim()) return;
    busy = true; var mine = turn, lead = q('.lead', view.chat); if (lead) lead.remove();
    T.user(text); var el = T.answer(a.label);
    (sid ? Promise.resolve(sid) : json('/session/create', { method: 'POST' }).then(function (d) { return d.session_id; })).then(function (s) {
      return talk.ask(s, a.id, text).then(function () {
        if (mine !== turn) return;
        if (!sid) { sid = s; history.replaceState({ steps: steps }, '', at('#agent=' + a.id + '&session=' + s)); }
        attend(mine, el); readTalks();
      });
    }).catch(function (err) { if (mine === turn) { busy = false; T.set(el, '**Error:** ' + err.message, true); } });
  }
  composer.addEventListener('composer-submit', function (e) {
    var text = (e.detail && e.detail.text) || ''; if (busy || !text.trim()) return;   // what was typed stays while the agent is at it
    line.value = ''; line.dispatchEvent(new Event('input', { bubbles: true })); tell(text);
  });
  // the two triggers of the header, as they are drawn: what was said before, and a new one
  var said = qa('.action > .trigger', head('chat'));
  said[0].addEventListener('click', function () { location.href = new URL('next/sessions.html#agent=' + encodeURIComponent(who), document.baseURI).href; });
  said[1].addEventListener('click', function () { if (sid) go('#agent=' + who); else line.focus(); });

  /* What the agent has made: a panel of the icon column, as the bucket is one, so it lies over
   * the page and the thread keeps its middle. Its icon is there only in the conversation
   * (css/screen-agents.css); the column is one for all views and is compiled from the first. An
   * entry opens as every asset does: in the overlay, the arrows lead to the next one. */
  var made = [], further = null, madeBy = '', madeRead = false, OUTPUTS_ICON = 'copy';   // a stand-in until the icon is drawn
  var column = q('.page > .main > .row > .iconsright'), panel = null;
  if (column) {
    var opener = document.createElement('button'); opener.type = 'button'; opener.className = 'prim-reset trigger trigger--iconbox'; opener.setAttribute('aria-label', 'outputs');
    opener.innerHTML = '<svg class="ico" aria-hidden="true"><use href="icons/icons.svg#' + OUTPUTS_ICON + '"/></svg>'; column.appendChild(opener);
    panel = window.iconPanel('outputs');
    column.addEventListener('click', function (e) {
      if (e.target.closest('.trigger[aria-label="outputs"]')) { openOutputs(); return; }
      if (e.target.closest('.sidebar-outputs > .header')) { panel.close(); return; }
      if (e.target.closest('.sidebar-outputs > .actions > .trigger')) { readOutputs(true); return; }
      pickOutput(e);
    });
    column.addEventListener('keydown', function (e) { if (e.key === 'Enter' && e.target.matches('.sidebar-outputs .list-row')) pickOutput(e); });
  }
  function pickOutput(e) { var row = e.target.closest('.sidebar-outputs .list-row[data-index]'); if (row) window.assetView.open(made.map(function (x) { return x.asset; }), +row.dataset.index); }
  function openOutputs() {
    window.drawnDoc().then(function (doc) {
      var drawn = doc.querySelector('.sidebar-outputs'); if (!drawn) return;
      var el = window.drawnWidth(drawn).cloneNode(true), none = document.createElement('p'); none.className = 'none typo-small'; q('.sections', el).appendChild(none);
      fillOutputs(el); panel.put(el); readOutputs();
    });
  }
  function fillOutputs(el) {
    window.drawnRows(q('.list', el), made, function (row, m, i) {
      set(row, '.title', m.title); set(row, '.meta', when(m.at)); row.dataset.index = i; row.tabIndex = 0; row.setAttribute('role', 'button');
    });
    var none = q('.none', el); none.textContent = madeRead ? 'Nothing made yet.' : 'Loading …'; show(none, !made.length); show(q('.actions', el), further != null);
  }
  function drawOutputs() { var el = panel && panel.isOpen() && panel.shown(); if (el) { fillOutputs(el); panel.fit(); } }
  function readOutputs(more) {
    var id = who; if (madeBy !== id) { made = []; further = null; madeRead = false; madeBy = id; drawOutputs(); }
    return json('/sr/agents/' + encodeURIComponent(id) + '/outputs?limit=6&skip=' + (more ? further : 0)).then(function (d) {
      if (who !== id) return;
      var got = (d.outputs || []).map(function (o) {
        var a = o.url ? window.assetView.fromUrl(o.url) : { name: '', path: '', url: '', kind: 'txt', store: plain(o.tool), text: o.text }; if (!a) return null;
        a.time = a.time || o.at; return { asset: a, title: o.title || window.assetView.title(a), at: o.at };
      }).filter(Boolean);
      made = more ? made.concat(got) : got; further = d.next; madeRead = true; drawOutputs();
    }, function () { if (who === id) { madeRead = true; drawOutputs(); } });
  }
  window.addEventListener('focus', function () { if (body.dataset.view === 'chat' && who) readOutputs(); });   // it works by the clock too

  /* ---- the builder ---- */
  var B = view.builder, blocks = qa('.block', B), block = {}; ['agent', 'prompt', 'orders', 'skills', 'tools', 'limits'].forEach(function (n, i) { block[n] = blocks[i]; });
  var cardOf = { medium: q('.card-mini--medium', block.tools).cloneNode(true), large: q('.card-mini--large', block.skills).cloneNode(true), offer: q('.card-mini--offer', B).cloneNode(true) }, drawer = q('.sidebar-vocab', B), state = q('.board > .state', B), stateNote = q('.note', state), rollout = q('.action > .tone-blue', head('builder'));   // beside Save, there while something waits for it
  var areas = qa('textarea', block.agent), what = areas[0], opening = areas[1], toggles = qa('.toggle-input', block.agent), down = q('.select-pulldown', block.agent), option = q('.option', down).cloneNode(true);
  var soul = q('textarea', block.prompt), shared = q('.shared', block.prompt), chips = qa('.select-chip', block.prompt), soulRow = q('.row-textarea-full', block.prompt);
  var title = q('.input-title-field', head('builder')), saver = button(head('builder'), 'save'), remove = button(q('.end', B), 'delete agent');
  var mixers = q('.mixers', block.limits), mixer = q('.input-mixer-labeled', mixers).cloneNode(true), limitNote = null;
  title.setAttribute('placeholder', 'Name'); set(head('builder'), '.input-title > .label', 'Name');
  var draft = null, clean = '', file = 'SOUL.md';
  var FILES = { 'SOUL.md': 'Who the agent is and how it works', 'USER.md': 'Who it works for (instead of what all agents know)', 'TOOLS.md': 'Notes on its tools', 'IDENTITY.md': 'What it calls itself' };
  function print() { return JSON.stringify([draft.manifest, draft.soul, draft.soul_shared_with, draft.files]); }
  function dirty() { return !!draft && print() !== clean; }
  function note(text, roll, bad) { stateNote.textContent = text || ''; state.classList.toggle('is-bad', !!bad); show(state, !!text); show(rollout, !!roll); }
  function changed() { saver.disabled = !dirty(); if (dirty() && !state.classList.contains('is-bad')) note(''); }
  /* What was changed and not saved waits here while one looks at another agent or skill. */
  var waiting = { build: {}, skill: {} };
  function aside_() { if (dirty()) waiting.build[draft.id] = { d: draft, clean: clean }; }
  function openBuilder(id) {
    if (draft && draft.id === id && !(id && !agentOf(id))) { view_('builder'); return; }
    var a = agentOf(id); if (id && !a) { if (ready) swap(''); return; }
    aside_(); var kept = waiting.build[id]; delete waiting.build[id];
    if (id) who = id;
    if (kept) { take(kept.d); clean = kept.clean; changed(); view_('builder'); return; }
    if (!id) {
      take({ id: '', manifest: { label: '', icon: '', colour: '', description: '', opening: '', active: true, model: 'llama-local/current', skills: [], tools: { allow: ['read'] } }, soul: '', soul_shared_with: null, files: {} });
      view_('builder'); title.focus(); return;
    }
    json('/sr/agents/' + encodeURIComponent(id) + '/detail').then(function (d) {
      if (place('build') !== id) return;
      take({ id: id, manifest: d.manifest, soul: d.soul || '', soul_shared_with: d.soul_shared_with || null, files: d.files || {}, had: Object.keys(d.files || {}), limits: d.limits_effective });
      if (pending(id)) note('Saved, but not rolled out: the agent does not work with this version yet.', true);
      view_('builder');
    }, function (err) { failed = err.message; swap(''); });
  }
  function take(d) {
    draft = d; draft.had = d.had || []; clean = print(); file = 'SOUL.md'; note('');
    var m = d.manifest, h = head('builder'); title.value = m.label || ''; title.dispatchEvent(new Event('input', { bubbles: true }));
    set(h, ':scope > .title > .meta', d.id || 'A new agent'); show(q(':scope > .switch', h), !!d.id); show(remove, !!d.id);
    what.value = m.description || ''; opening.value = m.opening || ''; unfolded = {}; level();
    toggles[0].checked = m.active !== false; toggles[1].checked = !!m.sensitive;
    disarm(); drawModels(); drawPrompt(); drawParts(); drawDrawer(); drawLimits(); drawOrders(d.id); changed();
  }
  function grow(ta) { ta.dispatchEvent(new Event('input', { bubbles: true })); ta.style.height = 'auto'; ta.style.height = Math.max(ta.scrollHeight, 52) + 'px'; }
  function level() {   // the two stand side by side: as high as the longer one
    [what, opening].forEach(grow); var h = Math.max(what.offsetHeight, opening.offsetHeight); what.style.height = opening.style.height = h + 'px';
  }
  window.addEventListener('resize', function () { if (body.dataset.view === 'builder' && draft) level(); });
  function drawModels() {
    var menu = q('.menu', down), key = draft.manifest.model, list = (models || []).slice(); if (!list.some(function (m) { return m.key === key; })) list.push({ key: key, name: key });
    menu.textContent = ''; var lit = null;
    list.forEach(function (m) {
      var li = option.cloneNode(true); li.dataset.value = m.key; li.classList.remove('is-selected'); li.setAttribute('aria-selected', 'false');
      li.textContent = m.local ? 'Local: ' + (m.loaded || 'the loaded model') : m.name; menu.appendChild(li); if (m.key === key) lit = li;
    });
    window.selectPulldownSet(down, lit);
    var n = q(':scope > .note', block.agent), local = /^llama-local\//.test(key); n.classList.toggle('is-cloud', !local);
    n.textContent = local ? 'Runs on this machine: nothing leaves the house.' : 'Leaves the house: what is said to this agent and what it reads goes to the model’s maker.';
  }
  down.addEventListener('pulldown-change', function (e) { draft.manifest.model = e.detail.value; drawModels(); changed(); });
  function drawPrompt() {
    chips.forEach(function (c) { var n = c.textContent.trim(); c.setAttribute('aria-pressed', String(n === file)); c.classList.toggle('is-blank', n !== 'SOUL.md' && !draft.files[n]); });
    var own = file !== 'SOUL.md' || !draft.soul_shared_with; show(shared, !own); set(soulRow, '.label', FILES[file]);
    if (!own) set(shared, '.note', 'Shared with ' + ((agentOf(draft.soul_shared_with) || {}).label || draft.soul_shared_with) + ': it is edited there.');
    soul.readOnly = !own; soul.value = file === 'SOUL.md' ? draft.soul : draft.files[file] || ''; soul.scrollTop = 0;
  }
  chips.forEach(function (c) { c.addEventListener('click', function (e) { e.stopPropagation(); file = c.textContent.trim(); drawPrompt(); }); });
  button(shared, 'write its own').addEventListener('click', function () { draft.soul_shared_with = null; delete draft.manifest.soul_shared_with; drawPrompt(); changed(); soul.focus(); });
  soul.addEventListener('input', function () { if (!draft || soul.readOnly) return; if (file === 'SOUL.md') draft.soul = soul.value; else draft.files[file] = soul.value; changed(); });
  what.addEventListener('input', function () { if (draft) { draft.manifest.description = what.value; changed(); } });
  opening.addEventListener('input', function () { if (draft) { draft.manifest.opening = opening.value; changed(); } });
  [what, opening].forEach(function (ta) { ta.addEventListener('input', function (e) { if (e.isTrusted) level(); }); });
  title.addEventListener('input', function () { if (draft) { draft.manifest.label = title.value; changed(); } });
  toggles[0].addEventListener('change', function () { draft.manifest.active = toggles[0].checked; changed(); });
  toggles[1].addEventListener('change', function () { if (toggles[1].checked) draft.manifest.sensitive = true; else delete draft.manifest.sensitive; changed(); });

  function free() { return draft.manifest.tools === 'unrestricted'; }
  function has(kind) { var m = draft.manifest; return kind === 'skills' ? m.skills || [] : free() ? tools.map(function (t) { return t.id; }) : (m.tools && m.tools.allow) || []; }
  /* In the middle stands only what the agent has, as small cards. A click unfolds one to what
   * it does (the same card, drawn large), the cross takes it out. */
  var unfolded = {}, across = {};
  function dot(el, name) { var d = q('.static-dot', el); d.className = d.className.replace(/static-dot--\w+/, 'static-dot--' + name); }
  function drawParts() {
    ['skills', 'tools'].forEach(function (kind) {
      var box = q('.minis', block[kind]), els = []; box.textContent = '';
      if (kind === 'tools' && free()) { none(box, 'No list: this agent may use every tool there is.'); return; }
      has(kind).forEach(function (id) {
        var big = !!unfolded[kind + id], el = cardOf[big ? 'large' : 'medium'].cloneNode(true), isTool = kind === 'tools';
        var t = isTool ? toolOf(id) : skills.filter(function (s) { return s.name === id; })[0], pill = q('.static-badge', el), hue = !t ? 'gray' : isTool ? RISK[t.risk][0] : 'blue';
        el.dataset.id = id; dot(el, hue); tone(pill, hue, !t ? 'unknown' : isTool ? RISK[t.risk][1] : count(t.files, 'file'));
        set(el, '.meta', !t ? '' : isTool ? (t.source === 'mcp' ? 'House' : 'Gateway') : t.root === 'local' ? 'Local' : 'mora02');
        var says = t ? t.what || t.description : 'The ' + (isTool ? 'gateway' : 'store') + ' does not have it.'; if (big) { set(el, '.text', says); set(el, '.actions > .trigger', 'Open'); show(q('.actions', el), !!t); } else el.title = says;
        var name = set(el, '.title', plain(id)); name.tabIndex = 0; name.setAttribute('role', 'button'); name.setAttribute('aria-expanded', String(big));
        var x = q('.header > svg', el); x.classList.add('take-out'); x.setAttribute('role', 'button'); x.setAttribute('tabindex', '0'); x.setAttribute('aria-label', 'Remove ' + plain(id)); x.removeAttribute('aria-hidden');
        els.push(el);
      });
      deal(box, els, across[kind] = fits(box, 160));
      if (!els.length) box.textContent = '';
      if (!has(kind).length) none(box, kind === 'skills' ? 'None. Take one from the right.' : 'None. An agent needs at least one tool.');
    });
  }
  function none(box, text) { var p = document.createElement('p'); p.className = 'none typo-small'; p.textContent = text; box.appendChild(p); }
  ['skills', 'tools'].forEach(function (kind) {
    function press(e) {
      var el = e.target.closest('.card-mini'), id = el && el.dataset.id; if (!el) return false;
      if (e.target.closest('.take-out')) { give(kind, id, false); return true; }
      if (e.target.closest('.trigger')) { go('#' + (kind === 'skills' ? 'skill=' : 'tool=') + id); return true; }
      if (String(window.getSelection())) return false;
      unfolded[kind + id] = !unfolded[kind + id];
      turned(el, drawParts, function () { return qa('.card-mini', block[kind]).filter(function (c) { return c.dataset.id === id; })[0]; });
      return true;
    }
    new ResizeObserver(function () { var box = q('.minis', block[kind]); if (draft && box.clientWidth && has(kind).length && !(kind === 'tools' && free()) && fits(box, 160) !== across[kind]) drawParts(); }).observe(q('.minis', block[kind]));
    block[kind].addEventListener('click', press);
    block[kind].addEventListener('keydown', function (e) { if ((e.key === 'Enter' || e.key === ' ') && e.target.matches('.title, .take-out') && press(e)) e.preventDefault(); });
  });
  function give(kind, id, on) {
    var m = draft.manifest, list = has(kind).filter(function (x) { return x !== id; }); if (on) list.push(id);
    if (kind === 'skills') m.skills = list; else if (!free()) m.tools = Object.assign({}, m.tools, { allow: list });
    drawParts(); drawDrawer(); changed();
  }
  /* The drawer: what the agent does not have. A click unfolds a card to what it does, with Add
   * and Open; carried over to the middle it is taken in at once. */
  window.edgeDrawer(drawer, { min: '.card-mini--small' }); var peek = '';   // which one is unfolded
  var folds = qa('.sections > .view-expander', drawer), pill = q('.card-mini--small', drawer).cloneNode(true), find = q('.input-field', drawer);
  find.type = 'search'; find.autocomplete = 'off';
  function drawDrawer() {
    var ws = fold(find.value).split(/\s+/).filter(Boolean);
    [['skills', skills.map(function (s) { return { id: s.name, what: s.what, files: s.files, root: s.root }; })], ['tools', free() ? [] : tools]].forEach(function (g, i) {
      var box = q('.content-inner', folds[i]), mine = has(g[0]); box.textContent = '';
      g[1].filter(function (x) { return mine.indexOf(x.id) < 0 && ws.every(function (w) { return fold(plain(x.id) + ' ' + x.what).indexOf(w) >= 0; }); })
        .sort(function (a, b) { return (ORDER[a.risk] || 0) - (ORDER[b.risk] || 0); }).forEach(function (x) {
          var big = peek === g[0] + x.id, el = (big ? cardOf.offer : pill).cloneNode(true), name = set(el, '.title', plain(x.id)), hue = x.risk ? RISK[x.risk][0] : 'blue'; dot(el, hue);
          if (big) { tone(q('.static-badge', el), hue, x.risk ? RISK[x.risk][1] : count(x.files, 'file')); set(el, '.meta', x.risk ? (x.source === 'mcp' ? 'House' : 'Gateway') : x.root === 'local' ? 'Local' : 'mora02'); set(el, '.text', x.what); } else el.title = x.what; el.dataset.kind = g[0]; el.dataset.id = x.id; if (x.risk) el.dataset.risk = x.risk;
          el.draggable = true; name.tabIndex = 0; name.setAttribute('role', 'button'); name.setAttribute('aria-expanded', String(big)); box.appendChild(el);
        });
      show(folds[i], !!box.firstChild);
    });
  }
  find.addEventListener('input', drawDrawer);
  function pick(e) {
    var el = e.target.closest('.card-mini'); if (!el || String(window.getSelection())) return false; var d = el.dataset, t = e.target.closest('.trigger');
    if (t && t === q('.trigger', el)) { peek = ''; give(d.kind, d.id, true); return true; }
    if (t) { go('#' + (d.kind === 'skills' ? 'skill=' : 'tool=') + d.id); return true; }
    peek = peek === d.kind + d.id ? '' : d.kind + d.id;
    turned(el, drawDrawer, function () { return qa('.card-mini', drawer).filter(function (c) { return c.dataset.id === d.id && c.dataset.kind === d.kind; })[0]; });
    return true;
  }
  drawer.addEventListener('click', pick);
  drawer.addEventListener('keydown', function (e) { if ((e.key === 'Enter' || e.key === ' ') && e.target.matches('.card-mini .title') && pick(e)) e.preventDefault(); });
  var held = null, MARK = 'application/x-mora02-agent-part';
  drawer.addEventListener('dragstart', function (e) { var el = e.target.closest('.card-mini'); if (!el) return; held = el.dataset; e.dataTransfer.setData(MARK, held.id); e.dataTransfer.effectAllowed = 'copy'; B.classList.add('is-taking'); });
  drawer.addEventListener('dragend', function () { held = null; B.classList.remove('is-taking'); });
  var middle = q('.blocks', B);
  middle.addEventListener('dragover', function (e) { if (held) { e.preventDefault(); e.dataTransfer.dropEffect = 'copy'; } });
  middle.addEventListener('drop', function (e) { if (held) { e.preventDefault(); var h = held; held = null; B.classList.remove('is-taking'); give(h.kind, h.id, true); }   /* the card carried is redrawn: no dragend comes from it */ });

  /* Limits: seconds per turn, and how much a tool may hand back, as one row of upright sliders.
   * The service names each and says what range is sensible; a value beyond it stretches the
   * range instead of being bent into it. Those of another agent are shown and left alone. */
  var TIME = { key: 'timeout', help: 'seconds per turn', label: 'Seconds per turn', default: 180, min: 60, max: 3600, step: 30 };
  function drawLimits() {
    var m = draft.manifest, own = m.limits || {}, from = own.same_as; mixers.textContent = ''; if (limitNote) limitNote.remove(); limitNote = null;
    if (from) { limitNote = document.createElement('p'); limitNote.className = 'none typo-small'; limitNote.textContent = 'The same as ' + ((agentOf(from) || {}).label || from) + ', so that the two can be compared. They are changed there; only the seconds are its own.'; block.limits.insertBefore(limitNote, mixers); }
    [TIME].concat(limits).forEach(function (l) {
      var isTime = l === TIME, el = mixer.cloneNode(true), was = isTime ? m.timeout : ((from ? draft.limits : own) || {})[l.key], n = was || l.default;
      var by = l.step || (l.default > 100 ? 20 : 1), low = l.min || by, high = l.max || l.default * 5;
      if (n < low) low = n; if (n > high) high = n; if ((n - low) % by) by = 1;
      el.dataset.min = low; el.dataset.max = high; el.dataset.step = by; delete el.dataset.value;
      var words = l.label || l.help.charAt(0).toUpperCase() + l.help.slice(1);
      set(el, '.label', words); el.setAttribute('aria-label', words); el.title = l.help.charAt(0).toUpperCase() + l.help.slice(1) + '. Usual: ' + l.default; mixers.appendChild(el);
      window.inputSliderSet(el, n); el.classList.toggle('is-default', !was);
      if (from && !isTime) { el.classList.add('is-disabled'); el.setAttribute('aria-disabled', 'true'); el.tabIndex = -1; }
      el.addEventListener('value-change', function (e) {
        if (isTime) m.timeout = e.detail.value; else { m.limits = Object.assign({}, m.limits); m.limits[l.key] = e.detail.value; }
        el.classList.remove('is-default'); changed();
      });
    });
  }

  /* Standing orders: what the agent does by the clock. They hold from the moment they are saved
   * and are no part of the draft: no Save above, no rollout. The service has the clock and the
   * words for the times; here is only the form and what became of the last run. */
  var drawOrders = (function () {
    var list = q('.order-cards', block.orders), form = q('.order-form', block.orders), sw = q('.select-switch', block.orders), downs = qa('.select-pulldown', form);
    var text = q('textarea', form), time = q('.row-text-third .input-field', form), timeRow = q('.row-text-third', form), makeUp = q('.toggle-input', form), keep = q('.trigger', form), li = q('.option', downs[0]).cloneNode(true);
    var of = null, orders = [], repeats = [], editing = '', open = '', timer = 0, said = document.createElement('p'); said.className = 'none typo-small'; form.appendChild(said);
    var startRow = timeRow.cloneNode(true), starts = q('.input-field', startRow); startRow.classList.add('row-starts'); timeRow.parentNode.insertBefore(startRow, timeRow.nextSibling); set(startRow, '.cell-label .label', 'Not before'); set(startRow, '.input .label', 'Day/month/year hours:minutes');
    text.placeholder = ' '; set(timeRow, '.input .label', 'Hours:minutes'); keep.disabled = false; keep.textContent = 'Save order';
    function fill(down, words, key) {
      var menu = q('.menu', down), lit = null; menu.textContent = '';
      words.forEach(function (w) { var o = li.cloneNode(true); o.dataset.value = w.key; o.textContent = w.words; menu.appendChild(o); if (w.key === key) lit = o; });
      window.selectPulldownSet(down, lit || menu.firstChild);
    }
    fill(downs[1], [{ key: '', words: 'Nowhere: its tools do the work' }], '');
    var every = 'hourly';
    function timed() { show(timeRow, every !== 'hourly'); }   // every hour is on the hour
    downs[0].addEventListener('pulldown-change', function (e) { every = e.detail.value; timed(); });
    function tell(words) { said.textContent = words || ''; show(said, !!words); }
    function pane(name) { show(list, name === 'orders'); show(form, name !== 'orders'); window.selectSwitchChoose(qa('.select-switch-option', sw).filter(function (o) { return o.dataset.value === name; })[0]); }
    sw.addEventListener('switch-change', function (e) { if (e.detail.value === 'new') write(null); pane(e.detail.value); });
    function write(o) {   // into the form: an order that is there, or a blank one
      editing = o ? o.id : ''; text.value = o ? o.what : ''; time.value = o ? o.time : '08:00'; starts.value = o && o.starts && new Date(o.starts) > new Date() ? when(o.starts) : ''; makeUp.checked = !!(o && o.make_up); every = o ? o.repeats : 'hourly';
      if (repeats.length) fill(downs[0], repeats, every); timed(); [text, time, starts].forEach(function (n) { n.dispatchEvent(new Event('input', { bubbles: true })); });
      keep.disabled = !of; tell(of ? '' : 'Save the agent first, then give it orders.');
    }
    function url(o, more) { return '/sr/agents/' + encodeURIComponent(of) + '/orders' + (o ? '/' + o.id : '') + (more || ''); }
    var LOOK = { ran: ['green', 'ran'], failed: ['red', 'failed'], running: ['orange', 'running'] };
    function draw() {
      var at = document.activeElement && list.contains(document.activeElement) && (document.activeElement.closest('.card-mini') || {}).dataset; at = at && at.id;
      list.textContent = ''; if (!orders.length) { none(list, 'None yet.'); return; }
      orders.forEach(function (o) {
        var big = open === o.id, el = cardOf[big ? 'large' : 'medium'].cloneNode(true), last = o.last, look = !o.active ? ['gray', 'paused'] : last ? LOOK[last.state] : ['blue', 'waiting'];
        el.dataset.id = o.id; dot(el, look[0]); tone(q('.static-badge', el), look[0], o.words);
        set(el, '.meta', last ? look[1] + ' ' + when(last.at).slice(-5) : look[1]);
        var name = set(el, '.title', o.what); name.tabIndex = 0; name.setAttribute('role', 'button'); name.setAttribute('aria-expanded', String(big)); el.title = big ? '' : o.what;
        var x = q('.header > svg', el); x.classList.add('take-out'); x.setAttribute('role', 'button'); x.setAttribute('tabindex', '0'); x.setAttribute('aria-label', 'Delete this order'); x.removeAttribute('aria-hidden');
        if (big) {
          var lines = o.what.length > 40 || /\n/.test(o.what) ? [o.what] : [];   // more than the title has room for
          lines.push(o.active ? 'Next: ' + when(o.next) : 'Paused.');
          if (last) lines.push('Last: ' + when(last.at) + ', ' + LOOK[last.state][1] + (last.said ? (last.state === 'failed' ? '. ' : '. The agent said: ') + last.said : ''));
          var body = set(el, '.text', lines.join('\n')); body.style.whiteSpace = 'pre-line';
          var row = q('.actions', el), one = q('.trigger', row); row.textContent = '';
          [['run', 'Run now'], ['pause', o.active ? 'Pause' : 'Resume'], ['edit', 'Edit']].forEach(function (a) { var t = one.cloneNode(true); t.textContent = a[1]; t.dataset.act = a[0]; if (a[0] === 'run') t.disabled = !!last && last.state === 'running'; row.appendChild(t); });
        }
        list.appendChild(el); if (at === o.id) name.focus({ preventScroll: true });
      });
    }
    function read(first) {
      clearTimeout(timer); var mine = of; if (!mine) return Promise.resolve();
      return json(url()).then(function (d) {
        if (of !== mine) return; var was = JSON.stringify(orders); orders = d.orders; repeats = d.repeats;
        if (first) { write(null); pane(orders.length ? 'orders' : 'new'); }
        if ((first || JSON.stringify(orders) !== was) && !String(window.getSelection())) draw();
      }, function (err) { if (of === mine && first) { list.textContent = ''; none(list, 'Not readable: ' + err.message); pane('orders'); } }).then(function () { if (of === mine) again(); });
    }
    function again() {   // what the clock does shows by itself, while somebody looks
      clearTimeout(timer); if (!of || !orders.length) return;
      var busy = orders.some(function (o) { return o.last && o.last.state === 'running'; });
      timer = setTimeout(function () { if (body.dataset.view === 'builder' && !document.hidden) read(); else again(); }, busy ? 3000 : 20000);
    }
    function failed_(err) { none(list, err.message); }
    keep.addEventListener('click', function () {
      if (!of) return; keep.disabled = true;
      send(url(editing && { id: editing }), editing ? 'PUT' : 'POST', { what: text.value, repeats: every, time: time.value, make_up: makeUp.checked, starts: starts.value })
        .then(function (o) { open = o.id; return read(); }).then(function () { write(null); draw(); pane('orders'); }, function (err) { tell('Not saved: ' + err.message); keep.disabled = false; });
    });
    var sure = '';   // the cross asks once more
    function press(e) {
      var el = e.target.closest('.card-mini'), o = el && orders.filter(function (x) { return x.id === el.dataset.id; })[0], t = e.target.closest('.trigger'); if (!o) return false;
      if (e.target.closest('.take-out')) {
        if (sure !== o.id) { sure = o.id; set(el, '.meta', 'delete? press again'); setTimeout(function () { if (sure === o.id) { sure = ''; draw(); } }, 4000); return true; }
        sure = ''; json(url(o), { method: 'DELETE' }).then(function () { return read(); }).then(function () { if (!orders.length) { draw(); pane('new'); write(null); } }, failed_); return true;
      }
      if (t) {
        var act = t.dataset.act; if (act === 'edit') { write(o); pane('new'); text.focus(); return true; }
        t.disabled = true;
        (act === 'run' ? json(url(o, '/run'), { method: 'POST' }).then(function () { return new Promise(function (ok) { setTimeout(ok, 400); }); }) : send(url(o), 'PUT', { active: !o.active })).then(function () { return read(); }).then(null, failed_); return true;
      }
      if (String(window.getSelection())) return false;
      open = open === o.id ? '' : o.id; turned(el, draw, function () { return qa('.card-mini', list).filter(function (c) { return c.dataset.id === o.id; })[0]; }); return true;
    }
    list.addEventListener('click', press);
    list.addEventListener('keydown', function (e) { if ((e.key === 'Enter' || e.key === ' ') && e.target.matches('.title, .take-out') && press(e)) e.preventDefault(); });
    pane('new');
    return function (id) {   // the agent on the page changed, or got its first save
      if (of === id && id) return; clearTimeout(timer); of = id || null; orders = []; open = ''; write(null); pane('new'); if (of) read(true);
    };
  })();

  function slug(text) { return fold(text).replace(/ß/g, 'ss').replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 64); }
  saver.addEventListener('click', function () {
    var isNew = !draft.id, id = draft.id || slug(draft.manifest.label || '');
    if (id.length < 2) { note('It needs a name first.', false, true); title.focus(); return; }
    if (isNew && agentOf(id)) { note('There is already an agent called ' + id + '.', false, true); title.focus(); return; }
    var data = { manifest: draft.manifest, files: {} };
    if (draft.soul_shared_with) data.soul_shared_with = draft.soul_shared_with; else data.soul = draft.soul;
    Object.keys(FILES).slice(1).forEach(function (n) { var t = draft.files[n]; if (t && t.trim()) data.files[n] = t; else if (draft.had.indexOf(n) >= 0) data.files[n] = ''; });
    saver.disabled = true; var mine = draft;
    send('/sr/agents/' + encodeURIComponent(id), 'PUT', data).then(function () {
      return readAgents().then(function () {
        if (drift) drift.push('agent/' + id + ': saved here'); else drift = ['agent/' + id + ': saved here'];
        talk.roster(true); drawAgents(); if (draft !== mine) return;
        draft.id = id; draft.had = Object.keys(data.files).filter(function (n) { return data.files[n]; }); clean = print(); who = id; drawOrders(id);
        note('Saved. The agent works with it after the rollout.', true); changed();
        if (isNew) { set(head('builder'), ':scope > .title > .meta', id); show(q(':scope > .switch', head('builder')), true); show(remove, true); history.replaceState({ steps: steps }, '', at('#build=' + id)); }
      });
    }).catch(function (err) { note('Not saved: ' + err.message, false, true); saver.disabled = false; });
  });
  rollout.addEventListener('click', function () {   // all that is pending goes at once: the gateway is brought to what is saved here
    rollout.disabled = true; stateNote.textContent = 'Rolling out …'; state.classList.remove('is-bad');
    json('/sr/agents/deploy', { method: 'POST' }).then(function (d) { drift = d.in_sync === false && !d.applied ? d.drift || [] : []; note('Rolled out. The next conversation is with this version.'); drawAgents(); },
      function (err) { note('Not rolled out: ' + err.message, true, true); }).then(function () { rollout.disabled = false; });
  });
  var sure = 0;
  function disarm() { sure = 0; remove.textContent = 'Delete agent'; }
  remove.addEventListener('click', function () {   // asked twice; the folder goes to the trash, not away
    if (!sure) { sure = 1; remove.textContent = 'Delete for good? Press again'; setTimeout(function () { if (sure === 1) disarm(); }, 5000); return; }
    sure = 2; var id = draft.id;
    json('/sr/agents/' + encodeURIComponent(id), { method: 'DELETE' }).then(function () { draft = null; return Promise.all([readAgents(), readDrift()]); })
      .then(function () { talk.roster(true); drawAgents(); swap(''); }, function (err) { disarm(); note('Not deleted: ' + err.message, false, true); });
  });
  window.addEventListener('beforeunload', function (e) { if (dirty() || skillDirty() || Object.keys(waiting.build).length || Object.keys(waiting.skill).length) { e.preventDefault(); e.returnValue = ''; } });

  /* ---- a skill: its files, to be read and written ---- */
  var K = view.skill, kEditor = q('.editor', K), kChips = q('.select-chip-row', K), kChip = q('.select-chip', kChips).cloneNode(true), kText = q('textarea', K), kSave = button(K, 'save'), kNew = button(K, 'new file'), kLink = q('.aside .nav-text', K).cloneNode(true);
  var skill = null, page = '', kNote = document.createElement('p'); kNote.className = 'none typo-small'; kNote.setAttribute('role', 'status'); q('.actions', K).appendChild(kNote);
  var kName = document.createElement('input'); kName.className = 'file-name typo-small'; kName.setAttribute('aria-label', 'Name of the new file'); kName.placeholder = 'NOTES.md'; kNew.parentNode.insertBefore(kName, kNew.nextSibling); show(kName, false);
  function skillDirty() { return !!skill && skill.files.some(function (f) { return f.content !== f.was; }); }
  function usedBy(v, list) {
    var box = q('.aside', v), label = q('.label.typo-label', box); qa('.nav-text, .none', box).forEach(function (n) { n.remove(); }); var after = label;
    (list.length ? list : [null]).forEach(function (a) {
      var el; if (a) { el = kLink.cloneNode(true); set(el, '.label', a.label); el.setAttribute('href', at('#build=' + a.id)); } else { el = document.createElement('p'); el.className = 'none typo-small'; el.textContent = 'No agent.'; }
      after.parentNode.insertBefore(el, after.nextSibling); after = el;
    });
    var n = q('.note', box); if (n) show(n, list.length > 0);
  }
  function taken(name) {   // puts the skill one leaves aside when it was changed; true when this one was waiting
    if (skillDirty()) waiting.skill[skill.name] = skill; var kept = waiting.skill[name]; delete waiting.skill[name]; if (!kept) return false;
    skill = kept; page = 'SKILL.md'; kNote.textContent = ''; drawSkill(); view_('skill'); return true;
  }
  function openSkill(name) {
    if (skill && skill.name === name) { view_('skill'); return; }
    if (taken(name)) return;
    json('/sr/agents/skills/' + encodeURIComponent(name)).then(function (d) {
      if (place('skill') !== name) return;
      d.files.forEach(function (f) { f.was = f.content; }); d.files.sort(function (a, b) { return (b.path === 'SKILL.md') - (a.path === 'SKILL.md') || a.path.localeCompare(b.path); });
      skill = d; page = 'SKILL.md'; kNote.textContent = ''; drawSkill(); view_('skill');
    }, function (err) { if (err.status === 404) swap('#skills'); else { failed = err.message; drawSkills(); swap('#skills'); } });
  }
  function newSkill() { if (skill && skill.isNew) { view_('skill'); return; } if (taken('')) return; skill = { name: '', isNew: true, files: [{ path: 'SKILL.md', was: '', content: '---\nname: \ndescription: When to use it, in one sentence. This line is what the agent knows of the skill.\n---\n\n' }] }; page = 'SKILL.md'; kNote.textContent = 'The name in the second line becomes the name of the skill.'; drawSkill(); view_('skill'); kText.focus(); }
  function drawSkill() {
    set(kEditor, ':scope > .title', skill.name || 'New skill'); set(K, '.top > .meta', count(skill.files.length, 'file') + (skill.root === 'platform' ? ' · part of mora02' : ' · yours'));
    kChips.textContent = '';
    skill.files.forEach(function (f) { var c = kChip.cloneNode(true), t = [].filter.call(c.childNodes, function (n) { return n.nodeType === 3; })[0]; if (t) t.nodeValue = f.path; else c.insertBefore(document.createTextNode(f.path), c.firstChild); c.dataset.path = f.path; c.setAttribute('aria-pressed', String(f.path === page)); kChips.appendChild(c); });
    var f = now(); set(kEditor, '.cell-label > .label', f.path); kText.readOnly = f.content == null; kText.value = f.content == null ? 'This file is no text or too long to be edited here.' : f.content; grow(kText); show(kEditor.querySelector('.row-textarea-full'), true);
    usedBy(K, users('skills', skill.name)); kSave.disabled = !skillDirty();
  }
  function now() { return skill.files.filter(function (f) { return f.path === page; })[0] || skill.files[0]; }
  kChips.addEventListener('click', function (e) { var c = e.target.closest('.select-chip'); if (!c) return; e.stopPropagation(); page = c.dataset.path; drawSkill(); });
  kText.addEventListener('input', function () { if (!skill || kText.readOnly) return; now().content = kText.value; kText.style.height = 'auto'; kText.style.height = kText.scrollHeight + 'px'; kSave.disabled = !skillDirty(); });
  kNew.addEventListener('click', function () { show(kName, true); kName.value = ''; kName.focus(); });
  kName.addEventListener('keydown', function (e) {
    if (e.key === 'Escape') { show(kName, false); return; } if (e.key !== 'Enter') return; e.preventDefault();
    var n = kName.value.trim(); if (n && !/\.[a-z]+$/i.test(n)) n += '.md'; if (!n) return;
    if (!skill.files.some(function (f) { return f.path === n; })) skill.files.push({ path: n, content: '', was: null });
    page = n; show(kName, false); drawSkill(); kText.focus();
  });
  kSave.addEventListener('click', function () {
    var data = {}, name = skill.name, isNew = skill.isNew; skill.files.forEach(function (f) { if (f.content !== f.was) data[f.path] = f.content; });
    if (isNew) { name = slug((/^name:[ \t]*(.*)$/m.exec(data['SKILL.md'] || '') || [])[1] || ''); if (name.length < 2) { kNote.textContent = 'It needs a name: in the line that starts with "name:".'; return; }
      if (skills.some(function (s) { return s.name === name; })) { kNote.textContent = 'There is already a skill called ' + name + '.'; return; } }
    kSave.disabled = true;
    send('/sr/agents/skills/' + encodeURIComponent(name), 'PUT', { files: data }).then(function (d) {
      var kept = page; d.files.forEach(function (f) { f.was = f.content; }); d.files.sort(function (a, b) { return (b.path === 'SKILL.md') - (a.path === 'SKILL.md') || a.path.localeCompare(b.path); }); skill = d; page = kept; drawSkill();
      var u = users('skills', name); kNote.textContent = 'Saved.' + (u.length ? ' It reaches ' + u.map(function (a) { return a.label; }).join(', ') + ' with the next rollout.' : ' No agent uses it yet.');
      if (!drift) drift = []; u.forEach(function (a) { drift.push('agent/' + a.id + ': skill ' + name + ' changed'); });
      if (isNew) history.replaceState({ steps: steps }, '', at('#skill=' + name)); return readSkills().then(function () { drawSkills(); drawAgents(); });
    }).catch(function (err) { kNote.textContent = 'Not saved: ' + err.message; kSave.disabled = false; });
  });

  /* ---- a tool: what it does, what lies behind it, what agents did with it ----
   * One heading and one entry are drawn; every section is made of them. The words for people
   * come from agents/about.json, the ones the agent goes by stand at the end. */
  var W = view.tool, wArt = q('.article', W), wHead = q('.h3', wArt).cloneNode(true), taker = q('.take', wArt).cloneNode(true), wId = '';
  function part(title, rows, before) {   // rows: [name, right, text]
    if (!rows.length) return null;
    var h = wHead.cloneNode(true); h.textContent = title; wArt.insertBefore(h, before || null);
    rows.forEach(function (r) {
      var el = taker.cloneNode(true); set(el, '.name', r[0]); set(el, '.kind', r[1]); set(el, '.what', r[2]); show(q('.head', el), !!(r[0] || r[1])); show(q('.what', el), !!r[2]);
      wArt.insertBefore(el, before || null);
    });
    return h;
  }
  function callRow(c) {
    var by = c.agent ? (agentOf(c.agent) || {}).label || c.agent : 'Outside the chat', took = c.ms >= 1000 ? (c.ms / 1000).toFixed(1) + ' s' : '';
    return [by, [took, when(c.ts)].filter(Boolean).join(' · '), [c.asked, c.got && (c.ok ? '→ ' : 'Failed: ') + c.got].filter(Boolean).join('\n')];
  }
  function openTool(id) {
    var t = toolOf(id); if (!t) { if (ready) swap('#tools'); return; } wId = id;
    var a = t.about, inputs = (t.inputs || []).map(function (i) { return [i.name, [[].concat(i.type).join(' or '), i.required ? 'required' : ''].filter(Boolean).join(', '), i.what]; });
    set(wArt, '.title', plain(id)); set(wArt, '.description', a ? a.does : t.description || t.what); set(W, '.top > .meta', t.source === 'mcp' ? 'Part of the house' : 'Part of the gateway');
    tone(q('.aside > .static-badge', W), RISK[t.risk][0], RISK[t.risk][1]); qa('.take, .h3', wArt).forEach(function (n) { n.remove(); });
    if (a) {
      part('In use', [['Good for', '', a.good_for], ['Mind', '', a.careful]]);
      part('What lies behind', [['Code', '', (a.code || []).join('\n')], ['Reaches', '', (a.touches || []).join('\n')]]);
    }
    var next = part('What it is handed', inputs);
    if (a && t.description) { var told = part('What the agent is told', [['', '', t.description]]); next = next || told; }
    usedBy(W, users('tools', id)); view_('tool');
    json('/sr/agents/tools/' + encodeURIComponent(id) + '/calls').then(function (d) {
      if (wId !== id || !wArt.contains(next) && next) return;   // another tool is open, or this one was drawn again
      qa('[data-call]', wArt).forEach(function (n) { n.remove(); });
      var was = qa('.h3, .take', wArt), none = [['', '', t.source === 'mcp' ? 'None yet. They are kept from now on.' : 'None yet. Of the gateway\'s own tools only the use is kept, not what was asked.']];
      part('Last calls', (d.calls || []).length ? d.calls.map(callRow) : none, next);
      qa('.h3, .take', wArt).forEach(function (n) { if (was.indexOf(n) < 0) n.dataset.call = ''; });
    }, function () {});   // a service without the record: the page is complete without it
  }

  /* ---- which view, and the address ---- */
  function at(hash) { return location.pathname + location.search + hash; }   // <base href="../"> would send a bare # elsewhere
  function place(key) { var m = new RegExp('^#' + key + '=([^&]*)').exec(location.hash); return m ? decodeURIComponent(m[1]) : ''; }
  function view_(v) {
    var was = body.dataset.view; if (v !== 'chat' && panel && panel.isOpen()) panel.close();
    window.viewTurn(v);
    qa('.header > .switch .select-switch-option').forEach(function (k) { if (k.dataset.value === v && window.selectSwitchChoose) window.selectSwitchChoose(k); });
    qa('.view-tab', view[v]).forEach(function (t) { t.setAttribute('aria-selected', String(t.dataset.value === v)); });
    if (window.viewTabsPlace) window.viewTabsPlace(false);
    if (v !== was && v !== 'chat') view[v].scrollTop = 0;
    if (v === 'builder') level(); else if (v === 'skill') grow(kText);   // a hidden field has no height to measure
  }
  var steps = 0;   // how many of the browser's steps back are ours
  function go(hash) { if ((location.hash || '') === hash) { route(); return; } steps++; history.pushState({ steps: steps }, '', at(hash)); route(); }
  function swap(hash) { history.replaceState({ steps: steps }, '', at(hash)); route(); }
  function route() {
    var h = location.hash || '', s = /&session=([\w-]+)/.exec(h);
    if (place('agent')) openTalk(place('agent'), s && s[1]); else { turn++; sid = ''; busy = false; }
    if (place('agent')) return;
    if (!ready && h && h !== '#skills' && h !== '#tools') return;   // read first; the address is looked at again then
    if (place('build')) openBuilder(place('build')); else if (h === '#new') openBuilder(''); else if (place('skill')) openSkill(place('skill')); else if (h === '#newskill') newSkill();
    else if (place('tool')) openTool(place('tool')); else if (h === '#skills') { drawSkills(); view_('skills'); } else if (h === '#tools') { drawTools(); view_('tools'); } else { drawAgents(); view_('agents'); }
  }
  function back(home) { if (steps > 0) history.back(); else swap(home); }
  window.addEventListener('popstate', function (e) { steps = (e.state && e.state.steps) || 0; route(); });
  document.addEventListener('tab-change', function (e) { var v = e.detail.value; go(v === 'agents' ? '' : '#' + v); });
  qa('.header > .switch .select-switch').forEach(function (sw) { sw.addEventListener('switch-change', function (e) { go((e.detail.value === 'builder' ? '#build=' : '#agent=') + who); }); });
  button(q('.headline', view.agents), 'new agent').addEventListener('click', function () { go('#new'); });
  button(q('.headline', view.skills), 'new skill').addEventListener('click', function () { go('#newskill'); });
  button(q('.top', K), 'back').addEventListener('click', function () { back('#skills'); }); button(q('.top', W), 'back').addEventListener('click', function () { back('#tools'); });
  document.addEventListener('click', function (e) {   // links of our own stay in the page
    var a = e.target.closest && e.target.closest('.aside a[href*="#"]'); if (!a || e.ctrlKey || e.metaKey || e.shiftKey) return;
    e.preventDefault(); go('#' + a.getAttribute('href').split('#')[1]);
  });

  route();
  var firm = function (p, take_) { return p.then(take_, function (err) { console.warn('agents page:', err); }); };
  Promise.all([readAgents(), readSkills(), json('/sr/agents/tools').then(function (d) { tools = d.tools || []; tools.forEach(function (t) { t.what = whole(t.what || ''); }); }), readTalks(), firm(json('/sr/agents/limits'), function (d) { limits = d.limits || []; })])
    .then(function () { ready = true; }, function (err) { ready = true; failed = 'The agents could not be read (' + err.message + ').'; })
    .then(function () { drawSkills(); drawTools(); drawAgents(); route(); });
  firm(json('/sr/agents/models'), function (d) { models = d.models || []; if (draft) drawModels(); if (place('agent')) headAgent('chat', agentOf(who)); });
  readDrift().then(function () { if (ready) drawAgents(); if (draft && draft.id && !dirty() && pending(draft.id)) note('Saved, but not rolled out: the agent does not work with this version yet.', true); });
})();
