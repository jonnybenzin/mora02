/* When EXPORT does not get through: what happened, how far it came, what to do now.
 *
 * Shared by the studios that export (into Penpot, then compiled into the UI by the local
 * service, scripts/penpot-doctor-server.py). The scripts behind it say precisely what is
 * wrong, but to somebody who knows them; read() turns their words into one of the cases below.
 *
 *   exportHelp.read(problem)          -> the case {title, steps, copy, far}
 *   exportHelp.show(button, problem, again)   the panel under the button; again() is Try again
 *   exportHelp.close()
 * problem: { step: 'save' | 'service' | 'draw' | 'compile', status: HTTP status or 0,
 *            text: the message or the script's output, what: name of what was exported }
 * A step of a case is a text, or [text, command]. Nothing here runs a command: a repair writes
 * to the Penpot file and wants its tab closed, that stays a person's decision. */
(function () {
  'use strict';
  var RESTART = 'systemctl --user restart mora02-penpot-doctor', ENV = 'docker/.env';
  var PENPOT = 'http://' + (location.hostname || 'localhost') + ':8101';
  // The export service answers on the workstation's localhost only, never on mora02.local or an
  // IP address (2026-12-30: a restart was advised where only the address was wrong).
  var AWAY = !/^(localhost|127\.0\.0\.1)$/.test(location.hostname);
  var HERE = 'http://localhost:8092/pilot/' + (/(?:next\/)?[^\/]*$/.exec(location.pathname) || [''])[0];
  var AGAIN = 'Then press Try again.', CLAUDE = 'Press Copy report and paste it to Claude Code.';

  function command(text, verb) {   // the scripts name the command that sets a finding right, with its full path
    var m = new RegExp('python3 \\S*penpot-doctor\\.py ' + verb + ' [\\w.-]+').exec(text); return m ? m[0] : '';
  }
  function noPenpot(t) {
    if (/PENPOT_ACCESS_TOKEN not set|HTTP 401|HTTP 403/.test(t)) return { title: 'Penpot does not accept the access token', steps: ['Open Penpot, click your name, then Access tokens, and make a new one.', 'Put it into ' + ENV + ' as PENPOT_ACCESS_TOKEN.', AGAIN] };
    if (/conflict/i.test(t)) return { title: 'Somebody changed the Penpot file at the same moment', steps: ['Save and close the tab of the file in Penpot.', AGAIN] };
    if (/URLError|Connection refused|timed out|Connection reset|HTTP 50[234]/.test(t)) return { title: 'Penpot does not answer', steps: ['Open ' + PENPOT + ' in the browser.', ['If the page does not load, start Penpot:', 'cd /opt/mora02/docker && docker compose up -d'], 'Wait until Penpot shows your files. ' + AGAIN] };
    if (/: \d+ matches/.test(t)) return { title: 'The Penpot file was not found by its name', steps: ['Look in Penpot whether the file is still called mora02_UI, and that there is only one of that name.', AGAIN] };
    return null;
  }
  function wrongAddress() {
    return { title: 'Export does not work from this address', steps: [['On the workstation itself, open the studio under this address:', HERE], 'Press Export there. Your work is saved and will be there too.', ['Still no answer there? Start the export service in a terminal:', RESTART]], far: [true, false, false] };
  }
  function read(p) {
    var t = String(p.text || ''), what = p.what || 'it', c = null, m;
    if (p.step === 'save') {
      if (p.status === 401 || p.status === 403) c = { title: 'Pilot does not accept the password', steps: ['Reload this page and type the Pilot token when it asks. Your work stays in this browser.', AGAIN] };
      else if (p.status === 404 || p.status === 405) c = { title: 'Pilot is older than this studio', steps: [['Build Pilot anew:', 'cd /opt/mora02/docker && docker compose up -d --build pilot'], AGAIN] };
      else if (!p.status) c = { title: 'Pilot does not answer', steps: [['Start Pilot:', 'cd /opt/mora02/docker && docker compose up -d pilot'], 'Your work stays in this browser meanwhile. ' + AGAIN] };
      else c = { title: 'It could not be saved', steps: ['Press Try again.', 'Still the same? ' + CLAUDE] };
      c.far = [false, false, false];
    } else if (p.step === 'service') {
      if (p.status === 409) c = { title: 'Another export or compile is still running', steps: ['Wait a minute.', AGAIN], far: [true, false, false] };
      else if (p.status === 403) c = wrongAddress();
      else if (p.started) c = { title: 'The export service stopped on the way', steps: [['Start it again in a terminal:', RESTART], 'Press Try again. That is safe: what is in Penpot already is not drawn twice.'], far: [true, null, null] };
      else if (AWAY) c = wrongAddress();
      else c = { title: 'The export service does not answer', steps: [['Start it in a terminal on the workstation:', RESTART], AGAIN], far: [true, false, false] };
    } else if (p.step === 'draw') {
      c = noPenpot(t);
      if (!c && (m = /(\S+) is no token of the Penpot file/.exec(t))) c = { title: 'The colour ' + m[1].replace(/^--/, '') + ' does not exist in Penpot', steps: ['Choose another colour here in the studio. Or make a token of that name in Penpot.', AGAIN] };
      if (!c && /drawn by hand/.test(t)) c = { title: 'Penpot already has an icon called ' + what, steps: ['Give your animation another name here, at the top under Title.', 'Export again.'] };
      if (!c && /has no such base duration/.test(t)) c = { title: 'A base token is no longer in Penpot', steps: ['Open Details below: it names the token.', 'Take its change back here: click the number of changes next to Save, then Undo.', AGAIN] };
      if (!c && /NOT AS EXPECTED/.test(t)) c = { title: 'Penpot did not keep all settings', steps: ['Reload the tab of the file in Penpot.', 'Press Try again.', 'Still the same? ' + CLAUDE], far: [true, null, false] };
      if (!c && /no record in/.test(t)) c = { title: 'The saved animation was not found', steps: ['Change something small, then press Save.', AGAIN] };
      if (!c && /NOT as written/.test(t)) c = { title: 'Penpot did not keep the icon as it was drawn', steps: ['Reload the tab of the file in Penpot and look at the icon.', 'Press Try again.', 'Still the same? ' + CLAUDE], far: [true, null, false] };
      c = c || { title: 'It could not be drawn into Penpot', steps: ['Press Try again.', 'Still the same? ' + CLAUDE] };
      c.far = c.far || [true, false, false];
    } else {
      var bad = t.split('\n').filter(function (l) { return /^\s+!!\s/.test(l); }).join('\n'), repair = command(t, 'repair');
      if (/COMPILE FAILED at motion/.test(t)) c = /token set studio/.test(t) ? { title: 'A token of the set studio cannot be read', steps: ['Open Details below: it names the token.', 'Somebody changed it by hand in Penpot? Press Try again in the motion studio: Export writes the set anew.', 'Still the same? ' + CLAUDE] } : { title: 'The motion rules for the UI could not be written', steps: ['Press Try again.', 'Still the same? ' + CLAUDE] };
      else if (/COMPILE FAILED/.test(t)) c = noPenpot(t) || { title: 'The compile broke off', steps: ['Press Try again.', 'Still the same? ' + CLAUDE] };
      else if (/did not run/.test(t)) c = noPenpot(t) || { title: 'The Penpot file could not be checked', steps: ['Press Try again.', 'Still the same? ' + CLAUDE] };
      else if (bad) {
        // only sizes and swapped parts can have been meant; a token that does not fit cannot be accepted
        var must = /tokens fit|own values noted/.test(bad), unclear = /can be told from/.test(bad), meant = /kept their sizes|swapped parts are in place/.test(bad), fix = ['Close the tab of the file in Penpot. Then repair it in a terminal:', repair || 'python3 /opt/mora02/scripts/penpot-doctor.py repair mora02_UI'];
        c = { title: 'The check found something in the Penpot file', steps: ['Open Details below: it names the places.'] };
        if (unclear) c.steps.push('Swap the parts named there once more in Penpot.');
        if (must) c.steps.push(fix);
        else if (meant) c.steps.push('You changed that on purpose? Press Accept in the Penpot plugin.', ['Not on purpose? ' + fix[0], fix[1]]);
        c.steps.push(AGAIN);
      } else c = { title: 'It could not be compiled', steps: ['Press Try again.', 'Still the same? ' + CLAUDE] };
      c.far = [true, true, false];
    }
    m = c.steps.filter(Array.isArray)[0]; c.copy = m ? m[1] : ''; return c;
  }

  var box = null, from = null;
  function el(tag, cls, text, into) { var e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; if (into) into.appendChild(e); return e; }
  function key(text, fn, into, tone) { var b = el('button', 'prim-reset trigger trigger--compact typo-small-strong' + (tone ? ' tone-' + tone : ''), text, into); b.type = 'button'; b.addEventListener('click', fn); return b; }
  function copy(text, b) {
    var was = b.textContent, ok = function (yes) { b.textContent = yes ? 'Copied' : 'Mark and copy it by hand'; setTimeout(function () { b.textContent = was; }, 1600); };
    // the clipboard is there on localhost only; under the machine's name the old way has to do
    if (navigator.clipboard && window.isSecureContext) { navigator.clipboard.writeText(text).then(function () { ok(true); }, function () { ok(false); }); return; }
    var a = el('textarea', '', null, document.body); a.value = text; a.style.cssText = 'position:fixed;opacity:0'; a.select(); var done = false; try { done = document.execCommand('copy'); } catch (e) { /* by hand then */ } a.remove(); b.focus(); ok(done);
  }
  function close() { if (box) { box.remove(); box = null; if (from) from.focus(); } }
  function place() {
    if (!box || !from) return; var r = from.getBoundingClientRect();
    box.style.left = Math.max(16, Math.min(r.right - box.offsetWidth, window.innerWidth - box.offsetWidth - 16)) + 'px'; box.style.top = Math.max(16, Math.min(r.bottom + 8, window.innerHeight - box.offsetHeight - 16)) + 'px';
  }
  function show(button, p, again) {
    if (box) box.remove();
    var c = read(p), far = ['Saved', 'In Penpot', 'Live'], word = function (v) { return v === null ? 'not known' : v ? 'yes' : 'no'; };
    from = button; box = el('div', 'export-help typo-small'); box.setAttribute('role', 'alertdialog'); box.setAttribute('aria-label', 'Export did not get through');
    var bar = el('span', 'static-error', null, box); el('span', 'label typo-small', c.title, bar);
    var x = el('button', 'prim-reset trigger trigger--icon', null, bar); x.type = 'button'; x.setAttribute('aria-label', 'close'); x.innerHTML = '<svg class="ico" aria-hidden="true"><use href="icons/icons.svg#close"/></svg>'; x.addEventListener('click', close);
    var f = el('div', 'far', null, box); far.forEach(function (n, i) { var s = el('span', '', n + ':', f); el('b', '', word(c.far[i]), s); });
    if (c.far[2] === false) f.lastChild.dataset.tooltip = 'The UI stays exactly as it was before.';
    el('h3', 'typo-small-strong', 'What to do now', box);
    var ol = el('ol', '', null, box); c.steps.forEach(function (s) { var li = el('li', '', null, ol); el('span', '', Array.isArray(s) ? s[0] : s, li); if (Array.isArray(s)) el('code', '', s[1], li); });
    var keys = el('div', 'keys', null, box);
    key('Try again', function () { close(); again(); }, keys, 'blue');
    if (c.copy) { var k = key('Copy command', function () { copy(c.copy, k); }, keys); }
    var report = 'Export did not get through: ' + c.title + '\nwhat: ' + (p.what || '') + '\nstep: ' + p.step + (p.status ? ', HTTP ' + p.status : '') + '\nsaved: ' + word(c.far[0]) + ', in Penpot: ' + word(c.far[1]) + ', live: ' + word(c.far[2]) + '\npage: ' + location.pathname + '\ntime: ' + new Date().toLocaleString('de-DE') + '\n\n' + (p.text || '(no output)');
    var r = key('Copy report', function () { copy(report, r); }, keys);
    var ex = el('div', 'view-expander', null, box); ex.innerHTML = '<button type="button" class="prim-reset header" aria-expanded="false"><span class="label typo-small-strong">Details</span><svg class="chevron ico" aria-hidden="true"><use href="icons/icons.svg#chevron-right"/></svg></button><div class="content"><div class="content-inner typo-small"></div></div>';
    el('pre', '', p.text || 'Nothing more is known.', ex.querySelector('.content-inner'));
    ex.addEventListener('transitionend', place);
    document.body.appendChild(box); place(); keys.firstChild.focus({ preventScroll: true });
    return c;
  }
  var link = document.createElement('link'); link.rel = 'stylesheet'; link.href = 'css/export-help.css'; link.onload = place; document.head.appendChild(link);
  document.addEventListener('keydown', function (e) { if (e.key === 'Escape' && box) { close(); e.stopPropagation(); } });
  window.addEventListener('resize', place);
  window.exportHelp = { read: read, show: show, close: close };
})();
