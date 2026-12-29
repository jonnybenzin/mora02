/* The library (next/library.html): what the machine made (Files) and what is known about it (Wiki).
 *
 * Nothing here draws. The card, the row, the article's headings, its pictures and the entries
 * beside it are the samples from Penpot (screen / library), read once and
 * cloned; the look is the compiled CSS. Mechanics Penpot cannot draw: css/screen-library.css.
 * One file is shown by js/asset-view.js, the same as in the overlay of every other screen.
 *
 * Files come from the folders the web server lists as JSON, the wiki from the compendium's
 * Markdown (kompendium/, served under /wiki/). There is no upload page: Upload opens the drop
 * zone above the files, and a file carried over the page opens it as well.
 *
 * The address says what is shown (#wiki, #wiki=atlas/baserow, #file=<path>), so a reload, a
 * link and the browser's Back land where they should. */
(function () {
  if (!document.body || document.body.dataset.screen !== 'library') return;
  var q = function (s, el) { return (el || document).querySelector(s); };
  var qa = function (s, el) { return Array.prototype.slice.call((el || document).querySelectorAll(s)); };
  var A = window.assetView, WEB = location.origin, PAGE = 48;   // cards or rows added at a time, as one scrolls
  var body = document.body, view = {};
  ['files', 'wiki', 'article', 'file'].forEach(function (v) { view[v] = q('.content[data-view="' + v + '"]'); });
  if (!view.files || !view.wiki || !view.article || !view.file) return;

  /* ---- small things ---- */
  var day = A.day, when = A.when, size = A.size, wear = A.wear;
  function count(n, one, many) { return n.toLocaleString('en-US') + ' ' + (n === 1 ? one : many); }
  function set(el, sel, text) { var n = q(sel, el); if (n) n.textContent = text == null ? '' : String(text); return n; }
  function show(el, on) { if (el) el.classList.toggle('is-hidden', !on); }
  function fold(text) { return String(text || '').toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, ''); }
  function words(text) { return fold(text).split(/\s+/).filter(Boolean); }
  function keep(key, value) { try { sessionStorage.setItem(key, JSON.stringify(value)); } catch (e) { /* full or off: read anew next time */ } }
  function kept(key) { try { return JSON.parse(sessionStorage.getItem(key) || 'null'); } catch (e) { return null; } }
  function getJson(url) { return fetch(url).then(function (r) { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); }); }
  function getText(url) { return fetch(url).then(function (r) { if (!r.ok) throw new Error('HTTP ' + r.status); return r.text(); }); }
  function button(box, word) { return qa('.trigger', box).filter(function (t) { return t.textContent.trim().toLowerCase() === word; })[0]; }
  // The line under the headline is there from the first moment: with the count this browser saw
  // last, else empty but as high as it will be. Without it the headline jumped when the count came.
  var COUNTS = 'library_counts', counts = {}; try { counts = JSON.parse(localStorage.getItem(COUNTS) || '{}') || {}; } catch (e) { counts = {}; }
  function headMeta(names, text) {
    var key = names[0];
    if (text && counts[key] !== text) { counts[key] = text; try { localStorage.setItem(COUNTS, JSON.stringify(counts)); } catch (e) { /* full or off: the line starts empty */ } }
    names.forEach(function (v) { set(document, '.header[data-view="' + v + '"] > .title > .meta', text || counts[key] || '\u00a0'); });
  }

  /* ---- a shelf: a search field, choices, cards or rows, more as one scrolls ---- */
  function pulldown(el, name, options, change) {   // options: [value, words]
    var field = q('.field', el), value = q('.value', el), menu = q('.menu', el), row = q('.option', menu).cloneNode(true);
    field.setAttribute('aria-label', name);
    function fill(list, chosen) {
      menu.textContent = '';
      list.forEach(function (o) {
        var li = row.cloneNode(true); li.textContent = o[1]; li.dataset.value = o[0];
        li.setAttribute('aria-selected', String(o[0] === chosen)); menu.appendChild(li);
        if (o[0] === chosen) { value.textContent = o[1]; el.dataset.value = o[0]; }
      });
    }
    fill(options, options[0][0]);
    var watch = new MutationObserver(function () {   // base.js opens, closes and marks; what is marked is the choice
      var li = q('.option[aria-selected="true"]', menu); if (!li || li.dataset.value === el.dataset.value) return;
      el.dataset.value = li.dataset.value; change(li.dataset.value);
    });
    watch.observe(menu, { subtree: true, attributes: true, attributeFilter: ['aria-selected'] });
    return { fill: function (list, chosen) { watch.disconnect(); fill(list, chosen); watch.observe(menu, { subtree: true, attributes: true, attributeFilter: ['aria-selected'] }); }, el: el };
  }
  function shelf(content, o) {   // o: card(item), row(item), open(item), items() -> what is to be shown, in order
    var masonry = q('.masonry', content), list = q('.board > .list', content), field = q('.input-field', content);
    var drawn = qa('.masonry .column > *', content), card = (drawn.filter(function (c) { return q('.meta', c); })[0] || drawn[0]).cloneNode(true), row = q('.list-row', list).cloneNode(true), rule = q('.static-divider', list).cloneNode(true);
    var note = document.createElement('p'); note.className = 'note typo-small'; note.setAttribute('role', 'status'); list.parentNode.appendChild(note);
    var column = q('.column', masonry), KEY = 'library_' + o.name + '_mode', mode = kept(KEY) === 'list' ? 'list' : 'cards', now = [], shown = 0;
    field.type = 'search'; field.autocomplete = 'off'; field.spellcheck = false;
    function empty() { qa('.column', masonry).forEach(function (c) { c.textContent = ''; }); list.textContent = ''; shown = 0; }
    function more() {
      if (shown >= now.length) return;
      now.slice(shown, shown + PAGE).forEach(function (it) {
        var el = mode === 'list' ? o.row(row.cloneNode(true), it) : o.card(card.cloneNode(true), it);
        el._item = it; el.tabIndex = 0; el.setAttribute('role', 'link');
        if (mode === 'list') { if (!list.firstChild) list.appendChild(rule.cloneNode(true)); list.appendChild(el); list.appendChild(rule.cloneNode(true)); }
        else q('.column', masonry).appendChild(el);
      });
      shown += PAGE;
      if (mode === 'cards' && window.masonryLayout) window.masonryLayout(masonry);
      pictures(content);
    }
    function near() { return content.scrollHeight - content.scrollTop - content.clientHeight < 900; }
    function fillUp() { var n = 0; while (body.dataset.view === o.name && shown < now.length && near() && n++ < 20) more(); }
    function draw() {
      now = o.items(words(field.value)); empty(); show(masonry, mode === 'cards'); show(list, mode === 'list');
      more(); fillUp(); content.scrollTop = 0;
      note.textContent = o.says(now.length, field.value.trim()); show(note, !!note.textContent);
    }
    content.addEventListener('scroll', function () { if (near()) more(); }, { passive: true });
    window.addEventListener('resize', fillUp);
    field.addEventListener('input', draw);
    field.addEventListener('keydown', function (e) { if (e.key === 'Escape' && field.value) { e.preventDefault(); field.value = ''; draw(); } });
    function hit(e) { return e.target.closest ? e.target.closest('.masonry .column > *, .list > .list-row') : null; }
    content.addEventListener('click', function (e) { var el = hit(e); if (el && el._item && !String(window.getSelection())) o.open(el._item); });
    content.addEventListener('keydown', function (e) { var el = hit(e); if (el && el === e.target && e.key === 'Enter') { e.preventDefault(); o.open(el._item); } });
    var sw = q('.bar > .select-switch', content);
    sw.addEventListener('switch-change', function (e) { mode = e.detail.value; keep(KEY, mode); draw(); });
    qa('.select-switch-option', sw).forEach(function (k) { if (k.dataset.value === mode && window.selectSwitchChoose) window.selectSwitchChoose(k); });
    empty(); show(masonry, mode === 'cards'); show(list, mode === 'list');
    return { draw: draw, fillUp: fillUp, order: function () { return now; }, clear: function () { field.value = ''; } };
  }
  /* A picture or a film's first frame is read when its place comes near: the originals are large. */
  var eye = 'IntersectionObserver' in window ? new IntersectionObserver(function (seen) {
    seen.forEach(function (s) { if (s.isIntersecting) { eye.unobserve(s.target); reveal(s.target); } });
  }, { rootMargin: '400px' }) : null;
  function reveal(el) {
    if (el.dataset.film) {
      var v = document.createElement('video'); v.muted = true; v.playsInline = true; v.preload = 'metadata'; v.src = el.dataset.film + '#t=0.5'; v.tabIndex = -1; el.insertBefore(v, el.firstChild);
    } else { el.style.backgroundImage = 'url("' + el.dataset.picture + '")'; el.style.backgroundSize = 'cover'; el.style.backgroundPosition = 'center'; el.style.backgroundRepeat = 'no-repeat'; }
  }
  function pictures(box) { qa('[data-picture]:not([data-seen]), [data-film]:not([data-seen])', box).forEach(function (el) { el.dataset.seen = '1'; if (eye) eye.observe(el); else reveal(el); }); }

  /* ---- files ---- */
  var CHIP = { images: 'img', videos: 'vid', audio: 'aud', texts: 'txt', documents: 'doc' };
  // folder: what stands in it; deep: one folder per piece, of which its finished file counts
  var STORES = [
    { name: 'ComfyUI', at: ['/comfyui/wip/', '/comfyui/wip/video/', '/comfyui/wip/audio/', '/comfyui/wip/music/'] },
    { name: 'Uploads', at: ['/tool-assets/uploads/'] }, { name: 'Speech', at: ['/tool-assets/tts/'] }, { name: 'Music', at: ['/tool-assets/music/'] }, { name: 'Stock', at: ['/script-bot-assets/stock/'] },
    { name: 'Gifer', deep: '/tool-assets/gifer/', takes: /\.gif$/i }, { name: 'Clipper', deep: '/tool-assets/clipper/', takes: /\.mp4$/i }, { name: 'Typer', deep: '/tool-assets/typer/', takes: /\.png$/i }
  ];
  var DELETABLE = /^\/(comfyui\/wip|tool-assets\/(gifer|clipper|typer|tts|uploads))\//;   // what the pilot lets go (proxy.py)
  var files = kept('library_files') || [], filesReady = false, kind = '', source = '', order = 'new';
  var kindOf = A.kindOf;
  function listed(store, at, takes) {
    return getJson(WEB + at).then(function (rows) {
      return rows.filter(function (f) { return f.type === 'file' && kindOf(f.name) && (!takes || takes.test(f.name)); }).map(function (f) {
        return { name: f.name, path: at + encodeURIComponent(f.name), url: WEB + at + encodeURIComponent(f.name), kind: kindOf(f.name), store: store, time: Date.parse(f.mtime) || 0, size: f.size || 0 };
      });
    });
  }
  function quiet(p) { return p.catch(function () { return []; }); }   // a folder that is not there holds nothing
  function flat(lists) { return [].concat.apply([], lists); }
  function readFiles() {
    return Promise.all(STORES.map(function (s) {
      if (s.at) return Promise.all(s.at.map(function (at) { return quiet(listed(s.name, at)); })).then(flat);
      return quiet(getJson(WEB + s.deep).then(function (dirs) {
        return Promise.all(dirs.filter(function (d) { return d.type === 'directory' && d.name.indexOf('x_') !== 0; }).map(function (d) {
          return quiet(listed(s.name, s.deep + encodeURIComponent(d.name.replace(/\/$/, '')) + '/', s.takes)).then(function (l) { return l.slice(0, 1); });
        })).then(flat);
      }));
    })).then(function (all) { files = flat(all); filesReady = true; keep('library_files', files); });
  }
  var label = A.title;   // the title a person gave, else the machine's name
  function face(place, f) {   // the picture's place in a card or a row; what has none shows its kind, large
    place.removeAttribute('style');
    if (f.kind === 'img') place.dataset.picture = f.path; else if (f.kind === 'vid') place.dataset.film = f.path;
    else {
      var ns = 'http://www.w3.org/2000/svg', svg = document.createElementNS(ns, 'svg'), use = document.createElementNS(ns, 'use');
      use.setAttribute('href', 'icons/icons.svg#type-' + f.kind); svg.setAttribute('class', 'ico kind'); svg.setAttribute('aria-hidden', 'true'); svg.appendChild(use); place.insertBefore(svg, place.firstChild);
    }
  }
  var filesShelf = shelf(view.files, {
    name: 'files',
    card: function (el, f) { set(el, '.title', label(f)); set(el, '.meta', [day(f.time), f.store].filter(Boolean).join(' · ')); wear(q('.static-badge-icon', el), f.kind); face(q('.media', el), f); el.title = f.name; return el; },
    row: function (el, f) { set(el, ':scope > .title', label(f)); set(el, ':scope > .text', [f.store, size(f.size)].filter(Boolean).join(' · ')); set(el, ':scope > .meta', when(f.time)); wear(q('.static-badge-icon', el), f.kind); face(q('.static-thumb', el), f); return el; },
    open: function (f) { go('#file=' + f.path); },
    items: function (ws) {
      var hits = files.filter(function (f) { return (!kind || f.kind === kind) && (!source || f.store === source) && ws.every(function (w) { return fold(f.name + ' ' + f.store + ' ' + label(f)).indexOf(w) >= 0; }); });
      var by = { 'new': function (a, b) { return b.time - a.time; }, old: function (a, b) { return a.time - b.time; }, name: function (a, b) { return label(a).localeCompare(label(b), undefined, { numeric: true, sensitivity: 'base' }); }, size: function (a, b) { return b.size - a.size; } }[order];
      return hits.sort(by);
    },
    says: function (n, typed) { return n ? '' : !filesReady ? 'Loading …' : typed ? 'No file matches “' + typed + '”.' : files.length ? 'No file fits this choice.' : 'No files yet.'; }
  });
  var downs = qa('.bar > .select-pulldown', view.files);
  var sources = pulldown(downs[0], 'Source', [['', 'All sources']], function (v) { source = v; filesShelf.draw(); });
  pulldown(downs[1], 'Order', [['new', 'Newest first'], ['old', 'Oldest first'], ['name', 'Name A to Z'], ['size', 'Largest first']], function (v) { order = v; filesShelf.draw(); });
  var chips = qa('.select-chip', view.files);
  function chipKind(c) { return CHIP[c.textContent.trim().toLowerCase()] || ''; }
  q('.select-chip-row', view.files).addEventListener('click', function (e) {   // one kind at a time; pressing the lit one again shows all
    var chip = e.target.closest('.select-chip'); if (!chip) return;
    e.stopPropagation(); pick(chipKind(chip) === kind ? '' : chipKind(chip)); filesShelf.draw();
  });
  function pick(k) { kind = k; chips.forEach(function (c) { c.setAttribute('aria-pressed', String(chipKind(c) === kind)); }); }
  function showFiles() {
    var have = {}; files.forEach(function (f) { have[f.kind] = have[f.store] = true; });
    chips.forEach(function (c) { var k = chipKind(c); show(c, !k || have[k]); });   // a kind there is nothing of is no choice
    if (kind && !have[kind]) pick(''); if (source && !have[source]) source = '';
    sources.fill([['', 'All sources']].concat(STORES.filter(function (s) { return have[s.name]; }).map(function (s) { return [s.name, s.name]; })), source);
    headMeta(['files', 'file'], files.length || filesReady ? count(files.length, 'file', 'files') : '');
    filesShelf.draw();
  }

  /* ---- one file ---- */
  var one = view.file, detail = q('.asset-detail', one), current = null;
  var glass = A.view(detail, { step: function (by) { var to = next(by); if (to) swap('#file=' + to.path); },
    erase: { can: function (f) { return DELETABLE.test(f.path); }, run: remove } });
  function next(step) { var l = filesShelf.order(), i = l.indexOf(current); return i < 0 ? null : l[i + step] || null; }
  function openFile(path) {
    var f = files.filter(function (x) { return x.path === path; })[0];
    if (!f && !filesReady) return;   // read first; the address is looked at again then
    current = f || null; show(detail, !!f); show(q('.top .static-badge', one), !!f);
    if (!f) { glass.quiet(); set(one, '.top > .meta', 'This file is not here any more.'); view_('file'); return; }
    set(one, '.top .static-badge .label', f.store);
    var l = filesShelf.order(), at = l.indexOf(f); set(one, '.top > .meta', at < 0 ? '' : (at + 1).toLocaleString('en-US') + ' of ' + l.length.toLocaleString('en-US'));
    if (glass.now() !== f || body.dataset.view !== 'file') glass.show(f, { prev: next(-1), next: next(1) });
    view_('file');
  }
  function remove(f) {   // asset-view has asked twice; it says why when this fails
    var after = next(1) || next(-1);
    return fetch(API_BASE + '/api/files/delete', { method: 'DELETE', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ url: WEB + decodeURIComponent(f.path) }) })
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (d) { if (!r.ok || !d.success) throw new Error(d.error || 'HTTP ' + r.status); }); })
      .then(function () { files = files.filter(function (x) { return x !== f; }); keep('library_files', files); showFiles(); swap(after ? '#file=' + after.path : ''); });
  }
  // a title came in: the cards say it, where one scrolled to stays
  document.addEventListener('asset-title', function () { titled = true; if (body.dataset.view === 'files') retitle(); });
  var titled = false;
  function retitle() { titled = false; qa('.masonry .column > *, .list > .list-row', view.files).forEach(function (el) { if (el._item) set(el, '.title', label(el._item)); }); }

  /* ---- upload: the drop zone above the files ---- */
  var zone = q('.input-drop', view.files), said = document.createElement('p'); said.className = 'note typo-small'; said.setAttribute('role', 'status');
  zone.parentNode.insertBefore(said, zone.nextSibling); show(said, false); show(zone, false);
  zone.dataset.accept = 'image/png,image/jpeg,image/webp,.mp4,.mov,.webm,.mp3,.wav,.m4a,.flac,.ogg';   // what the pilot takes (content.py)
  function report(text) { said.textContent = text; show(said, !!text); }
  function door(open) { show(zone, open); if (!open) report(''); }
  qa('.header > .action > .trigger').forEach(function (b) { b.addEventListener('click', function () {
    var open = body.dataset.view === 'files' && !zone.classList.contains('is-hidden');
    if (body.dataset.view !== 'files') go(''); door(!open); if (!open) { view.files.scrollTop = 0; zone.focus(); }
  }); });
  document.addEventListener('dragenter', function (e) {
    if (e.dataTransfer && Array.prototype.indexOf.call(e.dataTransfer.types, 'Files') >= 0 && body.dataset.view === 'files' && zone.classList.contains('is-hidden')) { door(true); view.files.scrollTop = 0; }
  });
  zone.addEventListener('drop-refused', function (e) { report(e.detail.files.map(function (f) { return f.name; }).join(', ') + ': the store takes pictures, films and sound only.'); });
  zone.addEventListener('drop-files', function (e) {
    var list = e.detail.files, wrong = [], done = 0;
    list.reduce(function (before, f, i) {   // one after the other, so a refused one names itself
      return before.then(function () {
        report('Uploading ' + f.name + ' (' + (i + 1) + ' of ' + list.length + ') …'); var form = new FormData(); form.append('file', f, f.name);
        return fetch(API_BASE + '/upload/source', { method: 'POST', body: form }).then(function (r) { return r.json().catch(function () { return {}; }).then(function (d) { if (!r.ok || !d.success) throw new Error(d.error || 'HTTP ' + r.status); done++; }); }).catch(function (err) { wrong.push(f.name + ': ' + err.message); });
      });
    }, Promise.resolve()).then(readFiles).then(function () {
      if (window.inputDropClear) window.inputDropClear(zone);
      if (done) { pick(''); source = 'Uploads'; filesShelf.clear(); } showFiles();
      report((done ? count(done, 'file', 'files') + ' uploaded.' : '') + (wrong.length ? ' ' + wrong.join(' · ') : ''));
    });
  });

  /* ---- wiki ---- */
  /* key: how a link names it ([[atlas/baserow]]) and what stands in the address; tab, word: what is drawn.
   * mark: what its numbers begin with. A number stands in the page itself and never moves: in an ADR's title,
   * as `number:` in an atlas page's head, as <!-- number: 012 --> under the name of a glossary or command entry. */
  var SHELVES = [
    { key: 'atlas', tab: 'atlas', word: 'Atlas', mark: 'ATLAS', dir: 'atlas/', skip: /^(readme|coverage)\.md$/i },
    { key: 'adr', tab: 'decisions', word: 'Decision', dir: 'adrs/' },
    { key: 'glossar', tab: 'glossary', word: 'Glossary', mark: 'GLOSSARY', file: 'glossar.md' },
    { key: 'bash', tab: 'commands', word: 'Command', mark: 'COMMAND', file: 'bash.md' },
    { key: 'owasp', tab: 'security', word: 'Security', dir: 'owasp-top10-2025/', skip: /^readme\.md$/i }
  ];
  var pages = [], wikiAsked = null, wikiReady = false, tab = 'all', wikiOrder = 'name';
  function front(text) { var m = /^---\s*\n([\s\S]*?)\n---\s*\n?/.exec(text), d = {}; if (!m) return { d: d, text: text }; m[1].split('\n').forEach(function (l) { var p = /^(\w+):\s*(.*)$/.exec(l); if (p) d[p[1]] = p[2].replace(/^["']|["']$/g, ''); }); return { d: d, text: text.slice(m[0].length) }; }
  function bare(md) {   // Markdown as plain words, for the card's text and the search
    return md.replace(/```[\s\S]*?```/g, ' ').replace(/!\[[^\]]*\]\([^)]*\)(\{[^}]*\})?/g, ' ').replace(/\[\[(?:[^\]|]*\|)?([^\]]*)\]\]/g, function (_, t) { return t.split('/').pop(); })
      .replace(/\[([^\]]*)\]\([^)]*\)/g, '$1').replace(/<[^>]+>/g, ' ').replace(/^\s*(#{1,6}|>|[-*+]|\d+\.)\s+/gm, '').replace(/^\|.*$/gm, ' ').replace(/[*_`]/g, '').replace(/\s+/g, ' ').trim();
  }
  function lead(md) {   // the first paragraph that says something
    var part = md.split(/\n\s*\n/).filter(function (p) { p = p.trim(); return p && !/^(#|\||```|!\[|<|---)/.test(p); })[0] || ''; return bare(part).slice(0, 260);
  }
  function page(shelf_, id, title, md, d) {
    var num = /^(ADR-\d+|A\d+:\d+)[:\s]+(?=\S)/i.exec(title);   // the number is no part of the name; on a card it would take the name's room
    var code = num ? num[1] : shelf_.mark && /^\d+$/.test(d.number || '') ? shelf_.mark + '-' + d.number.padStart(3, '0') : '';
    return { code: code, name: '', shelf: shelf_, id: shelf_.key + '/' + id, title: title.replace(/!\[[^\]]*\]\([^)]*\)(\{[^}]*\})?/g, '').replace(/`/g, '').trim(), md: md, time: Date.parse(d.last_updated || d.date || '') || 0, text: lead(md), hay: fold([title, id, code].join(' ')), full: fold(bare(md)) };
  }
  function named(p) { p.name = p.title.indexOf(p.code) === 0 && p.code ? p.title.slice(p.code.length).replace(/^[:\s]+/, '') : p.title; }
  function sections(text) {   // glossary and commands: one file, an entry is a block between two `---` lines, its first "## " the name
    return text.split(/^---\s*$/m).map(function (block) { var m = /^##\s+(.+?)\s*$/m.exec(block); var no = /<!--\s*number:\s*(\d+)/.exec(block); return m && { name: m[1], number: no ? no[1] : '', md: block.slice(m.index + m[0].length).replace(/<!--[\s\S]*?-->/g, '').trim() }; }).filter(Boolean);
  }
  function readWiki() {
    if (wikiAsked) return wikiAsked;
    wikiAsked = Promise.all(SHELVES.map(function (s) {
      if (s.file) return quiet(getText(WEB + '/wiki/' + s.file).then(function (t) { return sections(front(t).text).map(function (e) { return page(s, e.name, e.name, e.md, { number: e.number }); }); }));
      return quiet(getJson(WEB + '/wiki/' + s.dir).then(function (rows) {
        return Promise.all(rows.filter(function (f) { return /\.md$/i.test(f.name) && !(s.skip && s.skip.test(f.name)); }).map(function (f) {
          return quiet(getText(WEB + '/wiki/' + s.dir + encodeURIComponent(f.name)).then(function (t) {
            var p = front(t), h = /^#\s+(.+?)\s*$/m.exec(p.text), id = f.name.replace(/\.md$/i, '');
            var out = page(s, id, h ? h[1] : id, h ? p.text.replace(h[0], '') : p.text, p.d); out.base = WEB + '/wiki/' + s.dir; if (!out.time) out.time = Date.parse(f.mtime) || 0; return [out];
          }));
        })).then(flat);
      }));
    })).then(function (all) { pages = flat(all); pages.forEach(named); wikiReady = true; });
    return wikiAsked;
  }
  function tag(el, p) { set(el, '.static-badge .label', p.code || p.shelf.word); }   // which one it is says more than which kind
  var wikiShelf = shelf(view.wiki, {
    name: 'wiki',
    card: function (el, p) { set(el, ':scope > .header > .title', p.name); tag(el, p); set(el, ':scope > .text', p.text); var sub = p.time ? 'Updated ' + day(p.time) : '', m = set(el, ':scope > .meta', sub); show(m, !!sub); return el; },
    row: function (el, p) { set(el, ':scope > .title', p.name); tag(el, p); set(el, ':scope > .text', p.text); set(el, ':scope > .meta', day(p.time)); return el; },
    open: function (p) { go('#wiki=' + encodeURIComponent(p.id)); },
    items: function (ws) {
      var name = function (a, b) { return a.name.localeCompare(b.name, undefined, { numeric: true, sensitivity: 'base' }); };
      var by = wikiOrder === 'new' ? function (a, b) { return b.time - a.time || name(a, b); } : name;
      var inName = function (p) { return ws.every(function (w) { return p.hay.indexOf(w) >= 0; }) ? 0 : 1; };   // what is called so stands before what mentions it
      return pages.filter(function (p) { return (tab === 'all' || p.shelf.tab === tab) && ws.every(function (w) { return p.hay.indexOf(w) >= 0 || p.full.indexOf(w) >= 0; }); })
        .sort(function (a, b) { return (ws.length ? inName(a) - inName(b) : 0) || by(a, b); });
    },
    says: function (n, typed) { return n ? '' : !wikiReady ? 'Loading …' : typed ? 'No page speaks of “' + typed + '”.' : 'Nothing here yet.'; }
  });
  pulldown(q('.bar > .select-pulldown', view.wiki), 'Order', [['name', 'Name A to Z'], ['new', 'Last updated']], function (v) { wikiOrder = v; wikiShelf.draw(); });
  view.wiki.addEventListener('tab-change', function (e) { tab = e.detail.value; wikiShelf.draw(); if (body.dataset.view === 'wiki') { window.pageFade(q('.masonry', view.wiki)); window.pageFade(q('.board > .list', view.wiki)); } });
  function showWiki() { headMeta(['wiki', 'article'], wikiReady ? count(pages.length, 'page', 'pages') : ''); wikiShelf.draw(); }

  /* ---- an article ---- */
  var art = q('.article', view.article), aside = q('.aside', view.article);
  var T = { h2: q('.h2', art).cloneNode(true), h3: q('.h3', art).cloneNode(true), link: q('.nav-text', aside).cloneNode(true), figure: q('.figure', art).cloneNode(true) };
  var toc = q('.label.typo-label', aside), related = q('.related', aside);
  function find(target) {   // [[atlas/x]], [[adr/001-x]], [[bash/x]], [[glossar/x]] or a bare word: the glossary's
    var at = target.indexOf('/'), key = at < 0 ? 'glossar' : target.slice(0, at).toLowerCase(), id = at < 0 ? target : target.slice(at + 1);
    var want = fold(key + '/' + id); return pages.filter(function (p) { return fold(p.id) === want; })[0];
  }
  function link(words_, href) { var a = T.link.cloneNode(true); set(a, '.label', words_); a.setAttribute('href', href); return a; }
  function here(hash) { return location.pathname + location.search + hash; }   // <base href="../"> would send a bare # elsewhere
  function openArticle(id) {
    if (!wikiReady) return;
    var p = pages.filter(function (x) { return x.id === id; })[0];
    [art, aside].forEach(function (b) { b.textContent = ''; });
    var title = document.createElement('h1'); title.className = 'title typo-h1'; title.textContent = p ? p.name : 'This page does not exist'; art.appendChild(title);
    var top = q('.top', view.article); show(q('.static-badge', top), !!p);
    if (!p) { set(top, '.meta', id); view_('article'); return; }
    tag(top, p); set(top, '.meta', [p.time ? 'Updated ' + day(p.time) : '', Math.max(1, Math.round(p.md.split(/\s+/).length / 200)) + ' min to read'].filter(Boolean).join(' · '));
    var links = [], md = p.md.replace(/\{:\s[^}]*\}/g, '').replace(/\[\[([^\]|]+)(?:\|([^\]]+))?\]\]/g, function (_, t, w) {
      var to = find(t.trim()), text = (w || (to ? to.title : t)).trim().replace(/[[\]]/g, '');
      if (!to) return text; if (to !== p && links.indexOf(to) < 0) links.push(to); return '[' + text + '](#wiki=' + encodeURIComponent(to.id).replace(/[()]/g, escape) + ')';
    });
    var raw = document.createElement('template'); raw.innerHTML = window.marked ? window.marked.parse(md) : ''; var src = raw.content; A.harmless(src);
    var box = null, heads = [];
    function prose() { if (!box) { var el = A.prose(); box = q('.text', el); art.appendChild(el); } return box; }
    Array.prototype.slice.call(src.childNodes).forEach(function (n) {
      if (n.nodeType === 3 && !n.textContent.trim()) return;
      var h = /^H([1-3])$/.exec(n.nodeName);
      if (h) {
        var big = +h[1] < 3, el = document.createElement(big ? 'h2' : 'h3'); el.className = (big ? T.h2 : T.h3).className; el.innerHTML = n.innerHTML.replace(/\.\s*$/, ''); el.id = 'part-' + heads.length; el.tabIndex = -1; qa('img', el).forEach(function (i) { i.remove(); });
        if (!el.textContent.trim()) return; heads.push({ el: el, big: big }); art.appendChild(el); box = null; return;
      }
      var pics = n.nodeType === 1 ? (n.nodeName === 'IMG' ? [n] : qa('img', n)) : [];
      pics.forEach(function (i) { i.remove(); });
      if (n.nodeType !== 1 || n.textContent.trim() || !pics.length) prose().appendChild(n);
      var by = (box && box.lastElementChild) || art.lastElementChild; if (pics.length) box = null;
      pics.forEach(function (i) { figure(p, i, by); });
    });
    qa('.chat-answer .text', art).forEach(function (t) {
      A.dress(t);
    });
    qa('a[href]', art).forEach(function (a) {
      var to = a.getAttribute('href');
      if (/^#wiki=/.test(to)) a.setAttribute('href', here(to));
      else if (/^https?:/i.test(to)) { a.target = '_blank'; a.rel = 'noopener'; }
      else if (/^#/.test(to) || !p.base) a.removeAttribute('href');
      else { var file = to.split('#')[0].split('/').pop().replace(/\.md$/i, ''), hit = pages.filter(function (x) { return x.id === p.shelf.key + '/' + decodeURIComponent(file); })[0]; if (hit) a.setAttribute('href', here('#wiki=' + encodeURIComponent(hit.id))); else a.removeAttribute('href'); }
    });
    window.dressLinks(art);   // now that every address is the one it leads to
    var parts = heads.filter(function (h) { return h.big; }); if (parts.length < 2) parts = heads;
    if (parts.length > 1) { aside.appendChild(toc); parts.forEach(function (h) { var a = link(h.el.textContent, here(location.hash)); a.addEventListener('click', function (e) { e.preventDefault(); h.el.scrollIntoView({ block: 'start', behavior: 'smooth' }); h.el.focus({ preventScroll: true }); }); aside.appendChild(a); }); }
    if (links.length) { aside.appendChild(related); links.slice(0, 8).forEach(function (to) { aside.appendChild(link(to.title, here('#wiki=' + encodeURIComponent(to.id)))); }); }
    if (body.dataset.view === 'article') window.pageFade(art.parentNode);   // from one article to the next
    view_('article'); view.article.scrollTop = 0; place();
  }
  function figure(p, i, by) {   // a picture stands under the paragraph that speaks of it, or beside it where there is room
    var f = T.figure.cloneNode(true), pic = q('.picture', f), img = new Image(), alt = i.getAttribute('alt') || '';
    img.alt = alt; pic.textContent = ''; pic.appendChild(img); show(set(f, '.caption', alt), !!alt && alt.toLowerCase() !== 'icon');
    img.onload = place; img.onerror = function () { f.remove(); place(); };   // a picture that is not there leaves no hole
    img.onclick = function () { window.open(img.src, '_blank', 'noopener'); };
    f._by = by; art.appendChild(f); try { img.src = new URL(i.getAttribute('src'), p.base || WEB + '/wiki/').href; } catch (e) { f.remove(); }
  }
  function place() {   // beside: right of the contents, as high as its paragraph, below the picture before it
    var figs = qa('.figure', art), cols = art.parentNode, room = cols.clientWidth - (aside.offsetLeft - cols.offsetLeft) - aside.offsetWidth - 40, under = 0;
    var beside = room >= 220 && getComputedStyle(cols).flexDirection !== 'column'; figs.forEach(function (f) { f.classList.toggle('is-beside', beside); f.style.top = f.style.left = f.style.width = ''; });
    if (beside) figs.forEach(function (f) {
      var top = Math.max(under, f._by.getBoundingClientRect().top - art.getBoundingClientRect().top);
      f.style.left = art.offsetWidth + 40 + aside.offsetWidth + 40 + 'px'; f.style.width = Math.min(room, 420) + 'px'; f.style.top = top + 'px'; under = top + f.offsetHeight + 16;
    });
  }
  window.addEventListener('resize', function () { if (body.dataset.view === 'article') place(); });

  /* ---- which view, and the address ---- */
  function view_(v) {
    body.dataset.view = v; var side = v === 'wiki' || v === 'article' ? 'wiki' : 'files';
    qa('.header > .switch .select-switch-option').forEach(function (k) { if (k.dataset.value === side && window.selectSwitchChoose) window.selectSwitchChoose(k); });
    if (v !== 'file') glass.leave();
    if (window.viewTabsPlace) window.viewTabsPlace(false);
    if (v === 'files' && titled) retitle();
    if (v === 'files' || v === 'wiki') { var m = q('.masonry', view[v]); if (window.masonryLayout && !m.classList.contains('is-hidden')) window.masonryLayout(m); (v === 'files' ? filesShelf : wikiShelf).fillUp(); }
  }
  var steps = 0;   // how many of the browser's steps back are ours
  function go(hash) { if ((location.hash || '') === hash) { route(); return; } steps++; history.pushState({ steps: steps }, '', here(hash)); route(); }
  function swap(hash) { history.replaceState({ steps: steps }, '', here(hash)); route(); }
  function route() {
    var h = location.hash || '', m = /^#(wiki|file)=(.+)$/.exec(h);
    if (m && m[1] === 'file') { openFile(m[2]); if (!current && !filesReady) view_('files'); return; }
    if (m || h === '#wiki') { readWiki().then(function () { if ((location.hash || '') !== h) return; if (!wikiDrawn) { wikiDrawn = true; showWiki(); } if (m) { var id = m[2]; try { id = decodeURIComponent(id); } catch (e) { /* as it stands */ } openArticle(id); } }); if (!m) view_('wiki'); return; }
    view_('files');
  }
  var wikiDrawn = false;
  function back() { if (steps > 0) history.back(); else swap(body.dataset.view === 'article' ? '#wiki' : ''); }
  window.addEventListener('popstate', function (e) { steps = (e.state && e.state.steps) || 0; route(); });
  qa('.header > .switch .select-switch').forEach(function (sw) { sw.addEventListener('switch-change', function (e) { go(e.detail.value === 'wiki' ? '#wiki' : ''); }); });
  // the lit key again leads home: everything there, nothing searched for
  document.addEventListener('click', function (e) {
    var k = e.target.closest && e.target.closest('.header > .switch .select-switch-option[aria-checked="true"]'); if (!k) return;
    if (k.dataset.value === 'wiki') {
      wikiShelf.clear(); tab = 'all'; var all = q('.view-tab[data-value="all"]', view.wiki); if (all && all.getAttribute('aria-selected') !== 'true') all.click(); else if (wikiDrawn) wikiShelf.draw();
      go('#wiki');
    } else { filesShelf.clear(); pick(''); source = ''; showFiles(); go(''); }
  }, true);
  view.article.addEventListener('click', function (e) { var a = e.target.closest('a[href*="#wiki="]'); if (a && !e.ctrlKey && !e.metaKey && !e.shiftKey && a.getAttribute('href') !== here(location.hash)) { e.preventDefault(); go('#' + a.getAttribute('href').split('#')[1]); } });
  [view.article, view.file].forEach(function (v) { var b = button(q('.top', v), 'back'); if (b) b.addEventListener('click', back); });
  document.addEventListener('keydown', function (e) {
    if (e.target.closest && e.target.closest('input, textarea, video, audio, [role=listbox], .select-switch')) return;
    var v = body.dataset.view; if (v !== 'file' && v !== 'article') return;
    if (e.key === 'Escape') back();
    if (v === 'file' && (e.key === 'ArrowLeft' || e.key === 'ArrowRight')) { var to = next(e.key === 'ArrowLeft' ? -1 : 1); if (to) { e.preventDefault(); swap('#file=' + to.path); } }
  });

  headMeta(['files', 'file'], ''); headMeta(['wiki', 'article'], '');
  if (files.length) showFiles(); else filesShelf.draw();
  route();
  A.readTitles();
  readFiles().then(function () { showFiles(); if (/^#file=/.test(location.hash)) route(); });
})();
