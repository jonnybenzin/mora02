/* The chat screen (next/chat.html), first slice: the thread shows real messages in the
 * compiled markup, the composer sends, the model switch sets the session's model.
 *
 * Nothing here draws: the markup of a message is the sample the designer drew in
 * Penpot (cloned once at start, then the thread is emptied), the look is the compiled
 * CSS, the motion is base.js. This file only moves data in and out of that markup:
 * POST /session/create, POST /chat/{sid} (SSE or JSON), POST /session/{sid}/model,
 * GET /session/{sid}/status for the cost. Markdown comes from marked (js/marked.min.js);
 * its tags (p, h2, pre, table) are styled by the same rules as the drawn prose sample. */
(function () {
  if (!document.body || document.body.dataset.screen !== 'chat') return;
  var q = function (s, el) { return (el || document).querySelector(s); };
  var thread = q('.chat-thread'), content = q('.page > .main > .row > .body > .content');
  var composer = q('.chat-composer'), sw = q('.llm-switcher .select-switch'), costEl = q('.llm-switcher .cost');
  if (!thread || !composer) return;

  // the drawn samples are the templates (js/thread.js). An answer's name is written in the tone
  // of the model's key in the switch (drawn there: green the local model, pink Claude's), on the
  // step the answer's own green is drawn at. Stand-in until an answer is drawn per tone
  // (user 2026-12-21: HAIKU stood in green).
  /* The key of the local model. Drawn is a sample ("QWEN 27B"); which model answers is the
   * profile that is loaded, so the key is named after that (user 2026-12-28). The pilot knows
   * the local model as `qwen` whatever profile runs, so that is the key's value, not its first
   * word. Until the profile is known, and in a chat read back (kept is only that the local
   * model answered, not which), it is called LOCAL: no name rather than a wrong one. */
  var LOCAL = 'LOCAL', localKey = sw && Array.prototype.find.call(sw.querySelectorAll('.select-switch-option'), function (k) { return /^qwen\b/i.test(k.dataset.value || ''); });
  function nameLocal(name) { var l = localKey && localKey.querySelector('.label'); if (l) l.textContent = name; }
  async function readProfile() {
    if (!localKey) return;
    try {
      var r = await fetch(API_BASE + '/sr/llm/profiles'); if (!r.ok) throw new Error('HTTP ' + r.status);
      var d = await r.json(); nameLocal(d.current && d.current.label ? d.current.label.toUpperCase() : LOCAL);
    } catch (e) { nameLocal(LOCAL); console.warn('the profile of the local model could not be read', e); }
  }
  if (localKey) { localKey.dataset.value = 'qwen'; nameLocal(LOCAL); readProfile(); }
  // the profile is changed on the dashboard, perhaps in another tab
  document.addEventListener('visibilitychange', function () { if (!document.hidden) readProfile(); });

  var T = window.chatThread(thread, { scroller: content, tone: function (who) {
    var key = who === LOCAL ? localKey : sw && Array.prototype.find.call(sw.querySelectorAll('.select-switch-option'), function (k) {
      var l = k.querySelector('.label'); return l && l.textContent.trim() === who; });
    return key && (/(?:^|\s)tone-([a-z]+)/.exec(key.className) || [])[1];
  } });
  if (!T) return;

  var sid = null, streaming = false;
  // a session's cost: cents as usual, and a sum below one cent with the digits that show it
  // (one short answer from haiku is some 0.0005$ and stood there as 0.00$, user 2026-12-21)
  function money(v) { v = Number(v) || 0; return (v > 0 && v < 0.01 ? v.toFixed(4) : v.toFixed(2)) + '$'; }
  function modelLabel() { var lit = sw && sw.querySelector('.select-switch-option[aria-checked=true] .label'); return lit ? lit.textContent.trim() : 'Model'; }
  function modelKey(value) { return String(value || '').trim().toLowerCase().split(/\s+/)[0]; }
  var addUser = T.user, setAnswer = T.set, scrollDown = T.down;
  function addAnswer(label, ts) { return T.answer(label || modelLabel(), ts); }

  async function ensureSession() {
    if (sid) return sid;
    try { sid = sessionStorage.getItem('pilot_next_sid') || null; } catch (e) {}
    if (sid) return sid;
    var r = await fetch(API_BASE + '/session/create', { method: 'POST' });
    var d = await r.json(); sid = d.session_id;
    try { sessionStorage.setItem('pilot_next_sid', sid); } catch (e) {}
    if (d.model && sw && window.selectSwitchChoose) {   // the switch shows the session's model
      var key = Array.prototype.find.call(sw.querySelectorAll('.select-switch-option'), function (k) { return modelKey(k.dataset.value) === d.model; });
      if (key) window.selectSwitchChoose(key);
    }
    return sid;
  }
  /* A session that was held before is shown again: the page was left for another one and
   * come back to, or reloaded, or the session was picked from the list. The thread is what
   * the pilot kept (GET /session/{sid}/messages), message for message as it was said. */
  function keyOf(model) {   // the key of the switch that stands for a model, if it has one
    return sw && Array.prototype.find.call(sw.querySelectorAll('.select-switch-option'), function (k) { return modelKey(k.dataset.value) === model; });
  }
  function labelOf(model) {   // who answered: the model as the switch names it; what a command answered is the pilot's
    var key = keyOf(model), label = key && key.querySelector('.label');
    if (key && key === localKey) return LOCAL;
    return label ? label.textContent.trim() : 'Pilot';
  }
  function showThread(d) {
    T.clear();
    (d.messages || []).forEach(function (m) {
      if (m.kind === 'run') { restoreRun(m.data || {}, m.timestamp); return; }   // a command's run: its card again, where it stood
      if ((m.kind || 'text') !== 'text') return;
      if (m.role === 'user') addUser(m.content, m.timestamp);
      else if (m.data && m.data.agent) agentTalk.say(T, addAnswer(agentName(m.data.agent), m.timestamp), m);
      else setAnswer(addAnswer(labelOf(m.model), m.timestamp), m.content || '', true);
    });
    var key = keyOf(d.model);
    if (key && key.getAttribute('aria-checked') !== 'true' && window.selectSwitchChoose) window.selectSwitchChoose(key);
    if (costEl) costEl.textContent = money(d.cost_usd);
    scrollDown(true);
  }
  async function openSession(id) {   // true when the session is there and now shown
    if ((streaming && !agent) || !id) return false;   // an agent's turn goes on without this page; it can be left
    try {
      var r = await fetch(API_BASE + '/session/' + encodeURIComponent(id) + '/messages');
      if (!r.ok) return false;
      var d = await r.json();
      sid = id; streaming = false; try { sessionStorage.setItem('pilot_next_sid', sid); } catch (e) {}
      talkingTo(d.agent || '');
      showThread(d);
      if (d.busy) attend(sid, d.agent);   // the agent is still at it: the turn goes on without the page
      else if (d.agent && d.messages.length && d.messages[d.messages.length - 1].role === 'user') agentTalk.gone(T, addAnswer(agentName(d.agent)));
      window.pageFade(thread.closest('.content'));   // another chat in the same page
      return true;
    } catch (e) { return false; }
  }
  window.chatOpenSession = openSession;
  /* A new chat in place (the menu's "New Chat" on this screen): the thread is emptied and
   * the pilot hands out a new session. The one left is not lost - what was said in it is
   * kept and stands in the list of sessions; a chat nobody wrote in leaves no trace. */
  async function newChat() {   // true when the new chat stands
    if (streaming && !agent) return false;
    streaming = false; sid = null; try { sessionStorage.removeItem('pilot_next_sid'); } catch (e) {}
    talkingTo(''); T.clear();
    if (costEl) costEl.textContent = '0.00$';
    window.pageFade(thread.closest('.content'));
    try { await ensureSession(); } catch (e) { return false; }
    refreshCost();
    if (window.sidebarSessionsRefresh) window.sidebarSessionsRefresh();   // no session is the current one of the list now
    return true;
  }
  window.chatNew = newChat;

  /* ── talking to an agent ─────────────────────────────────────────────────
   * "/recherche <question>" starts a conversation with that agent: always a new one, a
   * session of its own (user 2026-12-23), and every further message goes there until "/end",
   * "New Chat" or another session. The agent's session is listed and opened like any other;
   * it also stands on the agent's own page (next/agents.html). */
  var agent = '', agents = [];
  var rosterLoaded = agentTalk.roster().then(function (list) { agents = list; }, function (err) { console.warn('the agents could not be read', err); });
  var field = q('.field textarea', composer), said = field && (field.getAttribute('placeholder') || '');
  function agentName(id) { var a = agents.filter(function (x) { return x.id === id; })[0]; return a ? a.label : id; }
  function talkingTo(id) {
    agent = id; if (sw) sw.classList.toggle('is-hidden', !!id);   // which model answers is the agent's own setting
    if (field) field.setAttribute('placeholder', id ? 'Message ' + agentName(id) + ' ... "/end" leaves' : said);
  }
  function agentCall(text) {   // {agent, text} when the line calls one
    var m = /^\/([a-z0-9][a-z0-9-]*)(?:\s+([\s\S]*))?$/i.exec(text.trim()); if (!m) return null;
    var a = agents.filter(function (x) { return x.id === m[1].toLowerCase(); })[0];
    return a ? { agent: a, text: (m[2] || '').trim() } : null;
  }
  function attend(id, who, el) {   // the answer that is on its way, in the thread
    streaming = true; el = el || addAnswer(agentName(who));
    agentTalk.follow(T, el, id, function () { return sid === id && document.contains(el); }).then(function (stood) {
      if (!stood) return;
      streaming = false; refreshCost(); if (window.sidebarSessionsRefresh) window.sidebarSessionsRefresh();
    });
  }
  async function tell(text) {   // one message to the agent this session is with
    if (streaming || !text.trim()) return;
    var id = await ensureSession(), who = agent; streaming = true;
    addUser(text); var el = addAnswer(agentName(who));
    try { await agentTalk.ask(id, who, text); } catch (err) { setAnswer(el, '**Error:** ' + err.message, true); streaming = false; return; }
    if (sid === id) attend(id, who, el);
  }
  async function call(hit) {
    if (streaming && !agent) return;
    if (thread.firstChild || agent) { if (!await newChat()) return; }
    talkingTo(hit.agent.id);
    var words = hit.text || hit.agent.opening;
    if (words) tell(words); else if (field) field.focus();   // nothing to ask yet: the next line is for the agent
  }

  async function refreshCost() {
    if (!sid || !costEl) return;
    try {
      var r = await fetch(API_BASE + '/session/' + sid + '/status'); if (!r.ok) return;
      var d = await r.json(); costEl.textContent = money(d.cost_usd);
    } catch (e) {}
  }

  async function send(text) {
    if (streaming || !text.trim()) return;
    streaming = true;
    addUser(text);
    var answer = addAnswer();
    try {
      await ensureSession();
      var resp = await fetch(API_BASE + '/chat/' + sid, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ message: text }) });
      var ct = resp.headers.get('content-type') || '';
      if (ct.indexOf('text/event-stream') >= 0) {
        var reader = resp.body.getReader(), dec = new TextDecoder(), buf = '', full = '';
        while (true) {
          var chunk = await reader.read(); if (chunk.done) break;
          buf += dec.decode(chunk.value, { stream: true });
          var lines = buf.split('\n'); buf = lines.pop();
          lines.forEach(function (line) {
            if (line.indexOf('data: ') !== 0) return;
            try {
              var data = JSON.parse(line.slice(6));
              if (data.content) { full += data.content; setAnswer(answer, full, false); }
              if (data.error) { full += '\n\n**Error:** ' + data.error; setAnswer(answer, full, false); }
            } catch (e) {}
          });
        }
        setAnswer(answer, full, true);
      } else {
        var d = await resp.json();
        var out = d.result || d.error || (d.type ? '`' + d.type + '`\n\n```json\n' + JSON.stringify(d, null, 2) + '\n```' : JSON.stringify(d));
        setAnswer(answer, String(out), true);
      }
    } catch (err) {
      setAnswer(answer, '**Error:** ' + err.message, true);
    }
    streaming = false;
    refreshCost();
    if (window.sidebarSessionsRefresh) window.sidebarSessionsRefresh();   // the session written to moves to the top of the list
  }

  /* ── commands: a run with faces ──────────────────────────────────────────
   * A slash command that has its faces drawn (Penpot: `command.<face>.large (<vocabulary>)`,
   * compiled into the gallery as `.vocab--command[data-command][data-face]`) opens in the
   * thread as a run - at once when a prompt came with it, else as its form: `default`
   * (not run yet, the result key of its switch is disabled),
   * `busy` (running, the stand-in where the result will show), `done` (the result) and
   * `edit` (its settings again, the trigger runs it anew). The switch in the row `faces`
   * goes between settings and result.
   * What a settings face holds is the vocabulary's (GET /sr/pipeline/ops), put into the
   * drawn rows by vocab-form.js as in the lab: choices, starts, ranges, and a row that does
   * not count for what is chosen is not there. What is set is the run's (data-values).
   * A run is a flow of one step (POST /pipeline/run at the pilot, the spec inline): it is
   * logged and stands in RUNS like any other. The pilot answers when the run has ended;
   * what it made is read from the run's log (GET /sr/pipeline/run/<id>) and shown in the
   * done face, Download saves it. Cancel takes the face back to its settings - the step
   * itself runs on, there is no way to stop one yet. A file dropped into a drop zone is
   * not a value of the run yet, and Bucket does nothing. */
  // prefix -> vocabulary, as scripts/penpot-command-build.py names them; one with its four faces drawn opens as a run
  var COMMANDS = { '/img': 'image.generate', '/vid': 'video.generate', '/clip': 'clip.generate', '/gif': 'gif.create',
                   '/expand': 'image.expand', '/upscale': 'image.upscale', '/sketch': 'image.render' };
  // prefix -> family (vocabulary: families): the command opens the family's faces on its
  // first op. A prefix of one of its ops (/upscale) opens the same faces with that op as
  // the mode (user 2026-12-22: the specific commands stay, a mode preselected).
  var FAMILY_COMMANDS = { '/edit-image': 'image.edit' };
  var FAMILIES = {};
  function commandOp(cmd) {
    var fam = FAMILIES[FAMILY_COMMANDS[cmd]];
    return COMMANDS[cmd] || (fam && fam.ops && fam.ops[0]) || '';
  }
  // Commands the pilot answers itself: no faces, the command goes out as a message, as typed.
  // They stand among the suggestions so nobody has to know them by heart (user 2026-12-16);
  // what the line under the chips says is written here, there is no vocabulary to ask.
  var PLAIN = { '/post': 'Draft a social media post from your text.',
                '/search': 'Search the web with the local search engine.',
                '/stock': 'Search stock photos.' };
  var SETTINGS = { default: true, edit: true };
  var faces = {}, runs = new WeakMap();           // vocabulary -> {face: element}; face element -> its run
  var errorSample = null;                         // the drawn error row (row-error), taken from the gallery
  var facesLoaded = fetch('gallery.html', { cache: 'no-store' }).then(function (r) { return r.text(); }).then(function (text) {
    var doc = new DOMParser().parseFromString(text, 'text/html');
    errorSample = doc.querySelector('.row-error');
    doc.querySelectorAll('.vocab--command[data-command][data-face]').forEach(function (el) {
      (faces[el.dataset.command] = faces[el.dataset.command] || {})[el.dataset.face] = el;
      // a face takes its width from what holds it; the gallery holds it at the width it is drawn in
      var drawn = /(\d+)px/.exec((el.parentNode && el.parentNode.getAttribute('style')) || '');
      if (drawn) el.dataset.drawnWidth = drawn[1];
    });
  }).catch(function (err) { console.warn('command faces not loaded', err); });
  var opsError = '';   // why the vocabulary did not come, said in the thread when a command opens without it
  var OPS = {};   // vocabulary name -> the vocabulary; empty when the pilot does not answer: the rows stay as drawn
  var opsLoaded = fetch(API_BASE + '/sr/pipeline/ops').then(function (r) { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); })
    .then(function (d) { FAMILIES = d.families || {}; (d.ops || []).forEach(function (op) { OPS[op.name] = op; }); })
    .catch(function (err) { opsError = err.message || String(err); console.warn('vocabulary not loaded, command forms stay as drawn', err); });
  var form = window.vocabForm && window.vocabForm.setup({
    step: '.chat-thread .vocab--command',
    // a face of a family stands for the op its mode chose (data-op); others for their command
    opOf: function (el) { return OPS[el.dataset.op || el.dataset.command]; },
    isForm: function (el) { return !!SETTINGS[el.dataset.face] && !!OPS[el.dataset.op || el.dataset.command]; },
    families: function () { return FAMILIES; },
    opNamed: function (name) { return OPS[name]; },
    // another mode: the run is that op now, on the same faces
    onMode: function (el, next) { var run = runs.get(el); if (run) run.op = next; el.dataset.op = next; form.fill(el); },
    forms: function () { return Array.prototype.slice.call(thread.querySelectorAll('.vocab--command')); },
    // the list of a run's files is the page's (fileList below), and so are its drop zones
    owns: function (el, part) { return !!listOf(el, part); },
    afterFill: function (el) { var run = runs.get(el); if (run) { dressZones(run); showFiles(run); settle(run); } }
  });
  /* The suggestions of the composer are the commands this page opens: the drawn chips are
   * samples (the first one is the pattern), one chip per command stands in their place, and
   * the line under them says what the vocabulary says about itself. */
  function fillSuggestions() {
    var box = q(':scope > .suggestions', composer), sample = box && q('.select-chip', box);
    if (!sample) return;
    Array.prototype.slice.call(box.querySelectorAll('.select-chip')).forEach(function (chip) { if (chip !== sample) chip.remove(); });
    var CALLS = {}; agents.forEach(function (a) { CALLS['/' + a.id] = a.label + ': ' + a.description; });
    Object.keys(FAMILY_COMMANDS).concat(Object.keys(COMMANDS), Object.keys(PLAIN), Object.keys(CALLS)).forEach(function (cmd, i) {
      var fam = FAMILIES[FAMILY_COMMANDS[cmd]];
      var chip = i ? sample.cloneNode(true) : sample, op = fam ? { plain: fam.label + ': ' + fam.ops.map(function (n) { return (OPS[n] || {}).label || n; }).join(', ') }
                                                           : OPS[COMMANDS[cmd]] || { plain: PLAIN[cmd] || CALLS[cmd] };
      var words = [].filter.call(chip.childNodes, function (n) { return n.nodeType === 3; })[0];
      if (words) words.nodeValue = cmd; else chip.insertBefore(document.createTextNode(cmd), chip.firstChild);
      chip.setAttribute('aria-pressed', 'false');
      if (op.plain || op.label) chip.dataset.hint = op.plain || op.label; else delete chip.dataset.hint;
      if (i) box.appendChild(chip);
    });
  }
  Promise.all([opsLoaded, rosterLoaded]).then(fillSuggestions);
  // Running and done look the same whatever the command: drawn once, under `all` (Penpot:
  // `command.busy.large (all)`). A face drawn for the one command comes first.
  function faceIn(f, face) { return (f && f[face]) || (!SETTINGS[face] && faces.all && faces.all[face]) || null; }
  function complete(f) { return !!f && ['default', 'edit', 'busy', 'done'].every(function (face) { return faceIn(f, face); }); }
  // the faces of an op: its family's where they are drawn (one form for all its modes), else its own
  function facesOf(op) { var fam = OPS[op] && OPS[op].family; return fam && FAMILIES[fam] && complete(faces[fam]) ? faces[fam] : faces[op]; }
  function hasFaces(op) { return complete(facesOf(op)); }
  /* what was set in the form stays the same nodes, whichever settings face shows them */
  function keepRows(run) {
    if (!run.el || !SETTINGS[run.el.dataset.face]) return;
    run.rows = ['cols', 'advanced'].map(function (name) { return q(':scope > .panel > .' + name, run.el); });
  }
  /* the title of a shared face is the one the command's own form is drawn with */
  function nameFace(el, form) {
    var from = q('.header .input-title .label', form), to = q('.header .input-title', el);
    if (!from || !to) return;
    q('.label', to).textContent = from.textContent;
    q('.input-title-field', to).placeholder = from.textContent;
  }
  function show(run, face) {
    keepRows(run);
    var own = facesOf(run.op), el = faceIn(own, face).cloneNode(true);
    el.dataset.op = run.op;
    if (el.dataset.command === 'all') nameFace(el, own.default);
    if (SETTINGS[face] && run.rows) {
      ['cols', 'advanced'].forEach(function (name, i) {
        var mine = q(':scope > .panel > .' + name, el);
        if (mine && run.rows[i]) mine.replaceWith(run.rows[i]);
      });
    }
    // what was set goes along to the face that shows now (the rows are the same nodes, the values are the face's)
    if (run.el && run.el.dataset.values) run.values = run.el.dataset.values;
    if (run.values) el.dataset.values = run.values;
    if (run.collapsed) el.classList.add('is-collapsed');   // folded stays folded, whichever face shows
    runs.set(el, run);
    if (!run.holder) {
      // Where a run stands in the thread is not drawn yet (no command sample in chat-thread):
      // until it is, a plain box holds it in the middle, over the composer (user 2026-12-14),
      // as wide as the face is drawn.
      run.holder = document.createElement('div');
      run.holder.style.cssText = 'align-self:center;width:min(100%,' + (el.dataset.drawnWidth || 500) + 'px)';
      thread.appendChild(run.holder);
    }
    delete el.dataset.drawnWidth;
    run.holder.replaceChildren(el);
    run.el = el;
    if (form && SETTINGS[face]) form.fill(el);
    if (face === 'done' && run.result) { putResult(el, run.result); markBucket(run); }
    return el;
  }
  function openCommand(op, text) {
    var run = { op: op, state: 'new', ran: false, el: null, holder: null, rows: null, values: '', turn: 0, result: null, files: {} };
    var el = show(run, 'default');
    var prompt = q('[data-param="prompt"] textarea', el);
    if (prompt) { prompt.value = text || ''; prompt.dispatchEvent(new Event('input', { bubbles: true })); }
    // "/img a red fox" + Enter is the whole order: it runs at once, on the vocabulary's
    // defaults, and its settings are a click on the switch away (user 2026-12-14). Without
    // a prompt there is nothing to run yet: the form opens and waits for one.
    // A vocabulary that must be handed something (the files of a clip, the image to upscale)
    // cannot run on words alone: its form opens and waits for them.
    var v = OPS[op], needs = v && (v.consumes === 'one' || v.consumes === 'many') && !v.consumes_optional;
    if (text && prompt && !needs) start(run); else if (prompt && !(window.phone && window.phone.on())) prompt.focus();   // on a phone the form is seen first, not the keyboard
    scrollDown(true);
    return run;
  }
  /* A run that has made something is kept with the chat (POST /session/{sid}/run): the
   * vocabulary, what was set, the run's id and what it made. A run goes from here straight
   * to the pipeline and never passes the chat, so without this the saved thread comes back
   * without its cards. One card is one entry: started again, it takes the place of the
   * one before, as on the page. A run that failed is kept with why. A card that never ran
   * and a run that was cancelled leave nothing. The files a run was handed are not kept. */
  function keepRun(run, error) {
    if (!error && (!run.result || !run.result.url)) return;
    if (!run.card) run.card = newRunId();
    var values = {}; try { values = JSON.parse(run.ranWith || run.values || '{}'); } catch (e) { values = {}; }
    // a run that failed is kept with why: it comes back as its settings and what went wrong.
    // One that failed after an earlier result keeps that result - the card still shows it.
    var kept = error && !run.ran ? { card: run.card, command: run.op, values: values, run_id: run.runId || '', error: String(error) }
      : { card: run.card, command: run.op, values: values, run_id: run.result.run_id || '',
          result: { url: run.result.url, type: run.result.type || '', ref: run.result.ref || '' } };
    ensureSession().then(function (id) {
      return fetch(API_BASE + '/session/' + encodeURIComponent(id) + '/run', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(kept) });
    }).then(function (r) {
      if (!r.ok) throw new Error('HTTP ' + r.status);
      if (window.sidebarSessionsRefresh) window.sidebarSessionsRefresh();   // a chat that only ran a command is in the list now
    }).catch(function (err) { console.warn('the run was not kept with the chat', err); });
  }
  /* A kept run stands in the thread again as it ended: the done face with what it made;
   * its settings are a click on the switch away and it can be started again. The faces
   * and the vocabulary come a moment after the thread, so its place is held until then. */
  function restoreRun(d, ts) {
    var holder = document.createElement('div');
    thread.appendChild(holder);
    if (d.error && !(d.result && d.result.url)) setAnswer(addAnswer('Pilot', ts), '**The run failed.** ' + d.error, true);   // said under the card, as when it happened
    Promise.all([facesLoaded, opsLoaded]).then(function () {
      if (!holder.isConnected) return;   // another thread is shown meanwhile
      var made = d.result && d.result.url;
      if (!d.command || !hasFaces(d.command) || !(made || d.error)) { holder.remove(); return; }
      holder.style.cssText = 'align-self:center;width:min(100%,' + (facesOf(d.command).done.dataset.drawnWidth || 500) + 'px)';
      var run = { op: d.command, state: made ? 'done' : 'new', ran: !!made, el: null, holder: holder, rows: null, values: JSON.stringify(d.values || {}), turn: 0,
                  result: made ? { url: sameOrigin(d.result.url), type: d.result.type || '', run_id: d.run_id || '', ref: d.result.ref || '' } : null,
                  files: {}, card: d.card || '' };
      show(run, made ? 'done' : 'default');   // a run that made nothing is its settings again, ready to be started
      scrollDown(true);
    });
  }
  /* The drop zones of a command take the files a run works on. A zone stands for a
   * parameter that takes an image (start_image) or for what the step is handed (`input`,
   * the vocabulary's stdin: one file, or as many as come where it consumes "many"). The
   * files stay the run's (run.files, {zone: [{file, name}]}); they go up to the pilot's
   * uploads store when the run starts, once each, and enter the flow as source.file steps
   * before the command's own. What a zone takes is what the vocabulary is typed for:
   * images, and where it reads anything (a clip) videos too; a parameter that takes
   * sound (a clip's soundtrack) takes a sound file. */
  var IMAGES = 'image/png,image/jpeg,image/webp,.png,.jpg,.jpeg,.webp', VIDEOS = 'video/mp4,video/quicktime,video/webm,.mp4,.mov,.webm',
      SOUNDS = 'audio/mpeg,audio/wav,audio/x-wav,audio/mp4,audio/x-m4a,audio/flac,audio/ogg,.mp3,.wav,.m4a,.flac,.ogg';
  function zoneOf(run, part) {
    var v = OPS[run.op]; if (!v) return null;
    var name = part.dataset.param;
    if (name === 'input') {
      return v.consumes === 'one' || v.consumes === 'many'
        ? { name: name, single: v.consumes === 'one', accept: v.input_type === 'any' ? IMAGES + ',' + VIDEOS : IMAGES,
            takes: v.input_type === 'any' ? 'images and videos' : 'images' } : null;
    }
    var p = (v.params || []).filter(function (x) { return x.name === name; })[0];
    return p && p.takes === 'image' ? { name: name, single: true, accept: IMAGES, takes: 'images' }
         : p && p.takes === 'audio' ? { name: name, single: true, accept: SOUNDS, takes: 'sound files' } : null;
  }
  /* What a zone holds is a file from the user's machine ({file}) or an entry carried out
   * of the bucket ({item}: a reference to a file the server has already). Both have a
   * name to show (label) and go into the flow as a source.file step. */
  function fromFile(file) { return { file: file, label: file.name, name: '' }; }
  function fromItem(item) { return { item: item, label: item.label || String(item.url || '').split('/').pop(), thumb: item.thumb || (item.type !== 'video' ? item.url : '') }; }
  function isVideo(entry) { return entry.item ? entry.item.type === 'video' : (/^video\//.test(entry.file.type) || /\.(mp4|mov|webm)$/i.test(entry.file.name)); }
  // a still of a video for its row: the first frame, drawn once
  function frameOf(file) {
    return new Promise(function (done) {
      var video = document.createElement('video'), url = URL.createObjectURL(file);
      var end = function (still) { URL.revokeObjectURL(url); done(still); };
      video.muted = true; video.preload = 'auto';
      video.addEventListener('loadeddata', function () {
        try {
          var c = document.createElement('canvas');
          c.width = video.videoWidth; c.height = video.videoHeight;
          c.getContext('2d').drawImage(video, 0, 0);
          end(c.toDataURL('image/jpeg', 0.7));
        } catch (e) { end(''); }
      });
      video.addEventListener('error', function () { end(''); });
      video.src = url;
    });
  }
  function dressZones(run) {
    Array.prototype.slice.call(run.el.querySelectorAll('[data-param] .input-drop')).forEach(function (drop) {
      var zone = zoneOf(run, drop.closest('[data-param]')); if (!zone) return;
      drop.dataset.accept = zone.accept;
      if (zone.single) drop.setAttribute('data-single', ''); else drop.removeAttribute('data-single');
    });
  }
  /* What is wrong with a field of a form stands in the form, as the drawn error row
   * (row-error) right behind the row it is about (user 2026-12-19), as in the lab - not
   * as a message below the command. One row per field: a new reason takes the place of
   * the one before, the cross puts it away, and it goes when the field is given what it
   * takes. Without the drawn row (the gallery did not load) the thread says it. */
  function sayAt(run, param, text) {
    var part = run.el && q('[data-param="' + param + '"]', run.el), at = part;
    // a parameter that shares a row (a cell): the reason goes behind the whole row
    while (at && !/(^|\s)row-/.test(at.className) && at.parentNode && at.parentNode !== run.el) at = at.parentNode;
    if (!errorSample || !at || !/(^|\s)row-/.test(at.className)) { setAnswer(addAnswer('Pilot'), text, true); scrollDown(); return; }
    unsay(run, param);
    var row = errorSample.cloneNode(true), label = q('.label', row);
    row.dataset.about = param; row._at = Date.now();
    if (label) label.textContent = text;
    at.parentNode.insertBefore(row, at.nextSibling);
  }
  // a reason about a field that is not there any more (another mode was chosen) has nothing to say
  function settle(run) {
    Array.prototype.slice.call(run.el.querySelectorAll('.row-error')).forEach(function (row) {
      var part = row.dataset.about && q('[data-param="' + row.dataset.about + '"]', run.el);
      if (part && (part.classList.contains('is-hidden') || part.dataset.out != null)) row.remove();
    });
  }
  function unsay(run, param, before) {
    if (!run.el) return;
    Array.prototype.slice.call(run.el.querySelectorAll('.row-error')).forEach(function (row) {
      if (row.dataset.about === param && (before == null || row._at < before)) row.remove();
    });
  }
  thread.addEventListener('click', function (e) {
    var cross = e.target.closest && e.target.closest('.vocab--command .row-error .trigger');
    if (cross) cross.closest('.row-error').remove();
  });
  // a file of a kind the zone does not take (base.js holds a drop to data-accept): said at
  // once, not by the step that chokes on it a minute later
  thread.addEventListener('drop-refused', function (e) {
    var run = runOf(e.target), part = e.target.closest('[data-param]'); if (!run || !part) return;
    var zone = zoneOf(run, part), names = ((e.detail && e.detail.files) || []).map(function (f) { return f.name; });
    if (!zone || !names.length) return;
    var label = q('.cell-label .label', part);
    sayAt(run, zone.name, names.join(', ') + ' not taken: ' + ((label && label.textContent.trim()) || 'this field') + ' takes ' + zone.takes + ' only.');
  });
  thread.addEventListener('drop-files', function (e) {
    var run = runOf(e.target), part = e.target.closest('[data-param]'); if (!run || !part) return;
    var zone = zoneOf(run, part); if (!zone) return;
    took(run, zone, e.target, ((e.detail && e.detail.files) || []).map(fromFile));
  });
  // an entry of the bucket carried onto a zone (base.js: drop-item)
  thread.addEventListener('drop-item', function (e) {
    var run = runOf(e.target), part = e.target.closest('[data-param]'); if (!run || !part || !e.detail || !e.detail.item) return;
    var zone = zoneOf(run, part); if (!zone) return;
    if (!/^asset:\/\/[^/]+\/.+/.test(e.detail.item.ref || '')) {
      // an entry from before the bucket kept references: only its address is known, not the file
      window.inputDropClear(e.target.closest('.input-drop'));
      sayAt(run, zone.name, fromItem(e.detail.item).label + ' cannot be used here: this bucket entry has no file reference.');
      return;
    }
    took(run, zone, e.target, [fromItem(e.detail.item)]);
  });
  function took(run, zone, target, came) {
    run.files[zone.name] = zone.single ? came.slice(0, 1) : (run.files[zone.name] || []).concat(came);
    // the field has what it takes: a reason said before this drop is settled (one said
    // with it - a file of the same drop that was refused - stays)
    unsay(run, zone.name, Date.now() - 50);
    if (zone.name === 'input' && fileList(run.el)) {
      // the list below shows them, in their order: the zone stays the place to drop more
      window.inputDropClear(target.closest('.input-drop'));
      showFiles(run);
      if (form) form.tidy(run.el);
    }
  }
  /* The files a command works on, one row each (the list drawn in the row of `durations`:
   * grip, thumb, name, seconds, copy, close). Where a vocabulary is handed several files
   * and counts seconds per file, that list IS the run's files: their order is the order
   * of the run, a row's number is that file's time, close takes a file out, copy puts it
   * in a second time. The drawn rows are samples - the first is the pattern. Without a
   * file there is nothing to list and the row is not there. */
  var LISTED = 'durations';
  function listOf(el, part) {
    var v = OPS[el.dataset.op || el.dataset.command];
    return v && v.consumes === 'many' && part.dataset.param === LISTED ? q('.list', part) : null;
  }
  function fileList(el) { var part = el && q('[data-param="' + LISTED + '"]', el); return part ? listOf(el, part) : null; }
  function showFiles(run) {
    var list = fileList(run.el); if (!list) return;
    if (!list._pattern) {
      var kids = Array.prototype.slice.call(list.children), isLine = function (k) { return k.classList.contains('static-divider'); };
      list._pattern = { row: kids.filter(function (k) { return !isLine(k); })[0], line: kids.filter(isLine)[0],
                        first: !!kids.length && isLine(kids[0]), last: kids.length > 1 && isLine(kids[kids.length - 1]) };
    }
    var p = list._pattern, entries = run.files.input || [], start = '1';
    if (form) { var d = form.startOf(run.el, form.paramOf(run.el, LISTED)); if (d != null && !isNaN(parseFloat(d))) start = String(parseFloat(d)); }
    list.textContent = '';
    if (!p.row) return;
    entries.forEach(function (entry, i) {
      if (p.line && (i || p.first)) list.appendChild(p.line.cloneNode(true));
      var row = p.row.cloneNode(true), thumb = q('.static-thumb', row), title = q('.title', row), number = q('.input-value', row);
      row._entry = entry;
      row.classList.remove('is-dragging');
      if (entry.seconds == null) entry.seconds = start;
      if (isVideo(entry)) {
        // a video runs as long as it is: no time to set (the seconds count per image)
        if (number) number.style.visibility = 'hidden';
        if (entry.thumb == null) {
          entry.thumb = '';
          frameOf(entry.file).then(function (still) {
            entry.thumb = still;
            Array.prototype.forEach.call(list.children, function (k) { var t = k._entry === entry && q('.static-thumb', k); if (t && still) t.style.backgroundImage = 'url(' + still + ')'; });
          });
        }
      } else if (!entry.thumb && entry.file) entry.thumb = URL.createObjectURL(entry.file);
      if (thumb) thumb.style.backgroundImage = entry.thumb ? 'url(' + entry.thumb + ')' : 'none';
      if (title) { title.textContent = entry.label; title.title = entry.label; }
      list.appendChild(row);
      if (number) window.inputValueSet(number, entry.seconds);
    });
    if (p.line && p.last && entries.length) list.appendChild(p.line.cloneNode(true));
    list.closest('[data-param]').classList.toggle('is-hidden', !entries.length);
  }
  function entryOf(node) { var row = node.closest && node.closest('.list > *'); return row && row._entry ? row : null; }
  // the number of a row is that file's time
  thread.addEventListener('value-change', function (e) {
    var row = entryOf(e.target); if (row && e.detail) row._entry.seconds = String(e.detail.value);
  });
  // a row carried to another place (base.js moves it): the order of the rows is the order of the files
  thread.addEventListener('pointerup', function (e) {
    var row = entryOf(e.target), run = row && runOf(row); if (!run) return;
    run.files.input = Array.prototype.filter.call(row.parentNode.children, function (k) { return k._entry; }).map(function (k) { return k._entry; });
  });
  thread.addEventListener('click', function (e) {
    var t = e.target.closest && e.target.closest('.list .trigger'), row = t && entryOf(t), run = row && runOf(row); if (!run) return;
    var what = t.getAttribute('aria-label'), at = run.files.input.indexOf(row._entry); if (at < 0) return;
    if (what === 'close') run.files.input.splice(at, 1);
    else if (what === 'copy') run.files.input.splice(at + 1, 0, Object.assign({}, row._entry));
    else return;
    showFiles(run);
    if (form) form.tidy(run.el);
  });
  /* where the file of an entry stands, as source.file names it: {store, name}. A file of
   * the user's goes up to the uploads store first; an entry of the bucket is there already
   * (asset://<store>/<name>, the name with its folders). */
  async function sourceOf(entry) {
    if (entry.item) {
      var at = /^asset:\/\/([^/]+)\/(.+)$/.exec(entry.item.ref);
      return { store: at[1], name: at[2] };
    }
    return { store: 'uploads', name: await upload(entry) };
  }
  async function upload(entry) {
    if (entry.name) return entry.name;   // went up with an earlier start of this run
    var body = new FormData();
    body.append('file', entry.file, entry.file.name);
    var r = await fetch(API_BASE + '/upload/source', { method: 'POST', body: body });
    var d = await r.json().catch(function () { return {}; });
    if (!r.ok || !d.success || !d.filename) throw new Error(entry.file.name + ': ' + (d.error || d.detail || ('upload failed, HTTP ' + r.status)));
    return (entry.name = d.filename);
  }
  /* The zones that count now, with their files: a zone of a row that is not there for
   * what is chosen (a start image while the mode is text-to-video) says nothing. */
  function filesOf(run) {
    var v = OPS[run.op] || {}, values = {}, out = {};
    try { values = JSON.parse((run.el && run.el.dataset.values) || run.values || '{}'); } catch (e) { values = {}; }
    Object.keys(run.files).forEach(function (name) {
      var p = (v.params || []).filter(function (x) { return x.name === name; })[0];
      if (!run.files[name].length || (p && form && !form.counts(run.el, p, values))) return;
      out[name] = run.files[name];
    });
    return out;
  }
  /* The flow of a run: one source.file step per file, then the command's step, which
   * reads the files of its input zone (`in`) and takes the others where their parameter
   * stands ({"from": id}). */
  async function flowOf(run, spec, files, listed) {
    var step = spec.steps[0][run.op], before = [], n = 0;
    var names = Object.keys(files);
    for (var i = 0; i < names.length; i++) {
      var ids = [];
      for (var j = 0; j < files[names[i]].length; j++) {
        var id = 'file' + (++n), source = {};
        // in: none - a file is fetched, not handed on from the file before it
        var from = await sourceOf(files[names[i]][j]);
        source['source.file'] = { id: id, in: 'none', store: from.store, name: from.name };
        before.push(source); ids.push(id);
      }
      if (names[i] === 'input') step.in = ids.length === 1 ? ids[0] : ids;
      else step[names[i]] = { from: ids[0] };
    }
    // one time per listed image, in the files' order (a video runs as long as it is)
    var timed = files.input && listed ? files.input.filter(function (entry) { return !isVideo(entry); }) : [];
    if (timed.length) step[LISTED] = timed.map(function (entry) { return entry.seconds; }).join(',');
    // files that stand for parameters only: the step is handed nothing (it would read the last file otherwise)
    if (before.length && step.in == null) step.in = 'none';
    spec.steps = before.concat(spec.steps);
    return spec;
  }
  /* What a run is asked to do: the vocabulary's step with what was set in the form. A value
   * of a row that does not count for what is chosen is not sent, and what nobody set is
   * not in there - the script-runner fills it from the vocabulary's defaults. */
  function specOf(run) {
    var v = OPS[run.op] || {}, el = run.el, values = {}, step = {}, params = { id: v.default_id || run.op.split('.')[0] };
    try { values = JSON.parse((el && el.dataset.values) || run.values || '{}'); } catch (e) { values = {}; }
    (v.params || []).forEach(function (p) {
      var value = values[p.name];
      if (value == null || value === '' || !form || !form.counts(el, p, values)) return;
      params[p.name] = value;
    });
    step[run.op] = params;
    var cmd = Object.keys(COMMANDS).filter(function (c) { return COMMANDS[c] === run.op; })[0] || '';
    return { name: 'chat-' + (cmd.replace(/[^a-z0-9]/g, '') || 'run'), steps: [step] };
  }
  /* nginx names what it serves by the machine's name; a page that came from the same server
   * under another name (localhost, the VPN address) asks under its own, so that the file
   * is of its origin and Download saves it instead of opening it */
  function sameOrigin(url) {
    try { var u = new URL(url); return u.port === location.port && location.port ? location.origin + u.pathname + u.search : url; }
    catch (e) { return url; }
  }
  /* A run's id, made here and sent along (YYYYMMDD_HHMMSS_<8 hex>, as the runner makes
   * them): the call that starts a run only answers when it is over, and Cancel has to
   * name the run before that. */
  function newRunId() {
    var d = new Date(), two = function (n) { return (n < 10 ? '0' : '') + n; }, hex = '';
    var bytes = new Uint8Array(4); (window.crypto || window.msCrypto).getRandomValues(bytes);
    for (var i = 0; i < bytes.length; i++) hex += (bytes[i] < 16 ? '0' : '') + bytes[i].toString(16);
    return '' + d.getFullYear() + two(d.getMonth() + 1) + two(d.getDate()) + '_' + two(d.getHours()) + two(d.getMinutes()) + two(d.getSeconds()) + '_' + hex;
  }
  async function runFlow(spec, runId) {
    try { await ensureSession(); } catch (e) {}   // what it costs is booked on this chat; without one it runs all the same
    var r = await fetch(API_BASE + '/pipeline/run', { method: 'POST', headers: { 'Content-Type': 'application/json' },
                                                     body: JSON.stringify({ spec: spec, title: spec.name, run_id: runId, session_id: sid }) });
    var d = await r.json().catch(function () { return {}; });
    if (!r.ok) throw new Error(d.error || d.detail || ('HTTP ' + r.status));
    var res = d.result || {};
    if (res.ok === false || res.status === 'error') {
      // what the step itself said stands in the run's log; the runner only knows that a call failed
      var said = '';
      if (res.run_id) {
        try {
          var failedLog = await fetch(API_BASE + '/sr/pipeline/run/' + encodeURIComponent(res.run_id));
          var bad = failedLog.ok ? ((await failedLog.json()).steps || []).filter(function (s) { return s.status === 'failed'; })[0] : null;
          if (bad && bad.error) said = (bad.step_id || bad.op || 'step') + ': ' + String(bad.error).split('\n')[0];
        } catch (e) { said = ''; }
      }
      throw new Error(said || (res.error && (res.error.message || JSON.stringify(res.error))) || res.status || 'the run failed');
    }
    if (!res.run_id) throw new Error('the run has no id, its result cannot be read');
    var log = await fetch(API_BASE + '/sr/pipeline/run/' + encodeURIComponent(res.run_id));
    if (!log.ok) throw new Error('run log: HTTP ' + log.status);
    var steps = (await log.json()).steps || [], failed = steps.filter(function (s) { return s.status === 'failed'; })[0];
    if (failed) throw new Error(failed.error || 'the step failed');
    var made = steps.filter(function (s) { return s.status === 'ok' && s.url; }).pop();
    if (!made) throw new Error('the run ended without a file');
    return { url: sameOrigin(made.url), type: made.out_type || '', run_id: res.run_id, ref: made.out || '' };
  }
  /* the done face shows what the run made, in the place of the drawn sample */
  function putResult(el, result) {
    var media = q('.stage .media', el); if (!media) return;
    // a GIF is a picture that moves: the vocabulary types it as video (the closest wire
    // type), a <video> shows nothing of it
    if (result.type === 'video' && !/\.gif(\?|$)/i.test(result.url)) {
      media.style.backgroundImage = 'none';
      var video = document.createElement('video');
      video.src = result.url; video.controls = true; video.loop = true; video.playsInline = true;
      video.style.cssText = 'display:block;width:100%;height:100%;object-fit:contain';
      video.addEventListener('loadedmetadata', function () {
        if (video.videoWidth) media.style.setProperty('--media-ratio', video.videoWidth + ' / ' + video.videoHeight);
      });
      media.replaceChildren(video);
    } else {
      media.style.backgroundImage = 'url("' + result.url.replace(/"/g, '%22') + '")';
      var probe = new Image();
      probe.onload = function () { if (probe.naturalWidth) media.style.setProperty('--media-ratio', probe.naturalWidth + ' / ' + probe.naturalHeight); };
      probe.src = result.url;
    }
  }
  function start(run) {
    // what was said about the fields is asked anew with this start: what still holds is said again
    Array.prototype.slice.call(run.el.querySelectorAll('.row-error')).forEach(function (row) { row.remove(); });
    // a vocabulary that must be handed something cannot start without it: said here, in
    // the thread, and not by the step after a minute in the queue
    var v = OPS[run.op], needs = v && (v.consumes === 'one' || v.consumes === 'many') && !v.consumes_optional;
    if (needs && !(filesOf(run).input || []).length) {
      sayAt(run, 'input', 'Nothing to work on yet: drop ' + (v.consumes === 'many' ? 'one or more files' : 'an image') + ' here first.');
      return;
    }
    // a field the chosen settings need (vocabulary: required_when - a start image for
    // image-to-video) and that holds nothing: said at the field, and nothing is started
    var held = filesOf(run), missing = (v ? v.params || [] : []).filter(function (p) {
      var when = p.required_when;
      return when && form && !(held[p.name] || []).length && Object.keys(when).every(function (name) {
        return when[name].indexOf(String(form.held(run.el, name))) >= 0;
      });
    });
    if (missing.length) {
      missing.forEach(function (p) {
        var why = Object.keys(p.required_when).map(function (name) { return form.word(String(form.held(run.el, name))); }).join(', ');
        sayAt(run, p.name, (p.label || p.name) + ' is needed for ' + why + ': drop ' + (p.takes === 'audio' ? 'a sound file' : 'an image') + ' here first.');
      });
      return;
    }
    // read off the settings face, before the busy one takes its place
    var spec = specOf(run), files = filesOf(run), listed = !!fileList(run.el), turn = ++run.turn;
    run.ranWith = (run.el && run.el.dataset.values) || run.values || '{}';   // what this run is started with: the settings may be changed while it runs
    run.state = 'busy';
    show(run, 'busy'); scrollDown();
    run.runId = newRunId();
    var runId = run.runId;
    flowOf(run, spec, files, listed).then(function (flow) {
      if (turn !== run.turn) throw new Error('cancelled');   // cancelled while the files went up: nothing is started
      return runFlow(flow, runId);
    }).then(function (result) {
      if (turn !== run.turn) return;   // cancelled or started anew meanwhile
      run.result = result; run.state = 'done'; run.ran = true;
      keepRun(run);
      if (run.el.dataset.face === 'busy') { show(run, 'done'); scrollDown(); }   // on its settings meanwhile: the result key leads to it
    }, function (err) {
      if (turn !== run.turn) return;
      run.state = run.ran ? 'done' : 'new';
      if (run.el.dataset.face === 'busy') show(run, run.ran ? 'edit' : 'default');
      setAnswer(addAnswer('Pilot'), '**The run failed.** ' + (err.message || String(err)), true);
      keepRun(run, err.message || String(err));
      scrollDown();
    });
  }
  /* Cancel stops the run itself (the script-runner ends the step that runs and lets no
   * further one in; a job on the GPU is interrupted) and puts the settings back. Where
   * the run cannot be reached the thread says so: it may still be working. */
  function cancel(run) {
    var was = run.state === 'busy' ? run.runId : null;
    run.turn++;   // the answer of the run that is out is not waited for any more
    run.state = run.ran ? 'done' : 'new';
    show(run, run.ran ? 'edit' : 'default');
    if (!was) return;
    var stop = function () { return fetch(API_BASE + '/sr/pipeline/run/' + encodeURIComponent(was) + '/cancel', { method: 'POST' }); };
    stop().then(function (r) {
      // 404: the run is not logged (yet). Either it never starts (its files were still
      // going up) or its start is a moment away: asked once more, then left.
      if (r.status === 404) return new Promise(function (go) { setTimeout(go, 1500); }).then(stop).then(function (again) { if (!again.ok && again.status !== 404) throw new Error('HTTP ' + again.status); });
      if (!r.ok) throw new Error('HTTP ' + r.status);
    }).catch(function (err) {
        setAnswer(addAnswer('Pilot'), '**The run could not be stopped** (' + (err.message || String(err)) + '). It may still be working; RUNS shows it.', true);
        scrollDown();
      });
  }
  function download(run) {
    if (!run.result) return;
    var a = document.createElement('a');
    a.href = run.result.url; a.download = run.result.url.split('/').pop().split('?')[0];
    document.body.appendChild(a); a.click(); a.remove();
  }
  function runOf(node) { var el = node.closest('.vocab--command'); return el ? runs.get(el) : null; }
  /* the switch: base.js lights the key and says which; a disabled key says nothing */
  thread.addEventListener('switch-change', function (e) {
    var run = runOf(e.target); if (!run || !e.target.closest('.faces')) return;
    var to = String((e.detail && e.detail.value) || '').trim().toLowerCase();
    if (to === 'result') show(run, run.state === 'busy' ? 'busy' : 'done');
    else if (to === 'settings') show(run, 'edit');
  });
  /* A command folds to its header on a click on it and opens again (the compiled rule
   * for `.is-collapsed`, from the pattern vocab.collapsed.command). Only commands fold.
   * What the header holds to be used - its title field, a key - keeps its own click. */
  thread.addEventListener('click', function (e) {
    var head = e.target.closest('.vocab--command > .panel > .header'); if (!head) return;
    if (e.target.closest('input, textarea, button, a, .trigger')) return;
    var run = runOf(head); if (!run) return;
    fold(run, !run.collapsed);
  });
  /* The fold is a move, not a cut: the panel glides between its two heights and holds all
   * its parts while it does - a card that folds takes them along instead of dropping them
   * at the start. How long is the library's (motion.vocab.collapse; as long as an expander
   * takes until that token is set). Who asked for less motion gets the cut. */
  function fold(run, to) {
    var el = run.el, panel = q(':scope > .panel', el);
    if (run.foldEnd) run.foldEnd();   // a fold still on its way ends where it was going
    run.collapsed = to;
    if (!panel || (window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches)) {
      el.classList.toggle('is-collapsed', to); return;
    }
    var from = panel.getBoundingClientRect().height;
    el.classList.toggle('is-collapsed', to);
    var target = panel.getBoundingClientRect().height;
    if (Math.abs(from - target) < 1) return;
    el.classList.remove('is-collapsed');
    panel.style.height = from + 'px'; panel.style.overflow = 'hidden';
    panel.getBoundingClientRect();   // the start height is taken before the way to the other begins
    var way = 'chat-command-' + (to ? 'closed' : 'open');   // the motion studio's own setting, else as an expander
    panel.style.transition = 'height var(--motion-' + way + ', var(--motion-vocab-collapse, var(--motion-view-expander-content, 300ms))) var(--curve-' + way + ', var(--curve-standard, ease))';
    panel.style.height = target + 'px';
    var timer = null;
    function arrived(e) { if (e.target === panel && e.propertyName === 'height') run.foldEnd(); }
    run.foldEnd = function () {
      clearTimeout(timer); panel.removeEventListener('transitionend', arrived); run.foldEnd = null;
      panel.style.height = ''; panel.style.overflow = ''; panel.style.transition = '';
      if (run.el === el) el.classList.toggle('is-collapsed', run.collapsed);
    };
    panel.addEventListener('transitionend', arrived);
    timer = setTimeout(run.foldEnd, 2000);   // a transition that never reports (the tab went to the back) must not leave the panel fixed
  }
  /* the triggers, by the words the designer wrote on them */
  thread.addEventListener('click', function (e) {
    var t = e.target.closest('.vocab--command .trigger'); if (!t || t.disabled) return;
    var run = runOf(t); if (!run) return;
    var word = t.textContent.trim().toLowerCase();
    // the trigger in the footer of the settings starts the run, whatever word the command has for it
    // (Generate, Assemble, Upscale again); a trigger inside a row is the row's own
    if (SETTINGS[run.el.dataset.face] && t.closest('.panel > .footer')) start(run);
    else if (word === 'cancel') cancel(run);
    else if (word === 'create new') openCommand(run.op, '');
    else if (word === 'download') download(run);
    else if (word === 'bucket') toBucket(run);
  });
  /* Bucket puts the result aside (base.js: window.bucket), as a reference to the file with
   * a small picture of it; the trigger is off while this result is in there, and on again
   * when it was taken out. */
  function bucketTrigger(run) {
    return Array.prototype.filter.call(run.el ? run.el.querySelectorAll('.panel > .footer .trigger') : [], function (t) { return t.textContent.trim().toLowerCase() === 'bucket'; })[0];
  }
  function markBucket(run) {
    var t = run.el && run.el.dataset.face === 'done' ? bucketTrigger(run) : null;
    if (t) t.disabled = !run.result || !window.bucket || window.bucket.has(run.result.url);
  }
  function toBucket(run) {
    if (!run.result || !window.bucket || window.bucket.has(run.result.url)) return;
    var video = q('.stage .media video', run.el), thumb = '', moving = !!video;
    if (video && video.videoWidth) {
      // a still of the video for its row; a file of another origin cannot be read off a canvas, then there is none
      try {
        var c = document.createElement('canvas'), k = 120 / video.videoWidth;
        c.width = 120; c.height = Math.round(video.videoHeight * k);
        c.getContext('2d').drawImage(video, 0, 0, c.width, c.height);
        thumb = c.toDataURL('image/jpeg', 0.7);
      } catch (e) { thumb = ''; }
    }
    window.bucket.add({ type: moving ? 'video' : 'image', url: run.result.url, thumb: thumb, source: run.op, ref: run.result.ref,
                        label: run.result.url.split('/').pop().split('?')[0] });
  }
  document.addEventListener('bucket-change', function () {
    Array.prototype.forEach.call(thread.querySelectorAll('.vocab--command'), function (el) { var run = runs.get(el); if (run) markBucket(run); });
  });

  /* the composer: base.js fires composer-submit; the page sends and clears the field */
  composer.addEventListener('composer-submit', function (e) {
    var text = (e.detail && e.detail.text) || '', cmd = e.detail && e.detail.command;
    var clear = function () { var ta = q('.field textarea', composer); if (ta) { ta.value = ''; ta.dispatchEvent(new Event('input', { bubbles: true })); } };
    var op = cmd && commandOp(cmd.trim());
    var line = (cmd ? cmd + ' ' : '') + text, disarm = function () { var armed = q(':scope > .field > .select-chip', composer); if (armed) armed.click(); };
    if (!op && /^\/(end|ende|exit)\s*$/i.test(line)) { clear(); disarm(); if (agent) newChat(); return; }
    var hit = !op && agentCall(line);
    if (hit) { clear(); disarm(); call(hit); return; }
    if (!op && agent) { if (streaming) return; clear(); disarm(); tell(line); return; }   // what was typed stays while the agent is at it
    if (op) {   // a command with drawn faces opens as a run, with or without text
      Promise.all([facesLoaded, opsLoaded]).then(function () {
        if (hasFaces(op)) {
          clear();
          var armed = q(':scope > .field > .select-chip', composer); if (armed) armed.click();   // base.js disarms on a click on the chip
          // Without the vocabulary a form is only the drawing - every row, the sample's
          // values - and looks like a form that works. The thread says so, once per command.
          if (!OPS[op]) {
            setAnswer(addAnswer('Pilot'), '**The vocabulary could not be loaded** (' + (opsError || 'no answer') + '). The form below is the drawn sample: '
              + 'its rows and choices are not the command\'s.' + (/401/.test(opsError) ? ' The pilot did not take the token - reload the page and enter it when asked.' : ''), true);
          }
          openCommand(op, text.trim());
        }
        else if (text.trim()) { clear(); send(cmd + ' ' + text); }
      });
      return;
    }
    if (cmd) text = cmd + ' ' + text;
    if (!text.trim()) return;
    clear();
    send(text);
  });

  /* the model switch: a click sets the session's model; base.js has already lit the key */
  if (sw) sw.addEventListener('switch-change', async function (e) {
    var key = modelKey(e.detail && e.detail.value);
    try {
      await ensureSession();
      await fetch(API_BASE + '/session/' + sid + '/model', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ model: key }) });
    } catch (err) { console.warn('model switch failed', err); }
  });

  if (typeof marked !== 'undefined' && marked.setOptions) marked.setOptions({ breaks: true, gfm: true });
  /* at start: the chat this tab was in comes back; one the pilot no longer knows (nothing
   * was ever said in it and the pilot was restarted) gives way to a new one */
  (async function () {
    // a conversation with an agent is written with its name; a roster that is slow to come does not hold the chat up
    await Promise.race([rosterLoaded, new Promise(function (go) { setTimeout(go, 1500); })]);
    var held = null; try { held = sessionStorage.getItem('pilot_next_sid') || null; } catch (e) {}
    if (held && await openSession(held)) return;
    if (held) { try { sessionStorage.removeItem('pilot_next_sid'); } catch (e) {} }
    ensureSession().then(refreshCost);
  })();
})();
