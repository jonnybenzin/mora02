/* The dashboard (next/dashboard.html): the profile of the local model, the graphics card, what
 * the APIs cost and which services run. Live: each block asks again on its own beat while the
 * page can be seen.
 *
 * Nothing here draws: rows and cards are the samples from Penpot, cloned; the look is the
 * compiled CSS. A block is found by the words of its headline (GPU utilization, Cost overall,
 * ...): the headline may move, but must keep its first word or two.
 *
 * Asked: /sr/llm/*, /sr/system/gpu, /sr/system/services, /sr/tts/chatterbox/*, /sr/vram/free,
 * /sr/costs/overview, /sr/costs/refresh (script-runner), /sessions for the titles of chats. */
(function () {
  if (!document.body || document.body.dataset.screen !== 'dashboard') return;
  var board = document.querySelector('.body > .content > .board'); if (!board) return;
  var SR = API_BASE + '/sr', SWITCH_MS = 240000;   // the host gives a profile this long to come up
  function q(s, el) { return (el || board).querySelector(s); }
  function qa(s, el) { return Array.prototype.slice.call((el || board).querySelectorAll(s)); }
  function words(el) { return el ? el.textContent.trim().toLowerCase().replace(/\s+/g, ' ') : ''; }
  function set(el, text) { if (el && el.textContent !== text) el.textContent = text; }
  function show(el, on) { if (el) el.classList.toggle('is-hidden', !on); }
  function two(n) { return String(n).padStart(2, '0'); }
  function when(ts) { var d = new Date(ts); return !ts || isNaN(d) ? '' : two(d.getDate()) + '/' + two(d.getMonth() + 1) + '/' + d.getFullYear() + ' ' + two(d.getHours()) + ':' + two(d.getMinutes()); }
  function headline(start) { return qa('.typo-h3').filter(function (h) { return words(h).indexOf(start) === 0; })[0]; }
  function block(start) { var h = headline(start); return h && h.closest('.col'); }
  function trigger(box, start) { return box && qa('.trigger', box).filter(function (t) { return words(t).indexOf(start) === 0; })[0]; }
  function call(path, init) {
    return fetch(SR + path, init).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (d) {
        if (!r.ok) throw new Error(d.detail || d.message || d.error || 'HTTP ' + r.status);
        return d;
      });
    });
  }
  /* Asks now and then every `ms`, one question at a time; a page in the background asks nothing. */
  function every(ms, ask) {
    var busy = false;
    function go() { if (busy || document.hidden) return; busy = true; Promise.resolve(ask()).then(done, done); }
    function done() { busy = false; }
    setInterval(go, ms); document.addEventListener('visibilitychange', go); go();
    return go;
  }
  function meter(box, share) { var f = box && q('.value-meter .fill', box); if (f) f.style.setProperty('--value', String(Math.max(0, Math.min(1, share || 0)))); }
  /* Keeps the rows of a drawn table and fills them again: same place, same element. */
  function table(box) {
    var el = box && q('.table', box), first = el && q(':scope > .row', el); if (!first) return function () {};
    var pattern = first.cloneNode(true), name = words(q('.typo-h3', box));
    qa(':scope > .row', el).forEach(function (r) { r.remove(); }); el.tabIndex = 0; el.setAttribute('role', 'list'); el.setAttribute('aria-label', name);
    return function (list, fill) {
      var there = qa(':scope > .row', el);
      while (there.length > list.length) there.pop().remove();
      while (there.length < list.length) { var r = pattern.cloneNode(true); r.setAttribute('role', 'listitem'); el.appendChild(r); there.push(r); }
      list.forEach(function (item, i) { fill(there[i], item); });
    };
  }

  /* ---- euros ---- */
  function euro(n) {   // cents as a rule; what is less than one shows its first two digits
    var d = !n ? 2 : n < 0.01 ? Math.min(6, 1 - Math.floor(Math.log10(n))) : 2;
    return Number(n || 0).toLocaleString('de-DE', { minimumFractionDigits: d, maximumFractionDigits: d });
  }
  function paid(e) { return e.open ? (e.eur ? '≥ ' + euro(e.eur) : '?') : euro(e.eur); }   // open: more was used than has a price here
  function openWords(e) { return e.open ? e.open + (e.open === 1 ? ' call' : ' calls') + ' cost more than is known here' : ''; }
  function since(range) {
    var d = new Date(); d.setHours(0, 0, 0, 0);
    if (range === 'week') d.setDate(d.getDate() - (d.getDay() + 6) % 7);
    else if (range === 'month') d.setDate(1);
    else if (range === 'year') d.setMonth(0, 1);
    else if (range !== 'day') return '';
    return d.toISOString();
  }

  /* ---- the tabs: Dashboard and User ---- */
  var title = q('.headline > *'), rows = q(':scope > .rows'), empty = document.createElement('p');
  empty.className = 'typo-body dash-empty is-hidden'; empty.textContent = 'Nothing to set here yet.'; board.appendChild(empty);
  function tab(name) {
    var user = name === 'user'; set(title, user ? 'User' : 'Dashboard'); show(rows, !user); show(empty, user);
    if (window.pageFade) pageFade(user ? empty : rows);
  }
  var tabs = document.querySelector('.body > .header .view-tabs');
  if (tabs) new MutationObserver(function () {
    var on = tabs.querySelector('.view-tab[aria-selected="true"]'), name = on && on.dataset.value;
    if (name && name !== tabs.dataset.shown) { tabs.dataset.shown = name; tab(name); }
  }).observe(tabs, { subtree: true, attributes: true, attributeFilter: ['aria-selected'] });
  if (tabs) tabs.dataset.shown = 'dashboard';
  var shut = Array.prototype.filter.call(document.querySelectorAll('.body > .header > .trigger'), function (t) { return words(t) === 'close'; })[0];
  if (shut) shut.addEventListener('click', function () {
    if (history.length > 1 && document.referrer.indexOf(location.origin + '/') === 0) history.back();
    else location.href = new URL('next/chat.html', document.baseURI).href;
  });

  /* ---- the profile ---- */
  var profile = headline('profile').closest('.row'), keysBox = q('.select-switch', profile), busyBox = q('.switching', profile), wrong = q('.error', profile);
  var key = q('.select-switch-option', keysBox).cloneNode(true), profiles = [], switching = false;
  busyBox.setAttribute('role', 'status'); wrong.setAttribute('role', 'alert');
  function complain(text) { set(q('.static-error > :first-child', wrong), text); wrong.title = text; show(wrong, !!text); show(busyBox, !text && switching); }
  show(busyBox, false); show(wrong, false);
  q('.trigger', wrong).addEventListener('click', function () { complain(''); });
  function light(name) {
    qa('.select-switch-option', keysBox).forEach(function (k) { if (k.dataset.value === name) selectSwitchChoose(k); });
  }
  function readProfiles() {
    if (switching) return;
    return call('/llm/profiles').then(function (d) {
      if (switching) return;
      var names = (d.profiles || []).map(function (p) { return p.name; }).join();
      if (names !== profiles.join()) {
        profiles = names.split(','); keysBox.textContent = '';
        d.profiles.forEach(function (p) {
          var k = key.cloneNode(true); k.dataset.value = p.name; k.title = [p.description, p.vram].filter(Boolean).join(' · ');
          k.setAttribute('aria-checked', 'false'); k.tabIndex = -1; set(q('.label', k), p.label); keysBox.appendChild(k);
        });
        if (keysBox.firstElementChild) keysBox.firstElementChild.tabIndex = 0;
      }
      if (d.current) light(d.current.name);
      keysBox.dataset.current = d.current ? d.current.name : '';
    }, function (e) { if (!profiles.length) { keysBox.textContent = ''; complain('Profiles not read: ' + e.message); } });
  }
  keysBox.textContent = ''; keysBox.setAttribute('aria-label', 'Profile of the local model');
  keysBox.addEventListener('switch-change', function (e) {
    var name = e.detail.value, from = keysBox.dataset.current, began = Date.now(); if (switching || name === from) return;
    switching = true; complain(''); meter(busyBox, 0);
    qa('.select-switch-option', keysBox).forEach(function (k) { k.disabled = true; });
    // nobody knows how far it is: the bar nears its end and reaches it when the model answers
    var tick = setInterval(function () { meter(busyBox, 0.95 * (1 - Math.exp(-3 * (Date.now() - began) / SWITCH_MS))); }, 1000);
    call('/llm/switch', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ profile: name }) }).then(function (d) {
      return new Promise(function (ok, no) {
        (function ask() {
          if (Date.now() - began > SWITCH_MS + 60000) return no(new Error('no answer after five minutes'));
          setTimeout(function () {
            call('/llm/switch/' + encodeURIComponent(d.request_id)).then(function (s) { s.status === 'done' ? ok(s.result || {}) : ask(); }, ask);
          }, 1500);
        })();
      });
    }).then(function (r) { if (!r.ok) throw new Error(r.message || 'unknown error'); return ''; })
      .catch(function (err) {
        light(from);
        return /insufficient vram/i.test(err.message) ? 'Not enough GPU memory' + err.message.replace(/^.*?insufficient vram/i, '') + '. Free some, then try again.' : 'Not switched: ' + err.message;
      })
      .then(function (said) {
        clearInterval(tick); switching = false; show(busyBox, false); complain(said);
        qa('.select-switch-option', keysBox).forEach(function (k) { k.disabled = false; });
        readProfiles(); readGpu();
      });
  });

  /* ---- the graphics card ---- */
  var load = block('gpu'), vram = block('vram'), procs = block('processes'), fillProcs = table(procs);
  procs.classList.add('is-long');
  var loadText = q('.board > :first-child', load), memory = qa('.value', vram);
  // The driver itself has a new load figure every 0.6 s; one question takes 0.15 s, half of it on one CPU core
  var readGpu = every(1000, function () {
    return call('/system/gpu').then(function (g) {
      set(loadText, g.utilization == null ? '–' : g.utilization + '%'); meter(load, g.utilization / 100);
      load.title = [g.name, g.temperature_c != null && g.temperature_c + ' °C', g.power_w != null && Math.round(g.power_w) + ' W'].filter(Boolean).join(' · ');
      set(memory[0], String(g.memory_used_mb)); set(memory[1], String(g.memory_total_mb)); meter(vram, g.memory_used_mb / g.memory_total_mb);
      fillProcs(g.processes || [], function (r, p) { set(q('.pid', r), String(p.pid)); set(q('.name', r), p.name); r.title = p.command; set(q('.memory', r), p.memory_mb == null ? '–' : String(p.memory_mb)); });
      procs.title = g.processes ? '' : 'The list needs pid: host on blender-worker';
    }, function (e) {
      set(loadText, '–'); set(memory[0], '–'); set(memory[1], '–'); meter(load, 0); meter(vram, 0); fillProcs([]); load.title = vram.title = procs.title = e.message;
    });
  });
  function press(button, word, work) {   // a button that says what it is doing, and an error where the profile's stands
    var said = button.textContent; button.disabled = true; button.textContent = word; complain('');
    return work().catch(function (e) { complain(e.message); }).then(function () { button.disabled = false; button.textContent = said; readGpu(); });
  }
  var free = trigger(vram, 'free');
  free.addEventListener('click', function () {
    press(free, 'Freeing …', function () {
      return call('/vram/free', { method: 'POST' }).then(function (d) {
        if (!d.success) throw new Error('Not freed: ' + Object.keys(d.results || {}).map(function (k) { return k + ': ' + d.results[k].message; }).join(', '));
        return new Promise(function (r) { setTimeout(r, 1500); });   // ComfyUI lets go a moment after it said so
      });
    });
  });

  /* ---- chatterbox: the voice that takes 4 GB of the card ---- */
  var voice = trigger(vram, 'stop chatterbox'), voiceState = voice && q('.typo-meta:last-child', voice.parentNode), voiceBusy = '';
  function voiceSays(d) {
    var on = d.running, ready = on && d.healthy;
    if (voiceBusy === 'start' && ready || voiceBusy === 'stop' && !on) voiceBusy = '';
    set(voiceState, voiceBusy === 'stop' ? 'stopping' : ready ? 'active' : on || voiceBusy ? 'starting' : 'off');
    set(voice, (on || voiceBusy === 'start' ? 'Stop' : 'Start') + ' chatterbox'); voice.dataset.on = on ? '1' : ''; voice.disabled = !!voiceBusy;
  }
  var readVoice = voice ? every(5000, function () {
    return call('/tts/chatterbox/status').then(voiceSays, function () { set(voiceState, 'unknown'); });
  }) : function () {};
  if (voice) voice.addEventListener('click', function () {
    var todo = voice.dataset.on ? 'stop' : 'start'; voiceBusy = todo; voice.disabled = true; set(voiceState, todo === 'stop' ? 'stopping' : 'starting'); complain('');
    call('/tts/chatterbox/' + todo, { method: 'POST' }).then(null, function (e) { voiceBusy = ''; complain('Chatterbox: ' + e.message); }).then(function () { if (todo === 'stop') voiceBusy = ''; readVoice(); readGpu(); });
    if (todo === 'start') setTimeout(function () { if (voiceBusy === 'start') { voiceBusy = ''; readVoice(); } }, 180000);
  });

  /* ---- costs ---- */
  var NAMES = { anthropic: 'Anthropic', google: 'Google', fal: 'fal.ai', openai: 'OpenAI', perplexity: 'Perplexity' };
  var TONES = { anthropic: 'pink', google: 'green', fal: 'orange' }, SPARE = ['purple', 'orange', 'green', 'pink'];   // blue is the system's own colour: only Other has it
  var overall = block('cost overall'), perApi = block('cost per api'), perRun = block('cost per run'), fillApi = table(perApi), fillRuns = table(perRun);
  perRun.classList.add('is-long');
  var ranges = q('.select-switch', overall), sum = ranges.parentNode.firstElementChild, update = trigger(overall, 'update'), updated = update.parentNode.querySelector('.typo-meta');
  var bars = q('.value-meter-multi .track', perApi), RANGE = 'dashboard_range', range = 'all', pricesAt = '', note = '';
  try { range = localStorage.getItem(RANGE) || 'all'; } catch (e) { /* asked again next time */ }
  function lightRange(box, name) { qa('.select-switch-option', box).forEach(function (k) { if (k.dataset.value === name) selectSwitchChoose(k); }); }
  lightRange(ranges, range);
  ranges.setAttribute('aria-label', 'Time span'); set(headline('cost per run'), 'Cost per run/chat'); set(q('.table > .header > :first-child', perRun), 'Run/Chat ID');
  function sayPrices() { set(updated, note || (pricesAt ? 'last updated: ' + when(pricesAt) : 'prices never fetched')); updated.title = updated.textContent; }
  function apis(list) {   // the four dearest, the rest in one
    var out = list.slice(0, list.length > 5 ? 4 : 5), rest = list.slice(out.length);
    var taken = out.map(function (p) { return TONES[p.provider]; }), spare = SPARE.filter(function (t) { return taken.indexOf(t) < 0; });
    out = out.map(function (p) { return { name: NAMES[p.provider] || p.provider, eur: p.eur, open: p.open, tone: TONES[p.provider] || spare.shift() || 'blue' }; });
    if (rest.length) out.push({ name: 'Other', eur: rest.reduce(function (n, p) { return n + p.eur; }, 0), open: rest.reduce(function (n, p) { return n + p.open; }, 0), tone: 'blue' });
    return out;
  }
  var chats = {}, asked = {};
  function readTitles(entries) {   // a chat's title is the pilot's; asked for once per unknown chat
    var open = entries.filter(function (e) { return e.kind === 'chat' && !asked[e.id]; }); if (!open.length) return Promise.resolve();
    open.forEach(function (e) { asked[e.id] = true; });
    return fetch(API_BASE + '/sessions?limit=200').then(function (r) { return r.json(); }).then(function (d) { (d.sessions || []).forEach(function (s) { chats[s.session_id] = s.title; }); }, function () { /* the ID then */ });
  }
  var COMMAND = { 'image.generate': '/img', 'image.edit': '/img', 'video.generate': '/vid', 'image.expand': '/expand', 'image.render': '/sketch', 'image.upscale': '/upscale' };
  function model(name) {   // as people call it: "Sonnet 5.6", "Nano Banana Pro"
    var c = /^claude-([a-z]+)-(\d+)(?:-(\d{1,2}))?(?:-|$)/.exec(name); if (c) return c[1].charAt(0).toUpperCase() + c[1].slice(1) + ' ' + c[2] + (c[3] ? '.' + c[3] : '');
    return /^gemini-2\.5-flash-image/.test(name) ? 'Nano Banana' : /^gemini-3\.1-flash-image/.test(name) ? 'Nano Banana 2' : /^gemini-3-pro-image/.test(name) ? 'Nano Banana Pro' : /flux.*ultra/i.test(name) ? 'Flux 1.1 Pro Ultra' : name;
  }
  function what(e) {
    var with_ = e.models.map(model).join(', ');
    if (e.kind === 'chat') return 'Chat · ' + (chats[e.id] || with_);
    if (e.origin === 'agent') return 'Agent · ' + (e.agent_id || e.name || with_);
    if (e.origin === 'command') return (COMMAND[e.ops[0]] || e.name || e.ops[0] || 'Command') + ' · ' + with_;
    return [e.name || e.ops[0] || 'Call', with_].join(' · ');
  }
  function lead(e) {   // where an entry can be looked at
    if (e.kind === 'run') return new URL('next/flows.html#run=' + encodeURIComponent(e.id), document.baseURI).href;
    return e.kind === 'chat' ? new URL('next/chat.html', document.baseURI).href : '';
  }
  function go(e) { var to = lead(e); if (!to) return; if (e.kind === 'chat') { try { sessionStorage.setItem('pilot_next_sid', e.id); } catch (err) { /* a new chat then */ } } location.href = to; }
  function leads(el, e) {
    el.dataset.link = lead(e) ? '1' : ''; el.onclick = function () { if (!String(window.getSelection())) go(e); };
    el.onkeydown = function (k) { if (k.key === 'Enter' && k.target === el) { k.preventDefault(); go(e); } };
    if (lead(e)) { el.tabIndex = 0; el.setAttribute('role', 'link'); } else { el.removeAttribute('tabindex'); el.setAttribute('role', 'listitem'); }
  }
  var turn = 0;
  function readCosts() {
    var mine = ++turn;
    return call('/costs/overview?latest=30&since=' + encodeURIComponent(since(range))).then(function (d) {
      if (mine !== turn) return;   // another span was chosen since
      // from a thousand on the cents go: the figure is drawn for six digits
      set(sum, d.total.eur >= 1000 ? Math.round(d.total.eur).toLocaleString('de-DE') : Number(d.total.eur).toLocaleString('de-DE', { minimumFractionDigits: 2, maximumFractionDigits: 2 }));
      overall.title = [d.total.calls + ' paid calls', '$' + d.total.usd.toFixed(4), openWords(d.total)].filter(Boolean).join(' · ');
      var list = apis(d.providers), all = list.reduce(function (n, p) { return n + p.eur; }, 0);
      bars.textContent = '';
      list.forEach(function (p) { if (!p.eur) return; var b = document.createElement('div'); b.className = 'fill tone-' + p.tone; b.style.setProperty('--value', String(p.eur / all)); b.title = p.name; bars.appendChild(b); });
      fillApi(list, function (r, p) {
        var dot = q('.static-dot', r); dot.className = 'static-dot static-dot--' + p.tone + (p.tone === 'gray' ? '' : ' is-active');
        set(dot.nextElementSibling, p.name); set(r.lastElementChild, paid(p)); r.title = openWords(p);
      });
      pricesAt = d.prices_at; sayPrices();
      var newest = d.latest;
      function draw() { fillRuns(newest, function (r, e) { set(q('.name', r), e.short_id); set(q('.memory', r), paid(e)); r.title = [what(e), when(e.time), openWords(e)].filter(Boolean).join(' · '); leads(r, e); }); }
      draw(); readTitles(newest).then(draw);
    }, function (e) { if (mine !== turn) return; set(sum, '–'); bars.textContent = ''; fillApi([]); fillRuns([]); overall.title = e.message; set(updated, 'costs not read'); updated.title = e.message; });
  }
  every(5000, readCosts);
  ranges.addEventListener('switch-change', function (e) { range = e.detail.value; try { localStorage.setItem(RANGE, range); } catch (err) { /* for this visit then */ } readCosts(); });
  update.addEventListener('click', function () {
    update.disabled = true; note = 'updating …'; sayPrices();
    call('/costs/refresh', { method: 'POST' }).then(function (d) {
      var n = (d.changed || []).length + (d.new || 0);
      note = (d.problems || []).length ? 'not all read: ' + d.problems[0] : n ? n + (n === 1 ? ' price' : ' prices') + ' changed' : 'no changes';
    }, function (e) { note = 'not updated: ' + e.message; }).then(function () {
      update.disabled = false; sayPrices(); readCosts(); setTimeout(function () { note = ''; sayPrices(); }, 8000);
    });
  });

  /* ---- see all: the list over the page ---- */
  var over = null, coming = null, before = null, held = [], entries = [], origin = 'all', span = 'all', allTurn = 0;
  var ORIGIN = { flows: 'flow', commands: 'command', agents: 'agent', chats: 'chat' };
  function build() {
    coming = coming || window.drawnDoc().then(function (doc) {
      var drawn = doc.querySelector('.overlay-list'); if (!drawn) throw new Error('overlay-list is not in the gallery');
      over = document.importNode(drawn, true); over.setAttribute('role', 'dialog'); over.setAttribute('aria-modal', 'true'); over.tabIndex = -1;
      set(q('.title', q('.headline', over)), 'Cost per run/chat'); over.setAttribute('aria-label', 'Cost per run/chat');
      over.pattern = q('.list-row', over).cloneNode(true); over.rule = q('.list > .static-divider', over).cloneNode(true);
      var x = q('.bar > .trigger', over); x.setAttribute('aria-label', 'Close'); x.addEventListener('click', close);
      over.addEventListener('click', function (e) { if (e.target === over || e.target.matches('.bar')) close(); });
      qa('.select-chip', over).forEach(function (c) {
        c.addEventListener('click', function (e) { e.stopPropagation(); origin = words(c); chips(); drawAll(); });   // one at a time, not each for itself
      });
      q('.select-switch', over).addEventListener('switch-change', function (e) { span = e.detail.value; readAll(); });
      trigger(q('.footer', over), 'export table').addEventListener('click', exportTable);
      trigger(q('.footer', over), 'export pdf').addEventListener('click', exportPdf);
    });
    coming.catch(function () { coming = null; });
    return coming;
  }
  function chips() { qa('.select-chip', over).forEach(function (c) { c.setAttribute('aria-pressed', String(words(c) === origin)); }); }
  function chosen() { return entries.filter(function (e) { return origin === 'all' || e.origin === ORIGIN[origin]; }); }
  function sumOf(list) { return { eur: list.reduce(function (n, e) { return n + e.eur; }, 0), open: list.reduce(function (n, e) { return n + e.open; }, 0) }; }
  function drawAll(said) {
    var list = q('.list', over), some = chosen(); list.textContent = '';
    if (said || !some.length) { var p = document.createElement('p'); p.className = 'typo-body dash-empty'; p.textContent = said || 'Nothing paid for here.'; list.appendChild(p); }
    else list.appendChild(over.rule.cloneNode(true));
    if (!said) some.forEach(function (e) {
      var r = over.pattern.cloneNode(true); set(q('.title', r), e.short_id); q('.title', r).title = e.id; set(q('.text', r), what(e) + (e.failed ? ' · ' + e.failed + ' failed' : '')); set(q('.meta', r), when(e.time));
      set(q('.badge .label', r), paid(e) + ' €'); r.title = openWords(e); leads(r, e); list.appendChild(r); list.appendChild(over.rule.cloneNode(true));
    });
    set(q('.headline .total', over), said ? '' : paid(sumOf(some)) + ' €');
    qa('.footer .trigger', over).forEach(function (t) { t.disabled = !!said || !some.length; });
  }
  function readAll() {
    var mine = ++allTurn;
    return call('/costs/overview?since=' + encodeURIComponent(since(span))).then(function (d) {
      if (mine !== allTurn) return; entries = d.entries; drawAll(); return readTitles(entries).then(function () { if (mine === allTurn) drawAll(); });
    }, function (e) { if (mine === allTurn) { entries = []; drawAll('The costs could not be read (' + e.message + ').'); } });
  }
  function open() {
    build().then(function () {
      if (over.isConnected) return;
      span = range; origin = 'all'; entries = []; before = document.activeElement;
      held = Array.prototype.filter.call(document.body.children, function (n) { return !n.inert && !/^(SCRIPT|STYLE)$/.test(n.nodeName); }); held.forEach(function (n) { n.inert = true; });
      document.body.appendChild(over); chips(); lightRange(q('.select-switch', over), span); drawAll('Loading …'); over.focus({ preventScroll: true }); readAll();
    }, function (e) { complain('List not opened: ' + e.message); });
  }
  function close() { if (!over || !over.isConnected) return; allTurn++; held.forEach(function (n) { n.inert = false; }); over.remove(); if (before && before.isConnected) before.focus({ preventScroll: true }); }
  window.addEventListener('keydown', function (e) { if (e.key === 'Escape' && over && over.isConnected) { e.preventDefault(); e.stopImmediatePropagation(); close(); } }, true);
  trigger(perRun, 'see all').addEventListener('click', open);

  function stamp() { var d = new Date(); return String(d.getFullYear()).slice(2) + two(d.getMonth() + 1) + two(d.getDate()) + '-' + two(d.getHours()) + two(d.getMinutes()); }
  function exportTable() {   // semicolons and decimal commas: what a German Excel opens as columns
    function cell(v) { v = String(v == null ? '' : v); if (/^[=+\-@\t]/.test(v)) v = "'" + v; return /[";\n]/.test(v) ? '"' + v.replace(/"/g, '""') + '"' : v; }
    function num(n) { return String(+Number(n).toFixed(8)).replace('.', ','); }
    var lines = [['Time', 'ID', 'Origin', 'What', 'Models', 'Calls', 'EUR', 'USD', 'Complete']].concat(chosen().map(function (e) {
      return [when(e.time), e.id, e.origin, what(e), e.models.join(', '), e.calls, num(e.eur), num(e.usd), e.open ? 'no' : 'yes'];
    }));
    var a = document.createElement('a'); a.href = URL.createObjectURL(new Blob(['\ufeff' + lines.map(function (l) { return l.map(cell).join(';'); }).join('\r\n')], { type: 'text/csv;charset=utf-8' }));
    a.download = 'costs-' + span + '_' + stamp() + '.csv'; document.body.appendChild(a); a.click(); a.remove(); setTimeout(function () { URL.revokeObjectURL(a.href); }, 10000);
  }
  function exportPdf() {   // the browser prints it; "Save as PDF" is the target it offers
    var f = document.createElement('iframe'); f.setAttribute('aria-hidden', 'true'); f.style.cssText = 'position:fixed;width:0;height:0;border:0;right:0;bottom:0'; document.body.appendChild(f);
    var d = f.contentDocument, some = chosen();
    function el(tag, text, to) { var n = d.createElement(tag); if (text != null) n.textContent = text; to.appendChild(n); return n; }
    el('style', '@page{size:A4;margin:16mm}body{font:10pt sans-serif;color:#000}h1{font-size:16pt;margin:0 0 2mm}p{margin:0 0 6mm}table{width:100%;border-collapse:collapse}th,td{text-align:left;padding:1.5mm 2mm;border-bottom:.2mm solid #bbb;vertical-align:top}th:last-child,td:last-child{text-align:right;white-space:nowrap}thead{display:table-header-group}tr{break-inside:avoid}', d.head);
    var name = document.title; document.title = 'costs-' + span + '_' + stamp(); d.title = document.title;   // the file name the browser suggests
    el('h1', 'Cost per run/chat', d.body);
    el('p', [{ day: 'Today', week: 'This week', month: 'This month', year: 'This year', all: 'All' }[span], origin === 'all' ? 'everything' : origin, some.length + ' entries', paid(sumOf(some)) + ' €', 'as of ' + when(new Date())].join(' · '), d.body);
    var t = el('table', null, d.body), h = el('tr', null, el('thead', null, t)), b = el('tbody', null, t);
    ['Time', 'ID', 'What', 'EUR'].forEach(function (w) { el('th', w, h); });
    some.forEach(function (e) { var r = el('tr', null, b); [when(e.time), e.short_id, what(e), paid(e)].forEach(function (w) { el('td', w, r); }); });
    f.contentWindow.addEventListener('afterprint', function () { document.title = name; setTimeout(function () { f.remove(); }, 0); });
    f.contentWindow.focus(); f.contentWindow.print();
    if (over.isConnected) { window.focus(); over.focus({ preventScroll: true }); }   // or Escape would go to the frame
  }

  /* ---- services ---- */
  var cards = q('.card-mini', headline('services').closest('.col')).parentNode, card = q('.card-mini', cards).cloneNode(true); cards.textContent = '';
  every(10000, function () {
    return call('/system/services').then(function (d) { return d.services; }, function (e) {
      return [{ label: 'Services not read', state: 'down', detail: e.message }];
    }).then(function (list) {
      while (cards.children.length > list.length) cards.lastElementChild.remove();
      while (cards.children.length < list.length) cards.appendChild(card.cloneNode(true));
      list.forEach(function (s, i) {
        var c = cards.children[i], tone = { ok: 'blue', starting: 'orange' }[s.state] || 'red', dot = q('.static-dot', c), badge = q('.static-badge', c);
        dot.className = 'static-dot static-dot--' + tone + ' is-active';
        badge.className = 'static-badge static-badge--' + (tone === 'red' ? 'red' : 'blue');
        set(q('.title', c), s.label); set(q('.label', badge), s.state === 'ok' && s.port ? 'port ' + s.port : s.detail); c.title = [s.container, s.port && 'port ' + s.port, s.detail].filter(Boolean).join(' · ');
      });
    });
  });
  every(20000, readProfiles);

  /* ---- tools: each trigger of the row opens one in a tab of its own ---- */
  var TOOLS = {
    'baserow': 'http://' + MORA02_HOST + ':8085/',
    'comfyui': 'http://localhost:8092/pilot/comfyui.html',   // bound to the machine itself; why the extra step: see that page
    'motion studio': 'http://localhost:8092/pilot/motion-lab.html',   // its Export reaches a service that answers on localhost only
    'pixel studio': new URL('next/pixel.html', document.baseURI).href
  };
  var tools = headline('tools');
  if (tools) qa('.trigger', tools.closest('.row')).forEach(function (t) {
    var to = TOOLS[words(t)]; if (!to) return;
    t.title = /^http:\/\/localhost:/.test(to) ? 'Opens in a new tab. Works only in a browser on mora02 itself.' : 'Opens in a new tab.';
    t.addEventListener('click', function () { window.open(to, '_blank', 'noopener'); });
  });
})();
