/* A conversation on a page, and the turns of an agent in it. Used by the chat
 * (screen-chat.js) and by the page of the agents (screen-agents.js).
 *
 * window.chatThread(el, {scroller, tone}) takes the drawn thread (.chat-thread) as its pattern: the first
 * message of the user and the first answer are read once and cloned, then the thread is
 * emptied. Nothing here draws. `tone(label)` may name the tone an answer's author is
 * written in. It returns user(), answer(), set(), clear(), down().
 *
 * window.agentTalk knows the agents and holds one turn: the pilot keeps the question,
 * answers at once and lets the turn run; follow() asks for its state until it is done.
 * So a turn outlives the page that started it. */
(function () {
  var q = function (s, el) { return (el || document).querySelector(s); };
  var MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  /* When a message was said: the time, and the day before it when that is not today (a
   * chat taken up again after a week reads "12 Dec 10:46", one from another year names it). */
  function now(ts) {
    var d = ts ? new Date(ts * 1000) : new Date(), today = new Date();
    var time = String(d.getHours()).padStart(2, '0') + ':' + String(d.getMinutes()).padStart(2, '0');
    if (d.toDateString() === today.toDateString()) return time;
    return d.getDate() + ' ' + MONTHS[d.getMonth()] + (d.getFullYear() !== today.getFullYear() ? ' ' + d.getFullYear() : '') + ' ' + time;
  }
  function md(text) {
    if (typeof marked === 'undefined') { var p = document.createElement('p'); p.textContent = text; return p.outerHTML; }
    return marked.parse(text);
  }
  /* the drawn prose blocks carry typo classes (span.body.typo-prose-body); rendered
   * Markdown tags get the same ones, so both read alike (the role map of the compiler) */
  var DRESS = {'typo-prose-body': 'p, ul, ol, blockquote', 'typo-prose-h': 'h1, h2, h3, h4, h5, h6', 'typo-prose-code': 'pre', 'typo-prose-table': 'table'};
  function dress(box) {
    Object.keys(DRESS).forEach(function (cls) { box.querySelectorAll(':scope > ' + DRESS[cls].split(', ').join(', :scope > ')).forEach(function (n) { n.classList.add(cls); }); });
    if (window.dressLinks) window.dressLinks(box);
  }
  function highlight(el) {
    if (typeof hljs === 'undefined') return;
    el.querySelectorAll('pre code').forEach(function (c) { if (!c.dataset.highlighted) { try { hljs.highlightElement(c); } catch (e) {} } });
  }

  window.chatThread = function (thread, o) {
    o = o || {};
    var tplUser = q('.chat-user', thread), tplAnswer = q('.chat-answer', thread), scroller = o.scroller;
    if (!tplUser || !tplAnswer) return null;
    tplUser = tplUser.cloneNode(true); tplAnswer = tplAnswer.cloneNode(true);
    var textNode = q(':scope > .body > .text', tplAnswer);
    if (textNode && textNode.tagName !== 'DIV') {   // a plain sample: give it the prose box the Markdown blocks go into
      var box = document.createElement('div'); box.className = 'text'; textNode.replaceWith(box);
    } else if (textNode) { textNode.innerHTML = ''; }
    function clear() { while (thread.firstChild) thread.removeChild(thread.firstChild); }
    clear();
    function nearBottom() { return scroller.scrollHeight - scroller.scrollTop - scroller.clientHeight < 120; }
    function down(force) { if (scroller && (force || nearBottom())) scroller.scrollTop = scroller.scrollHeight; }
    function user(text, ts) {
      var el = tplUser.cloneNode(true);
      q('.author', el).textContent = 'User'; q('.time', el).textContent = now(ts);
      q('.content > .text', el).textContent = text; el.dataset.raw = text;
      thread.appendChild(el); down(true); return el;
    }
    function answer(who, ts) {
      var el = tplAnswer.cloneNode(true), author = q('.author', el), tone = o.tone && o.tone(who);
      el.setAttribute('aria-busy', 'true');
      author.textContent = who; q('.time', el).textContent = now(ts);
      if (tone && tone !== 'green') author.style.color = 'var(--color-' + tone + '-60)';   // the answer's own is green
      thread.appendChild(el); down(true); return el;
    }
    function set(el, text, done) {
      var box = q(':scope > .body > .text', el); if (!box) return;
      box.innerHTML = md(text); if (o.harmless) o.harmless(box); dress(box); el.dataset.raw = text;
      if (done) { el.removeAttribute('aria-busy'); highlight(box); }
      down(false);
    }
    /* copy: the action of a message copies its raw text */
    thread.addEventListener('click', function (e) {
      var t = e.target.closest('.actions .trigger[aria-label=copy]'); if (!t) return;
      var msg = t.closest('.chat-user, .chat-answer'); if (!msg || !navigator.clipboard) return;
      navigator.clipboard.writeText(msg.dataset.raw || msg.textContent.trim());
    });
    return { user: user, answer: answer, set: set, clear: clear, down: down };
  };

  /* ---- agents ---- */
  function json(url, init) {
    return fetch(API_BASE + url, init).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (d) {
        if (!r.ok) { var err = new Error(typeof d.detail === 'string' ? d.detail : d.error || 'HTTP ' + r.status); err.status = r.status; throw err; }
        return d;
      });
    });
  }
  var asked = null;
  function roster(fresh) {   // the agents that can be spoken to, in the order they are to stand
    if (!asked || fresh) { asked = json('/sr/agents/roster').then(function (d) { return d.agents || []; }); asked.catch(function () { asked = null; }); }
    return asked;
  }
  function span(seconds) {   // how long a turn took, as one says it
    var s = Math.round(seconds || 0); if (s < 60) return s + ' s';
    var m = Math.floor(s / 60); return m < 60 ? m + ' min' + (m < 5 && s % 60 ? ' ' + s % 60 + ' s' : '') : Math.floor(m / 60) + ' h ' + m % 60 + ' min';
  }
  function plain(tool) { return String(tool).replace(/^[a-z0-9]+__/, ''); }
  function count(n, word) { return n + ' ' + word + (n === 1 ? '' : 's'); }
  function ask(sid, agent, text) {
    return json('/session/' + encodeURIComponent(sid) + '/agent/' + encodeURIComponent(agent), { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ message: text }) });
  }
  function phaseWords(s) {
    var word = s.phase === 'waiting' ? 'waiting for another agent to finish' : s.phase || 'thinking';
    return word.charAt(0).toUpperCase() + word.slice(1) + ' … ' + span(s.seconds);
  }
  /* Shows in `el` what the running turn is doing and, when it is done, its answer. Resolves
   * to true when the answer stands, to false when `here()` says the page moved on. A pilot
   * that does not answer for a while is asked again: the turn does not depend on the asking. */
  function follow(T, el, sid, here) {
    var lost = 0;
    return new Promise(function (done) {
      (function look() {
        if (!here()) { done(false); return; }
        json('/session/' + encodeURIComponent(sid) + '/agent').then(function (s) {
          lost = 0; if (!here()) { done(false); return; }
          if (s.busy) { working(T, el, phaseWords(s)); setTimeout(look, 1500); return; }
          return json('/session/' + encodeURIComponent(sid) + '/messages').then(function (d) {
            if (!here()) { done(false); return; }
            var last = (d.messages || [])[d.messages.length - 1];
            if (last && last.role === 'assistant') say(T, el, last); else gone(T, el);
            done(true);
          });
        }).catch(function (err) {
          if (err.status === 404 || ++lost > 20) { T.set(el, '**Error:** ' + err.message, true); done(true); return; }
          setTimeout(look, 3000);
        });
      })();
    });
  }
  function working(T, el, text) {
    var box = q(':scope > .body > .text', el), p = q('.turn-now', box);
    if (!p) { box.textContent = ''; p = document.createElement('p'); p.className = 'turn-now typo-small'; p.setAttribute('role', 'status'); box.appendChild(p); }
    p.textContent = text;
  }
  function gone(T, el) { T.set(el, '**Error:** The turn was cut off (the pilot was restarted). Ask again.', true); }
  /* An answer of an agent, and under it how it came about: how long, with what, how many
   * pages it read, and what it left open. */
  function say(T, el, m) {
    var d = m.data || {}, bits = [];
    T.set(el, d.error ? '**Error:** ' + d.error : m.content || '', true);
    if (d.duration_ms) bits.push(span(d.duration_ms / 1000));
    var used = Array.isArray(d.tools_used) ? d.tools_used : []; if (used.length) bits.push(used.map(plain).join(', '));
    if (d.pages_read) bits.push(count(d.pages_read, 'page') + ' read');
    if ((d.open_points || []).length) bits.push(count(d.open_points.length, 'point') + ' not checked at a source');
    if (d.model_real) bits.push(d.model_real);
    if (!bits.length) return;
    var p = document.createElement('p'); p.className = 'turn typo-meta'; p.textContent = bits.join(' · ');
    if ((d.open_points || []).length) p.title = d.open_points.join('\n');
    q(':scope > .body > .text', el).appendChild(p);
  }
  window.agentTalk = { roster: roster, ask: ask, follow: follow, say: say, gone: gone, span: span, plain: plain, json: json, count: count };
})();
