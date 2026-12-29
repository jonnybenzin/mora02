/* One asset, looked at closely: the stage, the facts and the actions of `asset-detail` (Penpot,
 * comp / overlay), filled in one place for the library's file view and for the overlay.
 *
 * The overlay opens from any screen: a click on a picture, a film, a sound's stage or a text
 * that a step, a command, a drop zone or the bucket shows. It is drawn as `overlay-asset` and
 * read from the gallery on demand; css/asset-view.css holds its mechanics. A drawn sample is
 * nobody's asset: only what stands in one of the stores (or was picked from the disk) opens.
 *
 * A file's name is made by the machine and stays its ID. The title a person gives it lies with
 * the pilot (/assets/titles), by the path the web server shows the file under.
 *
 * window.assetView = { ... } at the end. Event on document: `asset-title` {path}. */
(function () {
  var q = function (s, el) { return (el || document).querySelector(s); };
  var qa = function (s, el) { return Array.prototype.slice.call((el || document).querySelectorAll(s)); };
  var WEB = location.origin, KEY = 'asset_titles';
  var KIND = { img: /\.(png|jpe?g|webp|gif|avif|svg)$/i, vid: /\.(mp4|webm|mov)$/i, aud: /\.(mp3|wav|flac|ogg|m4a)$/i, txt: /\.(txt|md|srt|vtt)$/i, doc: /\.(pdf|docx?|odt|rtf|epub)$/i };
  var WORD = { img: 'Image', vid: 'Video', aud: 'Audio', txt: 'Text', doc: 'Document' };
  // where files stand: the address, what the store is called here, its name in an asset reference
  var STORES = [
    ['/comfyui/wip/', 'ComfyUI', 'comfyui'], ['/comfyui-wip/', 'ComfyUI', 'comfyui'], ['/tool-assets/uploads/', 'Uploads', 'uploads'], ['/tool-assets/tts/', 'Speech', 'tts'],
    ['/tool-assets/music/', 'Music', ''], ['/tool-assets/gifer/', 'Gifer', 'gifer'], ['/tool-assets/clipper/', 'Clipper', 'clipper'], ['/tool-assets/typer/', 'Typer', 'typer'],
    ['/script-bot-assets/stock/', 'Stock', 'stock'], ['/pixeltext/', 'PixelText', 'pixeltext']
  ];

  /* ---- small things ---- */
  function two(n) { return String(n).padStart(2, '0'); }
  function day(ts) { var d = new Date(ts); return !ts || isNaN(d) ? '' : two(d.getDate()) + '/' + two(d.getMonth() + 1) + '/' + d.getFullYear(); }
  function when(ts) { var d = new Date(ts); return day(ts) && day(ts) + ' ' + two(d.getHours()) + ':' + two(d.getMinutes()); }
  function size(n) { return !n ? '' : n < 1e6 ? Math.max(1, Math.round(n / 1e3)) + ' KB' : (n / 1e6).toFixed(1) + ' MB'; }
  function length(s) { return !isFinite(s) ? '' : s < 60 ? s.toFixed(1) + ' s' : Math.floor(s / 60) + ':' + two(Math.floor(s % 60)); }
  function set(el, sel, text) { var n = q(sel, el); if (n) n.textContent = text == null ? '' : String(text); return n; }
  function show(el, on) { if (el) el.classList.toggle('is-hidden', !on); }
  function plain(path) { try { return decodeURIComponent(path); } catch (e) { return path; } }
  function kindOf(name) { for (var k in KIND) if (KIND[k].test(name)) return k; return ''; }
  function storeOf(path) { return STORES.filter(function (s) { return path.indexOf(s[0]) === 0; })[0] || null; }
  function onPhone() { return !!(window.phone && window.phone.on()); }
  function button(box, word) { return qa('.trigger', box).filter(function (t) { return t.textContent.trim().toLowerCase() === word; })[0]; }
  function id(a) { return a.name.replace(/\.[^.]+$/, '').replace(/_+$/, ''); }
  function wear(badge, k) { var use = badge && q('use', badge); if (use) use.setAttribute('href', 'icons/icons.svg#type-' + k); if (badge) badge.setAttribute('aria-label', WORD[k] || ''); }
  function copy(text) {   // the clipboard needs a secure page, which http://mora02.local is not: then the old way
    if (navigator.clipboard && window.isSecureContext) return navigator.clipboard.writeText(text).then(function () { return true; }, function () { return false; });
    var t = document.createElement('textarea'); t.value = text; t.style.cssText = 'position:fixed;opacity:0'; document.body.appendChild(t); t.select();
    var ok = false; try { ok = document.execCommand('copy'); } catch (e) { ok = false; } t.remove(); return Promise.resolve(ok);
  }

  /* ---- an asset from an address: {name, path, url, kind, store, ref, time, size} ---- */
  function fromUrl(url, name) {
    if (/^blob:/.test(url)) { var k = kindOf(name || ''); return k ? { name: name, path: '', url: url, kind: k, store: 'Your file' } : null; }
    var u; try { u = new URL(url, WEB); } catch (e) { return null; }
    var s = storeOf(u.pathname), file = plain(u.pathname.split('/').pop()), kind = kindOf(file); if (!s || !kind) return null;
    return { name: file, path: u.pathname, url: WEB + u.pathname, kind: kind, store: s[1], ref: refOf(u.pathname) };
  }
  function refOf(path) { var s = storeOf(path); return s && s[2] ? 'asset://' + s[2] + '/' + plain(path.slice(s[0].length)) : ''; }

  /* ---- titles ---- */
  var titles = {}, asked = null;
  try { titles = JSON.parse(localStorage.getItem(KEY) || '{}') || {}; } catch (e) { titles = {}; }
  function keepTitles() { try { localStorage.setItem(KEY, JSON.stringify(titles)); } catch (e) { /* full or off: asked for again next time */ } }
  function told(path) { document.dispatchEvent(new CustomEvent('asset-title', { detail: { path: path } })); }
  function api(path, init) {
    if (typeof API_BASE === 'undefined') return Promise.reject(new Error('no pilot'));
    return fetch(API_BASE + path, init).then(function (r) { return r.json().catch(function () { return {}; }).then(function (d) { if (!r.ok) throw new Error(d.error || (r.status === 404 ? 'the pilot does not know titles yet' : 'HTTP ' + r.status)); return d; }); });
  }
  function readTitles() {   // asked once a page, when a name is first to be shown
    asked = asked || api('/assets/titles').then(function (d) { var now = d.titles || {}, news = JSON.stringify(now) !== JSON.stringify(titles); titles = now; keepTitles(); if (news) told(''); }, function () { /* the names stand for themselves */ });
    return asked;
  }
  function title(a) { return (a.path && titles[plain(a.path)]) || id(a); }
  function rename(a, words) {
    var key = plain(a.path); words = words.trim(); if (words === id(a)) words = '';
    return api('/assets/title', { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ path: key, title: words }) })
      .then(function (d) { if (d.title) titles[key] = d.title; else delete titles[key]; keepTitles(); told(a.path); });
  }
  function forget(a) { delete titles[plain(a.path)]; keepTitles(); }

  /* ---- Markdown, as the chat sets it ---- */
  var DRESS = { 'typo-prose-body': 'p, ul, ol, blockquote', 'typo-prose-h': 'h1, h2, h3, h4, h5, h6', 'typo-prose-code': 'pre', 'typo-prose-table': 'table' };
  function harmless(box) {   // what is read from a file may come from outside
    qa('script, style, iframe, object, embed, form, link, meta', box).forEach(function (n) { n.remove(); });
    qa('*', box).forEach(function (n) { Array.prototype.slice.call(n.attributes).forEach(function (a) { if (/^on/i.test(a.name) || (/^(href|src|xlink:href|action|formaction)$/i.test(a.name) && /^\s*(javascript|data|vbscript):/i.test(a.value))) n.removeAttribute(a.name); }); });
    return box;
  }
  function prose() {   // the chat's answer without its trimmings: its rules set the text
    var el = document.createElement('div'); el.className = 'chat-answer';
    el.innerHTML = '<div class="body"><div class="text typo-prose-body"></div></div>'; return el;
  }
  function dress(text) {
    Object.keys(DRESS).forEach(function (cls) { DRESS[cls].split(', ').forEach(function (s) { qa(':scope > ' + s, text).forEach(function (n) { n.classList.add(cls); }); }); });
    qa('code', text).forEach(function (c) { if (!c.closest('pre')) c.classList.add('typo-prose-code-inline'); });
    if (window.hljs) qa('pre code', text).forEach(function (c) { try { window.hljs.highlightElement(c); } catch (e) { /* shown plain */ } });
  }

  /* ---- fill the drawing: view(el, {erase}) once, then .show(asset, {prev, next}) ---- */
  function view(el, o) {
    var viewer = q('.viewer', el), media = q('.media', viewer), arrows = qa(':scope > .trigger', viewer), facts = q('.facts', el), fact = q('.fact', facts).cloneNode(true);
    var actions = q('.actions', el), badge = q('.static-badge-icon', el), box = q('.input-title', el), field = q('.input-title-field', el), now = null, sure = null;
    var note = document.createElement('p'); note.className = 'asset-note typo-small is-hidden'; note.setAttribute('role', 'status'); box.parentNode.insertBefore(note, box.nextSibling);
    arrows[0].setAttribute('aria-label', 'Previous'); arrows[1].setAttribute('aria-label', 'Next');
    field.maxLength = 200; field.spellcheck = false; field.setAttribute('aria-label', 'Title');
    function say(text) { note.textContent = text; show(note, !!text); }
    function tell(name, value) { if (!value) return; var f = fact.cloneNode(true); f.dataset.fact = name; set(f, '.key', name); set(f, '.value', value).title = value; var old = q('[data-fact="' + name + '"]', facts); if (old) facts.replaceChild(f, old); else facts.appendChild(f); }
    /* How it was made, asked aside: the run and the flow lead there, the model says where it ran
     * (green on this machine, pink an API that costs money). What nobody knows is not shown. */
    function made(a) {
      if (!a.path || a.text != null) return;
      var plain; try { plain = decodeURIComponent(a.path); } catch (e) { return; }
      (a.origin ? Promise.resolve(a.origin) : fetch(API_BASE + '/sr/assets/origin?path=' + encodeURIComponent(plain)).then(function (r) { return r.ok ? r.json() : null; })).then(function (d) {
        if (!d) return; a.origin = d; if (now !== a) return;
        var lead = function (name, href) { var v = q('[data-fact="' + name + '"] .value', facts), l = document.createElement('a'); l.href = href; l.textContent = v.textContent; v.textContent = ''; v.appendChild(l); };
        if (d.model) { tell('Model', d.model); tell('Where', d.where); var v = q('[data-fact="Where"] .value', facts), b = document.createElement('span'); b.className = 'static-badge static-badge--' + (d.where === 'api' ? 'pink' : 'green'); b.innerHTML = '<span class="label typo-badge"></span>'; q('.label', b).textContent = d.where === 'api' ? 'API' : 'Local'; v.title = d.where === 'api' ? 'By an outside service' : 'On this machine'; v.textContent = ''; v.appendChild(b); }
        if (d.cost_usd) { tell('Cost', (d.cost_listed ? 'about ' : '') + '$' + d.cost_usd.toFixed(d.cost_usd < 0.01 ? 4 : 2)); if (d.cost_listed) q('[data-fact="Cost"] .value', facts).title = 'List price of today, the charge was not written down'; }
        if (d.pipeline && !d.chat) { tell('Flow', d.pipeline); if (d.saved) lead('Flow', 'next/flows.html#flow=' + encodeURIComponent(d.pipeline)); }
        if (d.run_id) { tell('Run', d.run_id); lead('Run', 'next/flows.html#run=' + encodeURIComponent(d.run_id)); }
      }).catch(function () { /* the facts stay few */ });
    }
    function quiet() { qa('video, audio', media).forEach(function (m) { m.pause(); }); }
    function calm() { var b = q('.trigger[data-sure]', actions); clearTimeout(sure); if (b) { delete b.dataset.sure; b.textContent = 'Delete'; } }
    function bucketWord() {
      var b = button(actions, 'add to bucket') || button(actions, 'in the bucket'), on = !!(now && window.bucket && window.bucket.has(now.url));
      if (b) { b.textContent = on ? 'In the bucket' : 'Add to bucket'; b.disabled = on; show(b, !!(now && now.path)); }
    }
    function heading() { if (now && document.activeElement !== field) field.value = title(now); }
    function text(a, words) {
      media.textContent = '';
      if (!words.trim()) { var p = document.createElement('p'); p.className = 'asset-empty typo-small'; p.textContent = 'This file is empty.'; media.appendChild(p); return; }
      var el_ = prose(), t = q('.text', el_);
      if (/\.md$/i.test(a.name) && window.marked) { var raw = document.createElement('template'); raw.innerHTML = window.marked.parse(words); t.appendChild(harmless(raw.content)); dress(t); window.dressLinks(t); }
      else { t.textContent = words; t.classList.add('asset-plain'); }
      media.appendChild(el_);
    }
    function put(a) {
      var here = function (f) { return function () { if (now === a) f(); }; }, m;
      media.textContent = ''; media.removeAttribute('style'); viewer.dataset.kind = a.kind; media.tabIndex = -1;
      if (a.text != null) { text(a, a.text); return; }
      if (a.kind === 'img') { m = new Image(); m.alt = title(a); m.onload = here(function () { tell('Measures', m.naturalWidth + ' x ' + m.naturalHeight); }); }
      else if (a.kind === 'vid') { m = document.createElement('video'); m.controls = m.loop = m.playsInline = true; m.preload = 'metadata'; m.onloadedmetadata = here(function () { tell('Measures', m.videoWidth + ' x ' + m.videoHeight); tell('Length', length(m.duration)); }); }
      else if (a.kind === 'aud') { m = document.createElement('audio'); m.controls = true; m.preload = 'metadata'; m.onloadedmetadata = here(function () { tell('Length', length(m.duration)); }); }
      else if (a.kind === 'txt') { media.tabIndex = 0; fetch(a.url).then(function (r) { if (!r.ok) throw new Error('HTTP ' + r.status); return r.text(); }).then(function (t) { if (now === a) text(a, t); }, function (e) { if (now === a) { media.textContent = ''; say('The text could not be read (' + e.message + ').'); } }); return; }
      else { m = document.createElement('iframe'); m.title = a.name; m.setAttribute('sandbox', ''); }
      m.onerror = here(function () { say('This file could not be loaded.'); });
      // an iPhone shows a film black until it plays, unless a moment in it is asked for
      m.src = a.url + (a.kind === 'vid' && onPhone() && !/^blob:/.test(a.url) ? '#t=0.001' : ''); media.appendChild(m);
    }
    function facts_(a) {
      facts.textContent = ''; tell('ID', a.name ? id(a) : ''); tell('Source', a.store); tell('Date', when(a.time)); tell('Size', size(a.size)); if (a.name) tell('Format', a.name.split('.').pop().toUpperCase());
      if (a.size || a.text != null) return;
      if (a.path) fetch(a.url, { method: 'HEAD' }).then(function (r) { if (!r.ok) return; a.size = +r.headers.get('content-length') || 0; a.time = Date.parse(r.headers.get('last-modified') || '') || 0; if (now === a) { tell('Date', when(a.time)); tell('Size', size(a.size)); } }).catch(function () { /* the facts stay few */ });
      else fetch(a.url).then(function (r) { return r.blob(); }).then(function (b) { a.size = b.size; if (now === a) tell('Size', size(b.size)); }).catch(function () { /* the same */ });
    }
    var me = {
      show: function (a, way) {
        if (document.activeElement === field) field.blur();   // a title half typed belongs to the asset that leaves
        quiet(); calm(); say(''); now = a; way = went = way || {};
        arrows[0].style.visibility = way.prev ? '' : 'hidden'; arrows[1].style.visibility = way.next ? '' : 'hidden';
        wear(badge, a.kind); show(box, !!a.path); field.value = title(a); readTitles();
        facts_(a); made(a); put(a); bucketWord();
        show(button(actions, 'download'), a.text == null); show(button(actions, 'copy link') || button(actions, 'copy text'), true);
        var c = button(actions, 'copy link') || button(actions, 'copy text'); if (c) { c.textContent = a.text != null ? 'Copy text' : 'Copy link'; show(c, a.text != null || !!a.path); }
        show(button(actions, 'delete'), !!(o.erase && o.erase.can(a)));
      },
      now: function () { return now; }, quiet: quiet, say: say, viewer: viewer, media: media,
      leave: function () { if (document.activeElement === field) field.blur(); quiet(); calm(); }
    };
    /* On a phone the arrows give way to the finger (css/phone.css): the asset goes along with
     * it, and let go far or fast enough it leaves and its neighbour comes in from the other
     * side. Up and down scrolls the page as ever, two fingers zoom, the lowest strip of a
     * film is its own slider's. At either end it only gives a little. */
    var from = null, went = {};
    // next: 2 parts out, 3 parts in; back: not far enough, it returns
    var onward = function () { return motionOf('asset-swipe-next', 300, 'ease-out'); }, home = function () { return motionOf('asset-swipe-back', 160, 'ease-out'); };
    function slide(a, b, ms, bend) { return media.animate([{ translate: a + 'px 0' }, { translate: b + 'px 0' }], { duration: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 0 : ms, easing: bend }); }
    viewer.addEventListener('touchstart', function (e) {
      from = null; var t = e.touches[0], v = e.target.nodeName === 'VIDEO' && e.target.getBoundingClientRect();
      if (!onPhone() || e.touches.length > 1 || (window.visualViewport && window.visualViewport.scale > 1.02) || (v && v.bottom - t.clientY < 64)) return;
      from = { x: t.clientX, y: t.clientY, at: Date.now(), dx: 0, on: false };
    }, { capture: true, passive: true });
    viewer.addEventListener('touchmove', function (e) {
      if (!from) return;
      var dx = e.touches[0].clientX - from.x, dy = e.touches[0].clientY - from.y;
      if (e.touches.length > 1 || (!from.on && Math.abs(dy) > 10 && Math.abs(dy) >= Math.abs(dx))) { from = null; media.style.translate = ''; return; }
      if (!from.on && Math.abs(dx) < 10) return;
      from.on = true; from.dx = dx; if (e.cancelable) e.preventDefault();
      media.style.translate = (went[dx < 0 ? 'next' : 'prev'] ? dx : dx / 4) + 'px 0';
    }, { capture: true, passive: false });
    function lift(e) {
      var f = from; from = null; if (!f || !f.on) return;
      var by = f.dx < 0 ? 1 : -1, wide = viewer.offsetWidth, far = Math.abs(f.dx) > wide / 4 || (Math.abs(f.dx) > 30 && Date.now() - f.at < 300);
      if (e.type === 'touchcancel' || !far || !went[by > 0 ? 'next' : 'prev']) { var was = parseFloat(media.style.translate) || 0; media.style.translate = ''; slide(was, 0, home().ms, home().bend); return; }
      quiet(); var out = slide(f.dx, -by * wide, onward().ms * .4, onward().bend); media.style.translate = -by * wide + 'px 0';
      out.onfinish = function () {
        viewer.style.minHeight = viewer.offsetHeight + 'px';   // the page below stays where it is until the next one has its size
        o.step(by); media.style.translate = ''; slide(by * wide, 0, onward().ms * .6, onward().bend);
        var m = q('img, video', media), free = function () { viewer.style.minHeight = ''; };
        if (m) ['load', 'loadedmetadata', 'error'].forEach(function (n) { m.addEventListener(n, free, { once: true }); }); else free();
      };
    }
    viewer.addEventListener('touchend', lift, true); viewer.addEventListener('touchcancel', lift, true);
    arrows.forEach(function (b, i) { b.addEventListener('click', function () { o.step(i ? 1 : -1); }); });
    field.addEventListener('change', function () {
      var a = now; if (!a || !a.path || field.value.trim() === title(a)) { heading(); return; }
      say(''); rename(a, field.value).then(function () { if (now === a) heading(); }, function (e) { if (now === a) say('Title not saved: ' + e.message + '.'); });
    });
    field.addEventListener('blur', function () { if (now && !field.value.trim()) field.value = title(now); });
    field.addEventListener('keydown', function (e) {
      if (e.key === 'Enter') { e.preventDefault(); field.blur(); }
      else if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); field.value = title(now); field.blur(); }
    });
    actions.addEventListener('click', function (e) {
      var b = e.target.closest('.trigger'), a = now; if (!b || !a) return;
      var word = b.textContent.trim().toLowerCase();
      if (word === 'download') { var l = document.createElement('a'); l.href = a.url; l.download = a.name; document.body.appendChild(l); l.click(); l.remove(); }
      else if (word === 'copy link' || word === 'copy text') copy(a.text != null ? a.text : a.url).then(function (ok) { b.textContent = ok ? 'Copied' : 'Not copied'; setTimeout(function () { b.textContent = now && now.text != null ? 'Copy text' : 'Copy link'; }, 1200); });
      else if (word === 'add to bucket') window.bucket.add({ type: { img: 'image', vid: 'video', aud: 'audio' }[a.kind] || 'text', url: a.url, thumb: a.kind === 'img' ? a.url : '', label: title(a), source: 'library', ref: refOf(a.path) });
      else if (word === 'delete') { b.dataset.sure = '1'; b.textContent = 'Really delete?'; sure = setTimeout(calm, 4000); }   // asked once more, on the same spot
      else if (b.dataset.sure) {
        clearTimeout(sure); b.disabled = true; b.textContent = 'Deleting …';
        o.erase.run(a).then(function () { b.disabled = false; calm(); forget(a); }, function (err) { b.disabled = false; calm(); say('Not deleted: ' + err.message); });
      }
    });
    document.addEventListener('bucket-change', bucketWord);
    document.addEventListener('asset-title', heading);
    return me;
  }

  /* ---- the overlay ---- */
  var over = null, detail = null, row = [], at = 0, before = null, held = [], loading = null;
  function build() {
    loading = loading || window.drawnDoc().then(function (doc) {
      var drawn = q('.overlay-asset', doc); if (!drawn) throw new Error('overlay-asset is not in the gallery');
      over = document.importNode(drawn, true); over.setAttribute('role', 'dialog'); over.setAttribute('aria-modal', 'true'); over.tabIndex = -1;
      detail = view(q('.asset-detail', over), { step: step });
      var x = q('.bar > .trigger', over); x.setAttribute('aria-label', 'Close'); x.addEventListener('click', close);
      over.addEventListener('click', function (e) {   // the ground around the asset
        if (e.target === over || e.target.matches('.bar, .viewer, .media, .asset-detail') || (e.target.closest('.media') && e.target.matches('.chat-answer, .body'))) { if (!String(window.getSelection())) close(); }
      });
    });
    loading.catch(function () { loading = null; });
    return loading;
  }
  function look() { var a = row[at]; over.setAttribute('aria-label', a.path ? title(a) : a.name || 'Text'); detail.show(a, { prev: at > 0, next: at < row.length - 1 }); }
  function step(by) { if (row[at + by]) { at += by; look(); } }
  function open(list, i) {
    return build().then(function () {
      if (over.isConnected) return;
      row = list; at = i || 0; before = document.activeElement;
      qa('video, audio').forEach(function (m) { if (!m.paused) m.pause(); });
      held = qa(':scope > *', document.body).filter(function (n) { return !n.inert && !/^(SCRIPT|STYLE)$/.test(n.nodeName); }); held.forEach(function (n) { n.inert = true; });
      document.body.appendChild(over); look(); over.focus({ preventScroll: true });
    });
  }
  function close() {
    if (!over || !over.isConnected) return;
    detail.leave(); detail.media.textContent = ''; held.forEach(function (n) { n.inert = false; }); over.remove();
    if (before && before.isConnected) before.focus({ preventScroll: true });
  }
  window.addEventListener('hashchange', close);   // a link among the facts led somewhere else on this page
  window.addEventListener('keydown', function (e) {   // before the screen's own keys
    if (!over || !over.isConnected || e.ctrlKey || e.metaKey || e.altKey) return;
    var typing = e.target.closest && e.target.closest('input, textarea, video, audio');
    if (e.target.closest && e.target.closest('.input-title-field')) return;
    if (e.key === 'Escape') { e.preventDefault(); e.stopImmediatePropagation(); close(); }
    else if (!typing && (e.key === 'ArrowLeft' || e.key === 'ArrowRight')) { e.preventDefault(); e.stopImmediatePropagation(); step(e.key === 'ArrowLeft' ? -1 : 1); }
  }, true);

  /* ---- what opens it ---- */
  var PLACE = '.media, .static-thumb, .picture';
  function assetIn(place) {   // what a stage or a thumb shows, null when it is a sample or nothing
    var row_ = place.closest('.sidebar-bucket[data-bucket="open"] .list-row[data-index]');
    if (row_ && window.bucket) { var it = window.bucket.items()[+row_.dataset.index]; return it ? fromUrl(it.url) : null; }
    var m = q(':scope > video, :scope > audio, :scope > img', place), url = m && (m.currentSrc || m.src);
    if (!url) { var b = /^url\(["']?(.*?)["']?\)$/.exec(place.style.backgroundImage || ''); url = b && b[1]; }
    if (url) { var a = fromUrl(url, place.title); if (a) return a; }
    var made = place.closest('[data-made]'), said = made && q(':scope > .text', place);
    if (said && said.textContent.trim()) { try { var j = JSON.parse(made.dataset.made); if (j && j.text) return { name: '', path: '', url: '', kind: 'txt', store: made.dataset.op || 'This step', text: j.text }; } catch (e) { /* no result */ } }
    return null;
  }
  var down = null;
  document.addEventListener('pointerdown', function (e) { down = [e.clientX, e.clientY]; }, true);
  document.addEventListener('click', function (e) {
    if (e.defaultPrevented || e.button || !e.target.closest || !document.body.dataset.screen || document.body.dataset.screen === 'pixel') return;
    if (down && Math.abs(e.clientX - down[0]) + Math.abs(e.clientY - down[1]) > 6) return;   // something was carried
    var place = e.target.closest(PLACE); if (!place || (over && over.contains(place))) return;
    if (e.target.closest('button, a, input, textarea, select, audio, [contenteditable]:not([contenteditable="false"]), .menu')) return;
    if (place.closest('[role="link"], .asset-detail, .card-media, .article') || String(window.getSelection())) return;   // these have their own click
    if (e.target.nodeName === 'VIDEO') { var r = e.target.getBoundingClientRect(); if (r.bottom - e.clientY < Math.min(56, r.height / 3)) return; }   // the film's own controls
    var a = assetIn(place); if (!a) return;
    e.preventDefault(); e.stopPropagation();
    // the arrows lead through what stands in the same place: the thumbs of one field, or all results of the screen
    var FIELD = '.thumbs, .input-drop, .list', field = place.closest(FIELD), box = field || place.closest('.content') || document.body, list = [], i = 0;
    qa(PLACE, box).forEach(function (p) { if (!p.getClientRects().length || (!field && p.closest(FIELD)) || (p !== place && p.parentNode.closest(PLACE) && !p.parentNode.closest('.lab-many'))) return; var x = p === place ? a : assetIn(p); if (!x) return; if (p === place) i = list.length; list.push(x); });
    if (list[i] !== a) { list = [a]; i = 0; }
    open(list, i).catch(function (err) { console.warn('asset view:', err.message); });
  }, true);

  window.assetView = { open: open, close: close, view: view, fromUrl: fromUrl, title: title, id: id, readTitles: readTitles, kindOf: kindOf, storeOf: storeOf, wear: wear,
    day: day, when: when, size: size, harmless: harmless, prose: prose, dress: dress };
})();
