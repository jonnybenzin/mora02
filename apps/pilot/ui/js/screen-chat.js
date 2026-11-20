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

  /* the drawn samples are the templates */
  var tplUser = q('.chat-user', thread), tplAnswer = q('.chat-answer', thread);
  if (!tplUser || !tplAnswer) return;
  tplUser = tplUser.cloneNode(true); tplAnswer = tplAnswer.cloneNode(true);
  var textNode = q(':scope > .body > .text', tplAnswer);
  if (textNode && textNode.tagName !== 'DIV') {   // a plain sample: give it the prose box the Markdown blocks go into
    var box = document.createElement('div'); box.className = 'text'; textNode.replaceWith(box);
  } else if (textNode) { textNode.innerHTML = ''; }
  while (thread.firstChild) thread.removeChild(thread.firstChild);

  var sid = null, streaming = false;
  function now() { var d = new Date(); return String(d.getHours()).padStart(2, '0') + ':' + String(d.getMinutes()).padStart(2, '0'); }
  function modelLabel() { var lit = sw && sw.querySelector('.select-switch-option[aria-checked=true] .label'); return lit ? lit.textContent.trim() : 'Model'; }
  function modelKey(value) { return String(value || '').trim().toLowerCase().split(/\s+/)[0]; }
  function nearBottom() { return content.scrollHeight - content.scrollTop - content.clientHeight < 120; }
  function scrollDown(force) { if (force || nearBottom()) content.scrollTop = content.scrollHeight; }
  function md(text) {
    if (typeof marked === 'undefined') { var p = document.createElement('p'); p.textContent = text; return p.outerHTML; }
    return marked.parse(text);
  }
  /* the drawn prose blocks carry typo classes (span.body.typo-prose-body); rendered
   * Markdown tags get the same ones, so both read alike (the role map of the compiler) */
  var DRESS = {'typo-prose-body': 'p, ul, ol, blockquote', 'typo-prose-h': 'h1, h2, h3, h4, h5, h6', 'typo-prose-code': 'pre', 'typo-prose-table': 'table'};
  function dress(box) {
    Object.keys(DRESS).forEach(function (cls) { box.querySelectorAll(':scope > ' + DRESS[cls].split(', ').join(', :scope > ')).forEach(function (n) { n.classList.add(cls); }); });
  }
  function highlight(el) {
    if (typeof hljs === 'undefined') return;
    el.querySelectorAll('pre code').forEach(function (c) { if (!c.dataset.highlighted) { try { hljs.highlightElement(c); } catch (e) {} } });
  }

  function addUser(text) {
    var el = tplUser.cloneNode(true);
    q('.author', el).textContent = 'User'; q('.time', el).textContent = now();
    q('.content > .text', el).textContent = text; el.dataset.raw = text;
    thread.appendChild(el); scrollDown(true); return el;
  }
  function addAnswer(label) {
    var el = tplAnswer.cloneNode(true);
    el.setAttribute('aria-busy', 'true');
    q('.author', el).textContent = label || modelLabel(); q('.time', el).textContent = now();
    thread.appendChild(el); scrollDown(true); return el;
  }
  function setAnswer(el, text, done) {
    var box = q(':scope > .body > .text', el); if (!box) return;
    box.innerHTML = md(text); dress(box); el.dataset.raw = text;
    if (done) { el.removeAttribute('aria-busy'); highlight(box); }
    scrollDown(false);
  }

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
  async function refreshCost() {
    if (!sid || !costEl) return;
    try {
      var r = await fetch(API_BASE + '/session/' + sid + '/status'); if (!r.ok) return;
      var d = await r.json(); costEl.textContent = (Number(d.cost_usd) || 0).toFixed(2) + '$';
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
  }

  /* the composer: base.js fires composer-submit; the page sends and clears the field */
  composer.addEventListener('composer-submit', function (e) {
    var text = (e.detail && e.detail.text) || '', cmd = e.detail && e.detail.command;
    if (cmd) text = cmd + ' ' + text;
    if (!text.trim()) return;
    var ta = q('.field textarea', composer); if (ta) { ta.value = ''; ta.dispatchEvent(new Event('input', { bubbles: true })); }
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

  /* copy: the action of a message copies its raw text */
  thread.addEventListener('click', function (e) {
    var t = e.target.closest('.actions .trigger[aria-label=copy]'); if (!t) return;
    var msg = t.closest('.chat-user, .chat-answer'); if (!msg || !navigator.clipboard) return;
    navigator.clipboard.writeText(msg.dataset.raw || msg.textContent.trim());
  });

  if (typeof marked !== 'undefined' && marked.setOptions) marked.setOptions({ breaks: true, gfm: true });
  ensureSession().then(refreshCost);
})();
