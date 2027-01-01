/* Base behaviour the primitives stand on. Infrastructure, not design.
 *
 * Hover after a click: once an element has been activated, its hover look is
 * suppressed until the pointer leaves it and comes back. Otherwise a toggle
 * that nudges its knob on hover nudges it right back after the switch, and a
 * button sits in its hover look while the user is just resting on it. The
 * compiled CSS writes hover rules as `:hover:not(.is-settled)`.
 */
(function () {
  function root(el) { return el.closest('.prim-reset, [class*="toggle"], [class*="select"], [class*="input"]'); }
  document.addEventListener('click', function (e) {
    var el = root(e.target); if (el) el.classList.add('is-settled');
  }, true);
  document.addEventListener('pointerleave', function (e) {
    var el = e.target.classList && e.target.classList.contains('is-settled') ? e.target : null;
    if (el) el.classList.remove('is-settled');
  }, true);
})();

/* select-pulldown: a field button and a listbox. The compiled CSS styles
 * .is-open / .is-filled on the root and .is-focus / .is-selected on options;
 * this script only moves those classes and the aria state. A choice dispatches
 * "pulldown-change" ({value, option}; value: the option's data-value, else its text).
 * window.selectPulldownSet(root, option) shows a choice from outside, without the event;
 * without an option the field is empty again and shows `text` (its placeholder). */
(function () {
  var ROOT = ':is(.select-pulldown, .select-pulldown-icon)';   // select-pulldown-icon: the narrow one, a mark above the value
  function closeAll(except) {
    document.querySelectorAll(ROOT + '.is-open').forEach(function (el) {
      if (el !== except) { el.classList.remove('is-open'); el.querySelector('.field').setAttribute('aria-expanded', 'false'); }
    });
  }
  function mark(root, opt, text) {
    root.querySelectorAll('.option').forEach(function (o) { o.classList.remove('is-selected', 'is-focus'); o.setAttribute('aria-selected', 'false'); });
    if (opt) { opt.classList.add('is-selected'); opt.setAttribute('aria-selected', 'true'); }
    if (opt || text != null) root.querySelector('.value').textContent = opt ? opt.textContent : text;
    root.classList.toggle('is-filled', !!opt);
  }
  function choose(root, opt) {
    var was = root.querySelector('.option.is-selected');
    mark(root, opt);
    closeAll(); root.querySelector('.field').focus();
    if (was !== opt) root.dispatchEvent(new CustomEvent('pulldown-change', { bubbles: true, detail: { value: opt.dataset.value != null ? opt.dataset.value : opt.textContent, option: opt } }));
  }
  window.selectPulldownSet = mark;
  function focusOpt(root, dir) {
    var opts = Array.prototype.filter.call(root.querySelectorAll('.option'), function (o) { return !o.classList.contains('is-disabled'); });
    var i = opts.findIndex(function (o) { return o.classList.contains('is-focus'); });
    opts.forEach(function (o) { o.classList.remove('is-focus'); });
    i = i < 0 ? (dir > 0 ? 0 : opts.length - 1) : Math.max(0, Math.min(opts.length - 1, i + dir));
    if (opts[i]) opts[i].classList.add('is-focus');
  }
  document.addEventListener('click', function (e) {
    var opt = e.target.closest(ROOT + ' .option');
    if (opt && !opt.classList.contains('is-disabled')) { choose(opt.closest(ROOT), opt); return; }
    var field = e.target.closest(ROOT + ' .field');
    if (field && !field.disabled) {
      var root = field.closest(ROOT); var open = !root.classList.contains('is-open');
      closeAll(root); root.classList.toggle('is-open', open); field.setAttribute('aria-expanded', String(open));
      return;
    }
    closeAll();
  });
  document.addEventListener('keydown', function (e) {
    var root = e.target.closest && e.target.closest(ROOT); if (!root) return;
    var open = root.classList.contains('is-open');
    if (e.key === 'Escape' && open) { closeAll(); e.preventDefault(); }
    else if ((e.key === 'ArrowDown' || e.key === 'ArrowUp') && open) { focusOpt(root, e.key === 'ArrowDown' ? 1 : -1); e.preventDefault(); }
    else if ((e.key === 'ArrowDown' || e.key === ' ') && !open) { root.querySelector('.field').click(); e.preventDefault(); }
    else if (e.key === 'Enter' && open) { var f = root.querySelector('.option.is-focus'); if (f) choose(root, f); e.preventDefault(); }
  });
})();

/* select-chip: a pressed button that remembers its state. The compiled CSS styles
 * [aria-pressed=true]; this only flips the attribute. A removable chip does not
 * toggle - its remove icon is the action, and what happens then belongs to the place
 * that shows it (it dispatches "chip-remove" on the chip). */
(function () {
  document.addEventListener('click', function (e) {
    var chip = e.target.closest('.select-chip'); if (!chip || chip.disabled) return;
    if (chip.classList.contains('select-chip--removable')) {
      if (e.target.closest('.remove')) chip.dispatchEvent(new CustomEvent('chip-remove', { bubbles: true }));
      return;
    }
    chip.setAttribute('aria-pressed', chip.getAttribute('aria-pressed') === 'true' ? 'false' : 'true');
  });
})();

/* input-drop: the field that takes files. A click, Enter or Space opens the file dialog;
 * a file dragged over it shows .is-active; a drop or a choice dispatches "drop-files"
 * ({files}: the ones that came with this drop) on the root. data-accept on the root narrows
 * the dialog (as <input accept>: MIME types, `image/*`, `.ext`) and is held to on a drop
 * as well - a dragged file goes past the dialog; what it does not name is not taken, and
 * "drop-refused" ({files}) says which. It takes as many files as it is given, and what comes
 * later joins what is there; with data-single on the root it holds one file, and the next
 * one takes its place. What was taken shows as .static-thumb elements in the order they
 * came, before .main - the plus stays behind the last one - and the root gets .is-filled
 * (the compiled CSS then hides the label). A file that is no picture gets the thumb of its
 * kind, static-thumb--icon with the kind's icon (KINDS below: one line per kind that has
 * an icon in the sprite); a kind without one gets an empty thumb. inputDropClear(root)
 * empties it again.
 * An entry carried out of the bucket (sidebar-bucket below; it travels as
 * "application/x-bucket-item") is taken like a file: held to data-accept by the name of its file, shown
 * as a thumb, and said with "drop-item" ({item}) instead of "drop-files" - it is a
 * reference to a file the server has, there is nothing to upload. */
(function () {
  var picker = null, target = null;
  var KINDS = [[/^audio\//, 'aud']];   // MIME type -> icon of static-thumb.default.icon
  function kindOf(file) {
    for (var i = 0; i < KINDS.length; i++) if (KINDS[i][0].test(file.type)) return KINDS[i][1];
    return null;
  }
  function clear(root) {
    root.querySelectorAll(':scope > .static-thumb').forEach(function (t) {
      if (t._url) URL.revokeObjectURL(t._url);
      t.remove();
    });
    root.classList.remove('is-filled');
  }
  function accepts(root, f) {
    var named = (root.dataset.accept || '').split(',').map(function (a) { return a.trim().toLowerCase(); }).filter(Boolean);
    var type = (f.type || '').toLowerCase(), name = (f.name || '').toLowerCase();
    return !named.length || named.some(function (a) {
      if (a.charAt(0) === '.') return name.slice(-a.length) === a;
      return /\/\*$/.test(a) ? type.indexOf(a.slice(0, -1)) === 0 : type === a;
    });
  }
  function take(root, list) {
    var files = Array.prototype.slice.call(list || []);
    var refused = files.filter(function (f) { return !accepts(root, f); });
    if (refused.length) {
      files = files.filter(function (f) { return accepts(root, f); });
      root.dispatchEvent(new CustomEvent('drop-refused', { bubbles: true, detail: { files: refused } }));
    }
    var single = root.hasAttribute('data-single');
    if (single) files = files.slice(0, 1);
    if (!files.length) return;
    if (single) clear(root);
    var plus = root.querySelector(':scope > .main');
    files.forEach(function (f) {
      var t = document.createElement('span');
      t.className = 'static-thumb'; t.dataset.slot = 'image'; t.dataset.fit = 'contain'; t.title = f.name;
      if (/^image\//.test(f.type)) {
        t._url = URL.createObjectURL(f);
        t.style.cssText = 'background-image:url(' + t._url + ');background-size:contain;background-repeat:no-repeat;background-position:center';
      } else if (kindOf(f)) {
        t.className = 'static-thumb static-thumb--icon';
        t.innerHTML = '<svg class="ico-' + kindOf(f) + ' ico" aria-hidden="true"><use href="icons/icons.svg#' + kindOf(f) + '"/></svg>';
      }
      root.insertBefore(t, plus);
    });
    root.classList.add('is-filled');
    root.dispatchEvent(new CustomEvent('drop-files', { bubbles: true, detail: { files: files } }));
  }
  function open(root) {
    if (root.classList.contains('is-disabled') || root.getAttribute('aria-disabled') === 'true') return;
    if (!picker) {
      picker = document.createElement('input');
      picker.type = 'file'; picker.hidden = true;
      picker.addEventListener('change', function () { if (target) take(target, picker.files); picker.value = ''; });
      document.body.appendChild(picker);
    }
    target = root;
    picker.accept = root.dataset.accept || '';
    picker.multiple = !root.hasAttribute('data-single');
    picker.click();
  }
  function zone(e) { return e.target.closest ? e.target.closest('.input-drop') : null; }
  var ITEM = 'application/x-bucket-item';
  function carries(e, kind) { return e.dataTransfer && Array.prototype.indexOf.call(e.dataTransfer.types || [], kind) >= 0; }
  function carriesFiles(e) { return carries(e, 'Files') || carries(e, ITEM); }
  // the file an entry stands for: its label is only what is shown and often has no ending
  function fileOf(item) {
    var named = [item.ref, item.url, item.label].map(function (at) { return String(at || '').split(/[?#]/)[0].split('/').pop(); });
    return named.filter(function (n) { return /\.[a-z0-9]+$/i.test(n); })[0] || '';
  }
  function takeItem(root, item) {
    var name = item.label || String(item.url || '').split('/').pop();
    if (!accepts(root, { name: fileOf(item), type: '' })) {
      root.dispatchEvent(new CustomEvent('drop-refused', { bubbles: true, detail: { files: [{ name: name }] } }));
      return;
    }
    if (root.hasAttribute('data-single')) clear(root);
    var t = document.createElement('span'), picture = item.thumb || (item.type !== 'video' ? item.url : '');
    t.className = 'static-thumb'; t.dataset.slot = 'image'; t.dataset.fit = 'contain'; t.title = name;
    if (picture) t.style.cssText = 'background-image:url("' + String(picture).replace(/"/g, '%22') + '");background-size:contain;background-repeat:no-repeat;background-position:center';
    root.insertBefore(t, root.querySelector(':scope > .main'));
    root.classList.add('is-filled');
    root.dispatchEvent(new CustomEvent('drop-item', { bubbles: true, detail: { item: item } }));
  }
  document.addEventListener('click', function (e) { var root = zone(e); if (root) open(root); });
  document.addEventListener('keydown', function (e) {
    if ((e.key === 'Enter' || e.key === ' ') && e.target.classList && e.target.classList.contains('input-drop')) { e.preventDefault(); open(e.target); }
  });
  ['dragenter', 'dragover'].forEach(function (type) {
    document.addEventListener(type, function (e) {
      var root = zone(e); if (!root || !carriesFiles(e)) return;
      e.preventDefault();   // without it the browser refuses the drop
      root.classList.add('is-active');
    });
  });
  document.addEventListener('dragleave', function (e) {
    var root = zone(e);
    if (root && !root.contains(e.relatedTarget)) root.classList.remove('is-active');
  });
  document.addEventListener('drop', function (e) {
    var root = zone(e); if (!root || !carriesFiles(e)) return;
    e.preventDefault();
    root.classList.remove('is-active');
    if (carries(e, ITEM)) {
      try { takeItem(root, JSON.parse(e.dataTransfer.getData(ITEM))); } catch (err) { /* not an entry after all */ }
      return;
    }
    take(root, e.dataTransfer.files);
  });
  window.inputDropClear = clear;
})();

/* input-source: a field whose chip says where its value comes from - the step before
 * ("previous"), a named step, what is typed ("custom"), or what a run is asked for ("start"). A click on the chip opens the
 * menu in the chip's place, the chosen entry exactly where the chip stood, the others
 * above and below it in the order of the flow. Typing makes the source "custom", an
 * emptied field falls back to "previous"; typed text is kept while a step is chosen.
 * Arrows and the wheel (only over the open menu) turn the list past the chip's place: the
 * entry standing there is marked, Enter or a click takes it, Esc or a click elsewhere
 * leaves things as they were. The root carries data-source and dispatches
 * "source-change" ({source, label}); who fills the menu is the page.
 * The field is a contenteditable block, not an <input>: its text runs around the chip and
 * it grows with its lines. A text higher than --input-source-cap gets .is-long (the
 * compiled CSS cuts it and shows "SEE ALL"); .is-all is the opened one.
 * Pictures instead of words: the page puts .static-thumb elements into .body > .thumbs,
 * a space between each two (the space is their gap), and sets .is-media on the root
 * (the compiled CSS then hides the text). */
(function () {
  // typed: the field is written in. "start" is a text too, the one a run is asked for when it starts
  var FIXED = { previous: 1, custom: 1, start: 1 }, TYPED = { custom: 1, start: 1 }, turned = 0;
  function parts(root) {
    return { field: root.querySelector(':scope > .body > .input-source-field'), chip: root.querySelector(':scope > .body > .select-chip-step'),
             menu: root.querySelector(':scope > .menu') };
  }
  function entries(root) { return Array.prototype.slice.call(root.querySelectorAll(':scope > .menu > .select-chip-step')); }
  function entry(root, source) { return entries(root).filter(function (o) { return o.dataset.source === source; })[0]; }
  function typable(root) { return !root.hasAttribute('data-no-custom'); }
  function mark(root, o) {
    entries(root).forEach(function (x) { x.classList.toggle('is-hover', x === o); });
  }
  function close(root) { root.classList.remove('is-open'); mark(root, null); }
  function open(root) {
    document.querySelectorAll('.input-source.is-open').forEach(close);
    var p = parts(root), all = entries(root); if (!p.menu || !all.length) return;
    // a field that takes typed text always offers "custom", whoever filled the menu
    if (typable(root) && !entry(root, 'custom')) {
      var c = all[0].cloneNode(true); c.dataset.source = 'custom'; c.textContent = 'custom';
      var prev = entry(root, 'previous'); p.menu.insertBefore(c, prev ? prev.nextSibling : p.menu.firstChild); all = entries(root);
    }
    all.forEach(function (o) { o.setAttribute('aria-pressed', o.dataset.source === root.dataset.source ? 'true' : 'false'); });
    root.classList.add('is-open');
    var sel = entry(root, root.dataset.source) || all[0];
    // opening places the menu, it does not glide there: the glide is for turning the list
    p.menu.style.transition = 'none'; slot(root, sel); void p.menu.offsetHeight; p.menu.style.transition = '';
  }
  // the menu slides so that this entry stands where the chip stood: the chosen one on
  // opening, the marked one while the wheel or the arrows turn the list past that place
  function slot(root, o) {
    var p = parts(root); if (!o || !p.menu || !p.chip) return;
    // measured, not assumed: the chip stands at another height in a field of pictures
    var at = p.chip.getBoundingClientRect().top - root.getBoundingClientRect().top;
    p.menu.style.transform = 'translateY(' + (at - p.menu.offsetTop - o.offsetTop) + 'px)';
  }
  function choose(root, source, label, quiet) {
    var p = parts(root), was = root.dataset.source, step = !FIXED[source];
    if (TYPED[was]) root._typed = p.field.textContent;
    root.dataset.source = source;
    p.chip.dataset.source = source; p.chip.textContent = label;
    root.classList.toggle('is-step', step);
    p.field.setAttribute('contenteditable', step || !typable(root) ? 'false' : 'plaintext-only');
    if (TYPED[source]) { if (!quiet) { p.field.textContent = root._typed || ''; p.field.focus(); } }
    else p.field.textContent = '';
    close(root); measure(root);
    if (was !== source) root.dispatchEvent(new CustomEvent('source-change', { bubbles: true, detail: { source: source, label: label } }));
  }
  function take(root, o) { choose(root, o.dataset.source, o.textContent.trim()); }
  // a page puts a field into the state it remembers (a step that is opened again): the
  // source, the chip's words and what was typed, without the event and without the focus
  window.inputSourceSet = function (root, source, label, text) {
    var p = parts(root); if (!p.field || !p.chip) return;
    root._typed = text || '';
    root.dataset.source = source;
    p.chip.dataset.source = source; p.chip.textContent = label;
    root.classList.toggle('is-step', !FIXED[source]);
    p.field.setAttribute('contenteditable', !FIXED[source] || !typable(root) ? 'false' : 'plaintext-only');
    p.field.textContent = TYPED[source] ? root._typed : '';
    close(root); measure(root);
  };
  function step(root, by) {
    var all = entries(root), at = all.indexOf(root.querySelector(':scope > .menu > .is-hover'));
    if (at < 0) at = all.indexOf(entry(root, root.dataset.source));
    var to = all[Math.max(0, Math.min(all.length - 1, at + by))];
    mark(root, to); slot(root, to);
  }
  // long = the text is higher than the cap; the field itself is never cut, its body is
  function measure(root) {
    var f = root && parts(root).field; if (!f) return;
    var cap = parseFloat(getComputedStyle(root).getPropertyValue('--input-source-cap'));
    var long = !!cap && f.getBoundingClientRect().height > cap + 1;   // the opened field is a run of words: its lines, not a box
    root.classList.toggle('is-long', long);
    if (!long) root.classList.remove('is-all');
  }
  // Opening and cutting glide (motion.input-source.cut on the body's max-height). A height
  // cannot glide to "as high as it is", so both ends are named in px while it runs and the
  // names are taken away when it is done. Either way the class changes first, where the
  // click was: the word that was clicked goes, the last line of the cut text takes or gives
  // the room of "SEE ALL" at once, and only the height glides. (Changing it at the end made
  // that line jump after everything had come to rest.)
  function unfold(root, open) {
    var body = root.querySelector(':scope > .body'), cap = parseFloat(getComputedStyle(root).getPropertyValue('--input-source-cap'));
    var takes = parseFloat(getComputedStyle(body).transitionDuration) * 1000 || 0;
    function done() {
      if (body._unfold !== done) return;
      body._unfold = null; body.style.maxHeight = ''; body.style.overflow = '';
    }
    if (!takes || !cap) { root.classList.toggle('is-all', open); return; }
    body.style.overflow = 'clip';
    if (open) { body.style.maxHeight = cap + 'px'; root.classList.add('is-all'); void body.offsetHeight; body.style.maxHeight = body.scrollHeight + 'px'; }
    else { body.style.maxHeight = body.offsetHeight + 'px'; root.classList.remove('is-all'); void body.offsetHeight; body.style.maxHeight = cap + 'px'; }
    body._unfold = done; setTimeout(done, takes + 40);
  }
  var sizes = window.ResizeObserver && new ResizeObserver(function (es) {
    es.forEach(function (e) { measure(e.target.closest('.input-source')); });
  });
  function watch(scope) {
    if (!sizes || !scope.querySelectorAll) return;
    scope.querySelectorAll('.input-source > .body > .input-source-field').forEach(function (f) {
      if (!f._watched) { f._watched = true; sizes.observe(f); }
    });
  }
  watch(document);
  new MutationObserver(function (ms) {
    ms.forEach(function (m) { Array.prototype.forEach.call(m.addedNodes, function (n) { if (n.nodeType === 1) watch(n.parentNode || n); }); });
  }).observe(document.documentElement, { childList: true, subtree: true });
  document.addEventListener('click', function (e) {
    var root = e.target.closest && e.target.closest('.input-source');
    document.querySelectorAll('.input-source.is-open').forEach(function (r) { if (r !== root) close(r); });
    if (!root) return;
    var o = e.target.closest('.menu > .select-chip-step');
    if (o) { take(root, o); return; }
    if (e.target.closest('.body > .select-chip-step')) { root.classList.contains('is-open') ? close(root) : open(root); return; }
    if (root.classList.contains('is-open')) { close(root); return; }
    if (e.target.closest('.body > .all')) { unfold(root, true); return; }
    if (e.target.closest('.body > .less')) { unfold(root, false); return; }
    // a click into the field of a chosen step: back to typing
    if (e.target.closest('.input-source-field') && root.classList.contains('is-step') && typable(root)) choose(root, 'custom', 'custom');
  });
  document.addEventListener('input', function (e) {
    var f = e.target; if (!f.classList || !f.classList.contains('input-source-field')) return;
    var root = f.closest('.input-source'); if (!root) return;
    if (!f.textContent) f.innerHTML = '';   // a browser leaves a <br> behind; empty must be empty for the placeholder
    if (f.textContent && !TYPED[root.dataset.source]) choose(root, 'custom', 'custom', true);
    // emptied: back to the step above, where the menu offers it (a first step has none: it stays custom)
    else if (!f.textContent && root.dataset.source === 'custom' && entry(root, 'previous')) { root._typed = ''; choose(root, 'previous', 'previous'); }
  });
  document.addEventListener('keydown', function (e) {
    var root = document.querySelector('.input-source.is-open'); if (!root) return;
    if (e.key === 'Escape') { close(root); e.preventDefault(); }
    else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { step(root, e.key === 'ArrowDown' ? 1 : -1); e.preventDefault(); }
    else if (e.key === 'Enter') { var o = root.querySelector(':scope > .menu > .is-hover'); if (o) take(root, o); e.preventDefault(); }
  });
  document.addEventListener('wheel', function (e) {
    var menu = e.target.closest && e.target.closest('.input-source.is-open > .menu'); if (!menu) return;
    e.preventDefault();
    var now = Date.now(); if (now - turned < 90) return;   // one entry per notch; a trackpad sends a stream
    turned = now; step(menu.parentNode, e.deltaY > 0 ? 1 : -1);
  }, { passive: false });
})();

/* screen zones: on a compiled screen (next/<name>.html) the header and the footer float
 * over the one scrolling content box (css/screen.css). The content keeps its first and
 * last line clear of them by padding of the zones' height; the drawing gives the start
 * value (--shell-header-h / --shell-footer-h on <body>), this keeps it true when a zone
 * grows - a composer that gets taller as one types. */
(function () {
  if (!document.body || !document.body.classList.contains('screen') || !('ResizeObserver' in window)) return;
  // A screen with views may hold a zone once per view (flows: a header for each); the one
  // that is shown counts, and showing another one is a change of size like any other.
  function watch(zone, prop) {
    var all = document.querySelectorAll('.page > .main > .row > .body > .' + zone); if (!all.length) return;
    var ro = new ResizeObserver(function () {
      var high = 0;
      all.forEach(function (el) { high = Math.max(high, el.offsetHeight); });
      if (high) document.body.style.setProperty(prop, high + 'px');
    });
    all.forEach(function (el) { ro.observe(el); });
  }
  watch('header', '--shell-header-h'); watch('footer', '--shell-footer-h');
  // the floating icon column: how far from the row's right edge the content must stop
  var row = document.querySelector('.page > .main > .row'), icons = row && row.querySelector(':scope > .iconsright');
  if (icons) {
    var measure = function () {
      // How far the zones stop short of the row's edge: the column of icons and the room beside
      // it. An open panel (bucket, inbox, feedback) lies over the page and moves nothing in it
      // (user 2026-12-28); only the drawers of steps, tools and skills make the page give way.
      if (icons.classList.contains('has-panel-open')) return;
      document.body.style.setProperty('--shell-icons-w', Math.max(0, Math.round(row.getBoundingClientRect().right - icons.getBoundingClientRect().left)) + 'px');
    };
    new ResizeObserver(measure).observe(icons); new ResizeObserver(measure).observe(row); measure();
    // The scrollbar of the content box: the box keeps the bar's room at all times
    // (scrollbar-gutter), so what is read does not jump when the bar comes or goes (user
    // 2026-12-21), and the icon column stands left of that room whether the bar shows or not.
    // At the row's edge while there was none, it moved to and fro on every way from a page
    // that scrolls to one that does not (user 2026-12-28). A screen may hold one content box
    // per view; the one shown counts.
    var boxes = row.querySelectorAll(':scope > .body > .content');
    var bar = function () {
      var room = 0;
      boxes.forEach(function (c) { if (c.offsetWidth) room = Math.max(room, c.offsetWidth - c.clientWidth); });
      document.body.style.setProperty('--scrollbar-w', room + 'px');
      document.body.style.setProperty('--scrollbar-room', room + 'px');
      measure();
    };
    var barWatch = new ResizeObserver(bar);
    boxes.forEach(function (c) { barWatch.observe(c); });
    bar();
  }
})();

/* masonry: a frame named `masonry` holds columns named `column` with cards in them.
 * The drawing gives the column width (a token on the column), the gap (a token on the
 * frame) and the picture; this gives the behaviour Penpot cannot: as many columns as
 * fit the frame's inner width (never fewer than one), fixed width, the group centred by
 * the drawn justify, every card in document order into the shortest column (Pinterest),
 * again after every resize. A page adds a card by appending it to any column or to the
 * frame itself and calling window.masonryLayout(frame); cards keep their width.
 * Where every card goes is worked out first and the page is only touched when that
 * differs from where the cards are: a resize that changes nothing moves nothing (every
 * card used to be put into its column again on each pixel, which flickered). Cards that
 * do change their place glide there (--motion-base); one that is new just stands. */
(function () {
  function px(v) { var n = parseFloat(v); return isNaN(n) ? 0 : n; }
  // The order a card was first seen in, and whether it has stood in an arrangement, are
  // kept here and not on the card: a page fills a frame with copies of one drawn card, and
  // a copy takes every attribute along. With the number on the card all copies had the
  // same one, the order was whatever the last arrangement left, and each pass dealt the
  // cards out anew - the flicker on every pixel of a resize (2026-12-21).
  var seq = 0, order = new WeakMap(), placed = new WeakSet();
  function cards(m) {   // every card, in the order it was first seen (the drawing's, then as pages append)
    var list = Array.prototype.filter.call(m.querySelectorAll(':scope > .column > *, :scope > :not(.column)'), function (e) { return !e.classList.contains('column'); });
    list.forEach(function (e) { if (!order.has(e)) order.set(e, ++seq); });
    return list.sort(function (a, b) { return order.get(a) - order.get(b); });
  }
  function layout(m) {
    var cols = Array.prototype.slice.call(m.querySelectorAll(':scope > .column')); if (!cols.length) return;
    if (!m.clientWidth) return;   // hidden (a view out of sight) measures 0: keep the columns it had
    var cs = getComputedStyle(m), inner = m.clientWidth - px(cs.paddingLeft) - px(cs.paddingRight);
    var gap = px(cs.columnGap) || px(cs.gap) || 0;
    // on a phone one column, as wide as the page: what it measures there is not the drawn
    // width, and remembered it made four slivers of the page (user 2026-12-26)
    var phone = document.documentElement.classList.contains('is-phone');
    var colW = px(m.dataset.columnWidth) || cols[0].getBoundingClientRect().width || 1;
    if (!phone) m.dataset.columnWidth = colW;   // the drawn width, remembered before any column is cloned or removed
    var n = Math.max(1, Math.floor((inner + gap) / (colW + gap)));
    if (phone) n = 1;
    var items = cards(m);
    var rowGap = px(getComputedStyle(cols[0]).rowGap) || 0, heights = [];
    for (var h = 0; h < n; h++) heights.push(0);
    // the plan: per column the cards it holds, top to bottom (a card is as high in one
    // column as in another, the columns are equally wide)
    var plan = heights.map(function () { return []; });
    items.forEach(function (card) {
      var j = 0; for (var i = 1; i < n; i++) { if (heights[i] < heights[j]) j = i; }
      plan[j].push(card);
      heights[j] += card.offsetHeight + rowGap;
    });
    var same = cols.length === n && plan.every(function (list, c) {
      var have = cols[c].children;
      if (have.length !== list.length) return false;
      for (var k = 0; k < list.length; k++) { if (have[k] !== list[k]) return false; }
      return true;
    });
    m.dataset.columns = n;
    if (same) return;
    // where the cards stand now, to let them glide from there; the first arrangement of a
    // frame and a card that was not in it before have no "from"
    var glide = m.dataset.arranged === 'true' && !(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
    var from = glide ? items.map(function (card) { return placed.has(card) ? card.getBoundingClientRect() : null; }) : [];
    // the columns change only now, after the cards were measured where they stand: a card
    // in a column that goes is out of the page for a moment, and measured then it would
    // start its way from the page's corner
    while (cols.length < n) { var c = cols[0].cloneNode(false); m.appendChild(c); cols.push(c); }
    plan.forEach(function (list, c) { list.forEach(function (card) { cols[c].appendChild(card); }); });
    while (cols.length > n) { m.removeChild(cols.pop()); }
    items.forEach(function (card, k) {
      placed.add(card);
      var was = from[k]; if (!was) return;
      var now = card.getBoundingClientRect(), dx = was.left - now.left, dy = was.top - now.top;
      if (!dx && !dy) return;
      card.style.transition = 'none';
      card.style.transform = 'translate(' + dx + 'px,' + dy + 'px)';
      void card.offsetWidth;   // the start is taken before the way back begins
      card.style.transition = 'transform var(--motion-masonry-glide, var(--motion-base, 200ms)) var(--curve-masonry-glide, ease)';
      card.style.transform = '';
      var done = function () { card.style.transition = ''; card.removeEventListener('transitionend', done); };
      card.addEventListener('transitionend', done);
    });
    m.dataset.arranged = 'true';
  }
  function all() { document.querySelectorAll('.masonry').forEach(layout); }
  window.masonryLayout = layout;
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', all); else all();
  if ('ResizeObserver' in window) {
    var ro = new ResizeObserver(function (entries) { entries.forEach(function (e) { layout(e.target); }); });
    var watch = function () { document.querySelectorAll('.masonry').forEach(function (m) { ro.observe(m); }); };
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', watch); else watch();
  } else window.addEventListener('resize', all);
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(all);
})();

/* select-switch: keys with a lamp each, one lit (aria-checked). A click or the arrow
 * keys light another key: the compiled CSS lights it (motion.select-switch.lamp) and
 * dims the old one (.afterglow); this only flips the attribute, tells the label which
 * way the hand went (--switch-dir, is-in for the label keyframes) and fires
 * `switch-change` {value, key} on the switch, so the place that shows it can act
 * (the session's model mode, a flow's build / run mode). Exclusive by nature. */
(function () {
  function keys(sw) { return Array.prototype.slice.call(sw.querySelectorAll(':scope > .select-switch-option')); }
  function choose(key, byUser) {
    var sw = key.closest('.select-switch'), all = keys(sw);
    var old = all.filter(function (k) { return k.getAttribute('aria-checked') === 'true'; })[0] || null;
    if (key === old) return;
    var dir = old && all.indexOf(key) < all.indexOf(old) ? 1 : -1;   // the hand comes from the old key's side
    all.forEach(function (k) {
      k.setAttribute('aria-checked', String(k === key)); k.setAttribute('tabindex', k === key ? '0' : '-1');
      k.classList.remove('is-in'); k.style.setProperty('--switch-dir', dir);
    });
    void key.offsetWidth;   // restart the keyframes
    key.classList.add('is-in');
    if (byUser) sw.dispatchEvent(new CustomEvent('switch-change', { bubbles: true, detail: { value: key.dataset.value, key: key } }));
  }
  document.addEventListener('click', function (e) {
    var key = e.target.closest('.select-switch > .select-switch-option'); if (key && !key.disabled) choose(key, true);
  });
  document.addEventListener('keydown', function (e) {
    var key = e.target.closest && e.target.closest('.select-switch > .select-switch-option'); if (!key) return;
    if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft') return;
    var all = keys(key.closest('.select-switch')).filter(function (k) { return !k.disabled; });
    var i = all.indexOf(key) + (e.key === 'ArrowRight' ? 1 : -1);
    if (all[i]) { all[i].focus(); choose(all[i], true); e.preventDefault(); }
  });
  function roving() {   // one tab stop per switch: the lit key
    document.querySelectorAll('.select-switch').forEach(function (sw) {
      keys(sw).forEach(function (k) { k.setAttribute('tabindex', k.getAttribute('aria-checked') === 'true' ? '0' : '-1'); });
    });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', roving); else roving();
  window.selectSwitchChoose = function (key) { choose(key, false); };   // a page sets the mode without firing the event
})();

/* select-color: a swatch that shows the colour that is chosen and its hex (`.value`); a
 * click opens the browser's colour picker (the <input type=color> lies over the swatch,
 * compiled). This paints the swatch, writes the hex and picks black or white for the
 * text, whichever can be read on the colour, and fires `color-change` {value: "#RRGGBB"}
 * on the swatch while the picker moves. */
(function () {
  function put(el, colour) {
    var hex = /^#?([0-9a-f]{6})$/i.exec(String(colour || '').trim());
    if (!hex) return null;
    hex = '#' + hex[1].toUpperCase();
    var input = el.querySelector('.select-color-input'), value = el.querySelector('.value');
    var n = parseInt(hex.slice(1), 16), light = (0.299 * (n >> 16) + 0.587 * ((n >> 8) & 255) + 0.114 * (n & 255)) > 150;
    el.style.background = hex;
    el.dataset.value = hex;
    if (input) input.value = hex.toLowerCase();
    if (value) { value.textContent = hex.slice(1); value.style.color = light ? '#000' : '#fff'; }
    return hex;
  }
  document.addEventListener('input', function (e) {
    var input = e.target, el = input.classList && input.classList.contains('select-color-input') ? input.closest('.select-color') : null;
    if (!el) return;
    var hex = put(el, input.value);
    if (hex) el.dispatchEvent(new CustomEvent('color-change', { bubbles: true, detail: { value: hex } }));
  });
  function sweep() {   // the drawn sample's own hex, shown as a colour
    document.querySelectorAll('.select-color').forEach(function (el) {
      var input = el.querySelector('.select-color-input');
      if (input && !el.dataset.value) put(el, input.value);
    });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', sweep); else sweep();
  window.selectColorSet = function (el, colour) { return put(el, colour); };   // a page sets the colour without firing the event
})();

/* select-brand-color: a colour of the design, picked from its swatches (the compiled
 * .menu holds them, each with its custom property in data-value and its hex in data-hex;
 * "" is no colour). A click on the field opens the box over what stands around it, a click
 * on a swatch takes that colour and closes it; Esc and a click beside it close it as it
 * was. Fires `color-change` {value: "--color-..." or "", hex}. window.brandColorSet(root,
 * value) sets it from outside, without the event; a hex the swatches have is that swatch,
 * any other colour is shown as it is. */
(function () {
  function close(except) {
    document.querySelectorAll('.select-brand-color.is-open').forEach(function (r) {
      if (r === except) return;
      r.classList.remove('is-open'); r.querySelector('.field').setAttribute('aria-expanded', 'false');
    });
  }
  function put(root, value) {
    var all = Array.prototype.slice.call(root.querySelectorAll('.color-swatch')), want = String(value || '').toLowerCase();
    var hit = all.filter(function (s) { return s.dataset.value.toLowerCase() === want || (want && s.dataset.hex.toLowerCase() === want); })[0];
    var colour = hit ? (hit.dataset.value ? 'var(' + hit.dataset.value + ')' : '') : want.indexOf('--') === 0 ? 'var(' + value + ')' : value;
    all.forEach(function (s) { s.setAttribute('aria-selected', String(s === hit)); });
    if (colour) root.style.setProperty('--picked', colour); else root.style.removeProperty('--picked');
    root.querySelector('.field > .value').textContent = hit ? (hit.dataset.hex ? hit.dataset.hex.slice(1) : 'none') : String(value).replace(/^#/, '').slice(0, 6);
    root.dataset.value = value || '';
    return hit;
  }
  document.addEventListener('click', function (e) {
    var root = e.target.closest('.select-brand-color'), swatch = root && e.target.closest('.color-swatch'), field = root && e.target.closest('.field');
    close(root);
    if (swatch) {
      var was = root.dataset.value || '', hit = put(root, swatch.dataset.value);
      close(); root.querySelector('.field').focus();
      if (was !== hit.dataset.value) root.dispatchEvent(new CustomEvent('color-change', { bubbles: true, detail: { value: hit.dataset.value, hex: hit.dataset.hex } }));
    } else if (field) field.setAttribute('aria-expanded', String(root.classList.toggle('is-open')));
  });
  document.addEventListener('keydown', function (e) {
    var root = e.key === 'Escape' && e.target.closest && e.target.closest('.select-brand-color.is-open');
    if (root) { close(); root.querySelector('.field').focus(); e.preventDefault(); }
  });
  window.brandColorSet = put;
})();

/* view-expander: the header toggles .is-open on the root; the compiled CSS turns the
 * chevron and folds the content. aria-expanded follows for assistive tech. */
(function () {
  document.addEventListener('click', function (e) {
    var head = e.target.closest('.view-expander > .header'); if (!head || head.disabled) return;
    var root = head.parentNode; var open = !root.classList.contains('is-open');
    root.classList.toggle('is-open', open); head.setAttribute('aria-expanded', String(open));
  });
})();

/* view-tabs: a click selects a tab (aria-selected) and the bar's one indicator slides
 * under it; the compiled CSS gives the indicator its look and its motion, this only
 * measures where the selected tab is. Arrow keys move between tabs. */
(function () {
  function place(bar, animate) {
    var sel = bar.querySelector('.view-tab[aria-selected=true]'), ind = bar.querySelector('.indicator');
    if (!sel || !ind) return;
    // it is there already, or on its way there: do not cut its motion short
    if (!animate && sel.offsetWidth && ind.style.left === sel.offsetLeft + 'px' && ind.style.width === sel.offsetWidth + 'px') { bar.classList.add('has-indicator'); return; }
    if (!animate) ind.style.transition = 'none';
    ind.style.left = sel.offsetLeft + 'px'; ind.style.width = sel.offsetWidth + 'px';
    bar.classList.add('has-indicator');
    if (!animate) { void ind.offsetWidth; ind.style.transition = ''; }
  }
  function select(tab) {
    var bar = tab.closest('.view-tabs');
    bar.querySelectorAll('.view-tab').forEach(function (t) { t.setAttribute('aria-selected', 'false'); });
    tab.setAttribute('aria-selected', 'true'); place(bar, true);
    // the page hears which tab was chosen (its value = the label, lowercased) and acts
    bar.dispatchEvent(new CustomEvent('tab-change', { bubbles: true, detail: { value: tab.dataset.value, tab: tab } }));
  }
  document.addEventListener('click', function (e) {
    var tab = e.target.closest('.view-tabs .view-tab'); if (tab && !tab.disabled) select(tab);
  });
  document.addEventListener('keydown', function (e) {
    var tab = e.target.closest && e.target.closest('.view-tabs .view-tab'); if (!tab) return;
    if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft') return;
    var tabs = Array.prototype.filter.call(tab.closest('.view-tabs').querySelectorAll('.view-tab'), function (t) { return !t.disabled; });
    var i = tabs.indexOf(tab) + (e.key === 'ArrowRight' ? 1 : -1);
    if (tabs[i]) { tabs[i].focus(); select(tabs[i]); e.preventDefault(); }
  });
  function placeAll(animate) { document.querySelectorAll('.view-tabs').forEach(function (b) { place(b, animate); }); }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', function () { placeAll(false); });
  else placeAll(false);
  window.addEventListener('resize', function () { placeAll(false); });
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(function () { placeAll(false); });
  window.viewTabsMove = function (bar, from) {   // the indicator slides from where another view's bar had it
    var ind = bar.querySelector('.indicator'); if (!ind) return;
    ind.style.transition = 'none'; ind.style.left = from.left + 'px'; ind.style.width = from.width + 'px'; bar.classList.add('has-indicator');
    void ind.offsetWidth; ind.style.transition = ''; place(bar, true);
  };
  window.viewTabsPlace = placeAll;   // a view that comes into sight places its bars' indicators
})();

/* views: a screen compiled from several shell copies (page.<screen>.view.<view>) holds one
 * content box per view; <body data-view> says which one is shown, the screen's own CSS
 * hides the others. A tab whose value names a view switches to it; the bars that come into
 * sight get their indicator placed, a masonry there its columns (hidden boxes measure 0).
 *
 * window.viewTurn(v) shows view v. Between two views that carry the same bar of tabs the page
 * stands still (user 2026-12-23): the box that comes does not fade as a whole, its indicator
 * slides from the tab one leaves, and only what stands below the bar fades in. */
(function () {
  function box(v) { return document.querySelector('.content[data-view="' + v + '"]'); }
  function tabOf(b, v) { return b && Array.prototype.filter.call(b.querySelectorAll('.view-tabs .view-tab'), function (t) { return t.dataset.value === v; })[0]; }
  window.viewTurn = function (v) {
    var was = document.body.dataset.view, a = box(was), b = box(v); if (was === v || !b) { document.body.dataset.view = v; return; }
    var left = tabOf(a, was), next = tabOf(b, v), same = left && next && tabOf(a, v) && tabOf(b, was), from = same && { left: left.offsetLeft, width: left.offsetWidth };
    var held = same && a.contains(document.activeElement) && document.activeElement.closest('.view-tabs');
    b.style.animation = same ? 'none' : ''; document.body.dataset.view = v; if (a) a.style.animation = '';
    if (!same) return;
    var bar = next.closest('.view-tabs'), part = bar;
    bar.querySelectorAll('.view-tab').forEach(function (t) { t.setAttribute('aria-selected', String(t === next)); });
    window.viewTabsMove(bar, from); if (held) next.focus({ preventScroll: true });
    while (part.parentNode !== b && !part.nextElementSibling) part = part.parentNode;
    while ((part = part.nextElementSibling)) window.pageFade(part);
  };
  document.addEventListener('tab-change', function (e) {
    var v = e.detail && e.detail.value; if (!v || !('view' in document.body.dataset)) return;
    var into = box(v); if (!into) return;
    window.viewTurn(v);
    // every view carries its own bar; all of them show the same choice, or the view one comes
    // back to would still point at the tab that led away from it
    document.querySelectorAll('.content[data-view] .view-tabs .view-tab').forEach(function (t) {
      t.setAttribute('aria-selected', String(t.dataset.value === v));
    });
    if (window.viewTabsPlace) window.viewTabsPlace(false);
    if (window.masonryLayout) into.querySelectorAll('.masonry').forEach(window.masonryLayout);
  });
})();

/* window.motionOf(name, ms, bend): how long and on which curve something moves that a script
 * sets off: --motion-<name> and --curve-<name>, else the two values given. Read at the moment
 * it moves, so what the motion studio exports (css/motion.css) counts without a line here. */
window.motionOf = function (name, ms, bend) {
  var c = getComputedStyle(document.documentElement), said = c.getPropertyValue('--motion-' + name).trim(), n = parseFloat(said) * (/[^m]s$/.test(said) ? 1000 : 1);
  return { ms: isNaN(n) ? ms : n, bend: c.getPropertyValue('--curve-' + name).trim() || bend || 'ease' };
};

/* window.pageFade(el): what was changed in place (another article, another chat) comes in like
 * a page does. As long as the token motion.page.fade says; css/screen.css does the rest. */
window.pageFade = function (el) {
  if (!el || !el.animate || matchMedia('(prefers-reduced-motion: reduce)').matches) return;
  var way = motionOf('page-fade', 0, 'ease-out');
  if (way.ms > 0) el.animate([{ opacity: 0 }, { opacity: 1 }], { duration: way.ms, easing: way.bend });
};

/* A link that is disabled (aria-disabled) looks it and must act it: no navigation,
 * no focus. Anchors have no disabled attribute, so this is the one place it lives. */
document.addEventListener('click', function (e) {
  var a = e.target.closest('a[aria-disabled=true]'); if (a) { e.preventDefault(); e.stopPropagation(); }
}, true);

/* view-tooltip: any element with data-tooltip gets the page's one tooltip box above it,
 * on hover, on keyboard focus, and after a long press on a touch screen. The compiled
 * CSS gives the box its look and its fade; this only fills and places it.
 *
 * Where the elements lie close above each other (a list of pills), a box above one
 * covers its neighbour. A container can say data-tooltip-side="left": the box then
 * stands left of that container, at the height of the element it belongs to - beside
 * the whole list, covering none of it. Without room there it goes above, as usual. */
(function () {
  var box = null, timer = null, current = null;
  function el() {
    if (!box) { box = document.querySelector('.view-tooltip'); }
    if (!box) { box = document.createElement('span'); box.className = 'view-tooltip typo-small'; box.setAttribute('role', 'tooltip'); document.body.appendChild(box); }
    return box;
  }
  function show(target) {
    var b = el(); b.textContent = target.getAttribute('data-tooltip'); current = target;
    b.style.left = '0'; b.style.top = '0';
    var r = target.getBoundingClientRect(), w = b.offsetWidth, h = b.offsetHeight;
    var left = Math.max(8, Math.min(window.innerWidth - w - 8, r.left + r.width / 2 - w / 2));
    var top = r.top - h - 6; if (top < 8) top = r.bottom + 6;
    var holder = target.closest('[data-tooltip-side=left]'), edge = holder ? holder.getBoundingClientRect().left - w - 6 : -1;
    if (edge >= 8) { left = edge; top = Math.max(8, Math.min(window.innerHeight - h - 8, r.top + r.height / 2 - h / 2)); }
    b.style.left = left + 'px'; b.style.top = top + 'px';
    b.classList.add('is-visible'); b.setAttribute('aria-hidden', 'false');
  }
  function hide() { if (box) { box.classList.remove('is-visible'); box.setAttribute('aria-hidden', 'true'); } current = null; }
  document.addEventListener('mouseover', function (e) { var t = e.target.closest('[data-tooltip]'); if (t && t !== current) show(t); });
  document.addEventListener('mouseout', function (e) { var t = e.target.closest('[data-tooltip]'); if (t && !t.contains(e.relatedTarget)) hide(); });
  document.addEventListener('focusin', function (e) { var t = e.target.closest('[data-tooltip]'); if (t) show(t); });
  document.addEventListener('focusout', function (e) { if (e.target.closest('[data-tooltip]')) hide(); });
  document.addEventListener('touchstart', function (e) {
    var t = e.target.closest('[data-tooltip]'); if (!t) return;
    timer = setTimeout(function () { show(t); }, 500);
  }, { passive: true });
  document.addEventListener('touchend', function () { clearTimeout(timer); setTimeout(hide, 1500); }, { passive: true });
  document.addEventListener('scroll', hide, true);
})();

/* list: a row is carried by its grip (.ico-drag; a row without one by its whole body)
 * and dropped among its siblings. The compiled CSS gives the carried row its is-dragging
 * look; this only moves things. The others slide into their new place (FLIP: remember
 * where each was, reorder, let it glide from there) over --motion-list-reorder; the
 * dividers keep their pattern between the rows. The carried row follows the pointer
 * through `translate`, which leaves the state's `transform: scale()` alone. */
(function () {
  var drag = null;
  function isDivider(el) { return el.classList.contains('static-divider'); }
  function rows(list) { return Array.prototype.filter.call(list.children, function (c) { return !isDivider(c); }); }
  function duration(list) { return getComputedStyle(list).getPropertyValue('--motion-list-reorder').trim() || '300ms'; }
  function settle(el) {
    el.addEventListener('transitionend', function h(e) {
      if (e.target !== el) return;
      el.style.transition = ''; el.style.translate = ''; el.removeEventListener('transitionend', h);
    });
  }
  function reorder(list, order) {
    // the children keep their row/divider pattern; the rows fill the row slots in `order`
    var kids = Array.prototype.slice.call(list.children), divs = kids.filter(isDivider), ri = 0, di = 0;
    var frag = document.createDocumentFragment();
    kids.forEach(function (k) { frag.appendChild(isDivider(k) ? divs[di++] : order[ri++]); });
    list.appendChild(frag);
  }
  function flip(list, before, skip) {
    var dur = duration(list);
    Array.prototype.forEach.call(list.children, function (el) {
      if (el === skip || !before.has(el)) return;
      el.style.transition = 'none'; el.style.translate = '';
      var dy = before.get(el) - el.getBoundingClientRect().top;
      if (!dy) { el.style.transition = ''; return; }
      el.style.translate = '0 ' + dy + 'px';
      void el.offsetHeight;
      el.style.transition = 'translate ' + dur; el.style.translate = '0 0';
      settle(el);
    });
  }
  document.addEventListener('pointerdown', function (e) {
    if (e.button !== 0 || drag) return;
    var list = e.target.closest('.list'); if (!list) return;
    var row = e.target.closest('.list > *'); if (!row || isDivider(row)) return;
    // only a row with a drag grip is carried, and only by its grip: an expander in a list
    // has none, and a pointer capture here would swallow the click on its header
    var grip = row.querySelector('.ico-drag');
    if (!grip || !grip.contains(e.target)) return;
    if (row.getAttribute('aria-disabled') === 'true' || row.classList.contains('is-disabled')) return;
    drag = { list: list, row: row, forced: row.classList.contains('is-dragging'),
             offset: e.clientY - list.getBoundingClientRect().top - row.offsetTop };
    row.classList.add('is-dragging'); row.style.transition = 'none';
    row.setPointerCapture(e.pointerId);
    e.preventDefault();
  });
  document.addEventListener('pointermove', function (e) {
    if (!drag) return;
    var list = drag.list, row = drag.row;
    var top = e.clientY - list.getBoundingClientRect().top - drag.offset;   // where the row's top should show
    var mid = top + row.offsetHeight / 2;
    var all = rows(list), others = all.filter(function (r) { return r !== row; });
    var index = others.filter(function (r) { return r.offsetTop + r.offsetHeight / 2 < mid; }).length;
    if (all.indexOf(row) !== index) {
      var before = new Map();
      Array.prototype.forEach.call(list.children, function (el) { before.set(el, el.getBoundingClientRect().top); });
      others.splice(index, 0, row);
      reorder(list, others);
      flip(list, before, row);
    }
    row.style.translate = '0 ' + (top - row.offsetTop) + 'px';
  });
  function drop(e) {
    if (!drag) return;
    var row = drag.row, dur = duration(drag.list);
    row.style.transition = 'translate ' + dur; row.style.translate = '0 0';   // glides into its slot
    settle(row);
    if (!drag.forced) row.classList.remove('is-dragging');
    if (row.hasPointerCapture && row.hasPointerCapture(e.pointerId)) row.releasePointerCapture(e.pointerId);
    drag = null;
  }
  document.addEventListener('pointerup', drop);
  document.addEventListener('pointercancel', drop);
})();

/* setting-row: the whole row stands for its one control. A click on the row that is
 * not on the control itself flips its switch / check / radio, and while the row is
 * hovered the control shows its hover look (the compiled CSS has is-hover for that).
 * The compiled row state (title colour) is the row's own drawing. */
(function () {
  function control(row) {
    var c = row.querySelectorAll('input[type=checkbox], input[type=radio]');
    return c.length === 1 ? c[0] : null;
  }
  function off(row) {
    return row.getAttribute('aria-disabled') === 'true' || row.classList.contains('is-disabled');
  }
  function box(input) { return input.closest('.toggle, .select-check, .select-radio'); }
  document.addEventListener('click', function (e) {
    var row = e.target.closest('.setting-row'); if (!row || off(row)) return;
    var input = control(row); if (!input || input.disabled) return;
    // after the switch the row and its control settle: no hover look until the pointer
    // leaves and comes back (the generic is-settled rule above does the same for primitives)
    row.classList.add('is-settled');
    var b = box(input); if (b) b.classList.remove('is-hover');
    if (e.target.closest('label, button, a, input, select, textarea')) return;   // the control handles its own click
    input.click();
  });
  document.addEventListener('mouseover', function (e) {
    var row = e.target.closest('.setting-row'); if (!row || off(row) || row.classList.contains('is-settled')) return;
    var input = control(row), b = input && !input.disabled && box(input); if (b) b.classList.add('is-hover');
  });
  document.addEventListener('mouseout', function (e) {
    var row = e.target.closest('.setting-row'); if (!row || row.contains(e.relatedTarget)) return;
    var input = control(row), b = input && box(input); if (b) b.classList.remove('is-hover');
  });
})();

/* input--textarea: the field grows with its lines. CSS `field-sizing: content` does
 * that by itself; a browser without it gets the same from the scroll height. */
(function () {
  if (window.CSS && CSS.supports && CSS.supports('field-sizing', 'content')) return;
  function fit(el) { el.style.height = 'auto'; el.style.height = el.scrollHeight + 'px'; }
  document.addEventListener('input', function (e) {
    if (e.target.matches && e.target.matches('textarea.input-field')) fit(e.target);
  });
  document.querySelectorAll('textarea.input-field').forEach(fit);
})();

/* Rule: whatever Enter triggers, the trigger that would have been clicked shows it.
 * One navigates a form or a tool with Tab and fires it with Return; the responsible
 * trigger then takes its pressed state (is-active, the drawn `active` state) for half
 * of motion.trigger.background, long enough to be seen, short enough not to drag.
 * pressTrigger() is the one way to do that; the composer calls it for its send trigger,
 * and a submitted form presses its submit button. */
function pressTrigger(trigger) {
  if (!trigger) return;
  var ms = (parseFloat(getComputedStyle(trigger).getPropertyValue('--motion-trigger-background')) || 400) / 2;
  trigger.classList.add('is-active');
  setTimeout(function () { trigger.classList.remove('is-active'); }, ms);
}
document.addEventListener('submit', function (e) {
  var form = e.target; if (!form.querySelector) return;
  pressTrigger(form.querySelector('.trigger[type="submit"], button[type="submit"]'));
}, true);

/* Rendered Markdown in a message (.chat-answer > .body > .text): the renderer emits a
 * bare <pre><code class="language-x">; the drawn code block has a header with the
 * language label and a copy trigger (chat-answer.default (prose) in Penpot). dressCode()
 * adds that header to every pre that lacks one; a click on the trigger copies the code
 * and presses the trigger. Call it after rendering an answer (the chat page does). */
function dressCode(scope) {
  (scope || document).querySelectorAll('.chat-answer > .body > .text > pre').forEach(function (pre) {
    if (pre.querySelector(':scope > .header')) return;
    var code = pre.querySelector(':scope > code');
    var lang = ((code && code.className.match(/language-([\w+-]+)/)) || [])[1] || '';
    var header = document.createElement('div'); header.className = 'header';
    // same order as the compiled sample: the row is drawn row-reverse, trigger first in the flow = at the right
    header.innerHTML = '<button type="button" class="prim-reset trigger trigger--icon" aria-label="copy">'
      + '<svg class="ico" aria-hidden="true"><use href="icons/icons.svg#copy"/></svg></button>'
      + '<span class="label typo-prose-code"></span>';
    header.querySelector('.label').textContent = lang;
    pre.insertBefore(header, pre.firstChild);
    if (code && window.hljs && !code.classList.contains('hljs')) {   // syntax colours: text.code.* tokens via the compiled CSS
      try { window.hljs.highlightElement(code); } catch (err) { /* unknown language: plain code */ }
    }
  });
}
document.addEventListener('click', function (e) {
  var btn = e.target.closest && e.target.closest('.chat-answer > .body > .text > pre > .header > .trigger'); if (!btn) return;
  var code = btn.closest('pre').querySelector(':scope > code');
  if (code && navigator.clipboard) navigator.clipboard.writeText(code.textContent).catch(function () {});
  pressTrigger(btn);
});
document.addEventListener('DOMContentLoaded', function () { dressCode(document); });

/* Links in running text are nav-link, drawn on prim / nav: the label takes the drawn colour and
 * line, one that leaves this machine is nav-link.default.external, with its icon on the drawn
 * side, and opens beside the page. Markdown brings bare <a>s; this gives them the parts. */
window.dressLinks = function (box) {
  Array.prototype.forEach.call(box.querySelectorAll('a[href]:not(.nav-link)'), function (a) {
    if (a.querySelector('img, svg')) return;
    var out = /^https?:/i.test(a.getAttribute('href')) && a.hostname !== location.hostname, label = document.createElement('span');
    label.className = 'label'; while (a.firstChild) label.appendChild(a.firstChild);
    a.className = 'nav-link' + (out ? ' nav-link--external' : ''); a.appendChild(label);
    if (!out) return;
    a.target = '_blank'; a.rel = 'noopener';
    label.insertAdjacentHTML('beforebegin', '<svg class="icon ico" aria-hidden="true"><use href="icons/icons.svg#external"/></svg>');
    if (a.isConnected && +getComputedStyle(a.firstChild).order > 0) a.appendChild(a.firstChild);
  });
};

/* chat-composer: "/" opens the suggestions (aria-expanded), typing filters the chips,
 * Enter or a click arms the command: the chip moves in front of the prompt (variant
 * --command) and the field is cleared; "/img " typed out arms as well. Backspace on an
 * empty field or a click on that chip disarms. One chip is marked (aria-pressed, the
 * select-chip's `on` state): the first hit after filtering, moved with Tab / Shift+Tab
 * (and the arrow keys), armed by Enter. The `hint` line shows the marked chip's
 * description (its data-hint); hovering a chip shows that chip's for as long as the
 * pointer stays. A chip without data-hint leaves the line as it is. Enter with the
 * suggestions closed, or a click on the send trigger (the one drawn with ico/send),
 * submits: the composer fires `composer-submit` with {command, text} and the page
 * decides (a command without text opens its tool, text is sent); Enter also presses
 * the send trigger (pressTrigger), so both ways look the same. Shift+Enter is a line
 * break. The compiled CSS draws every state, this only flips
 * attributes and moves one chip. */
(function () {
  function comp(el) { return el.closest('.chat-composer'); }
  function field(c) { return c.querySelector(':scope > .field textarea'); }
  function hint(c) { return c.querySelector(':scope > .hint'); }
  function chips(c) { return Array.prototype.slice.call(c.querySelectorAll(':scope > .suggestions .select-chip')); }
  function visible(c) { return chips(c).filter(function (ch) { return ch.style.display !== 'none'; }); }
  function marked(c) { return visible(c).filter(function (ch) { return ch.getAttribute('aria-pressed') === 'true'; })[0] || null; }
  function label(ch) { return (ch.textContent || '').trim(); }
  function armed(c) { return c.classList.contains('chat-composer--command'); }
  /* On a screen the designer may have switched the suggestions and their hint off (the
   * composer at rest); the compiled markup says so with is-hidden, which nothing
   * overrules. Open is the state that shows them: the mark goes for as long as it is
   * open and comes back with the rest. */
  function setOpen(c, open) {
    c.classList.toggle('is-open', open); c.setAttribute('aria-expanded', String(open));
    [c.querySelector(':scope > .suggestions'), hint(c)].forEach(function (part) {
      if (!part) return;
      if (part.dataset.rest == null) part.dataset.rest = part.classList.contains('is-hidden') ? 'hidden' : 'shown';
      part.classList.toggle('is-hidden', !open && part.dataset.rest === 'hidden');
    });
  }
  function describe(c, chip) {
    var h = hint(c); if (!h) return;
    if (chip && chip.dataset.hint) h.textContent = chip.dataset.hint;
  }
  function mark(c, chip) {   // exactly one chip is marked; the hint follows it
    chips(c).forEach(function (ch) { ch.setAttribute('aria-pressed', String(ch === chip)); });
    describe(c, chip);
  }
  function show(c, q) {   // chips whose label starts with the typed token stay, the others step out
    var hits = [];
    chips(c).forEach(function (ch) {
      var hit = !q || label(ch).toLowerCase().indexOf(q.toLowerCase()) === 0;
      ch.style.display = hit ? '' : 'none'; if (hit) hits.push(ch);
    });
    mark(c, c.classList.contains('is-open') ? hits[0] || null : null);   // closed: nothing is marked
    return hits;
  }
  function step(c, dir) {   // arrow keys move the mark along the visible chips, wrapping
    var hits = visible(c); if (!hits.length) return;
    var i = hits.indexOf(marked(c));
    mark(c, hits[(i < 0 ? (dir > 0 ? 0 : hits.length - 1) : (i + dir + hits.length) % hits.length)]);
  }
  function arm(c, chip, rest) {
    var ta = field(c); if (!ta) return;
    var mark_ = chip.cloneNode(true); mark_.style.display = ''; mark_.setAttribute('aria-pressed', 'false');
    ta.parentNode.insertBefore(mark_, ta);
    c.classList.add('chat-composer--command'); c.dataset.command = label(chip);
    ta.value = rest || ''; setOpen(c, false); show(c, ''); ta.focus();
  }
  // on a phone the field in focus holds the keyboard over half the page: what was sent lets it go
  function onPhone() { return document.documentElement.classList.contains('is-phone'); }
  function sendTrigger(c) { return c.querySelector(':scope > .actions .trigger[aria-label="send"]'); }
  function submit(c) {
    var ta = field(c);
    pressTrigger(sendTrigger(c));   // Enter is the send trigger's click, so it looks like one
    if (onPhone() && ta && (ta.value.trim() || c.dataset.command)) ta.blur();
    c.dispatchEvent(new CustomEvent('composer-submit', { bubbles: true, detail: { command: c.dataset.command || null, text: ta ? ta.value : '' } }));
  }
  function disarm(c) {
    var mark_ = c.querySelector(':scope > .field > .select-chip'); if (mark_) mark_.remove();
    c.classList.remove('chat-composer--command'); delete c.dataset.command;
    var ta = field(c); if (ta && !onPhone()) ta.focus();
  }
  document.addEventListener('input', function (e) {
    var ta = e.target; if (!ta.matches || !ta.matches('.chat-composer > .field textarea')) return;
    var c = comp(ta), v = ta.value;
    if (armed(c) || v.charAt(0) !== '/') { setOpen(c, false); show(c, ''); return; }
    var m = v.match(/^(\/[^\s:]+)[\s:]+([\s\S]*)$/);   // "/img " or "/img:" typed out: the command is chosen
    if (m) {
      var exact = chips(c).filter(function (ch) { return label(ch).toLowerCase() === m[1].toLowerCase(); })[0];
      if (exact) { arm(c, exact, m[2].replace(/^\s+/, '')); return; }
    }
    setOpen(c, true); show(c, v.split(/[\s:]/)[0]);
  });
  document.addEventListener('keydown', function (e) {
    var ta = e.target; if (!ta.matches || !ta.matches('.chat-composer > .field textarea')) return;
    var c = comp(ta), open = c.classList.contains('is-open');
    if (e.key === 'Escape' && open) { setOpen(c, false); show(c, ''); e.preventDefault(); return; }
    if (open && (e.key === 'Tab' || e.key === 'ArrowDown' || e.key === 'ArrowRight' || e.key === 'ArrowUp' || e.key === 'ArrowLeft')) {
      step(c, (e.key === 'Tab' && e.shiftKey) || e.key === 'ArrowUp' || e.key === 'ArrowLeft' ? -1 : 1);
      e.preventDefault(); return;   // focus stays in the field, the mark moves
    }
    if (e.key === 'Enter' && !e.shiftKey) {
      if (open) {
        var hit = marked(c) || visible(c)[0];
        if (hit) arm(c, hit, ''); else { setOpen(c, false); submit(c); }   // no command of that name: the line goes as it is
      } else {
        submit(c);
      }
      e.preventDefault(); return;
    }
    if (e.key === 'Backspace' && ta.value === '' && armed(c)) { disarm(c); e.preventDefault(); }
  });
  document.addEventListener('mouseover', function (e) {
    var chip = e.target.closest && e.target.closest('.chat-composer > .suggestions .select-chip'); if (!chip) return;
    describe(comp(chip), chip);
  });
  document.addEventListener('mouseout', function (e) {
    var chip = e.target.closest && e.target.closest('.chat-composer > .suggestions .select-chip'); if (!chip) return;
    var c = comp(chip); describe(c, marked(c));
  });
  document.addEventListener('click', function (e) {
    var send = e.target.closest && e.target.closest('.chat-composer > .actions .trigger[aria-label="send"]');
    if (send) { var sc = comp(send), sf = field(sc); submit(sc); if (sf && !onPhone()) sf.focus(); e.preventDefault(); return; }   // typing goes on in the field
    var chip = e.target.closest('.chat-composer .select-chip'); if (!chip) return;
    var c = comp(chip);
    if (chip.parentNode.classList.contains('field')) { disarm(c); e.preventDefault(); e.stopPropagation(); return; }
    if (chip.closest('.suggestions')) { arm(c, chip, ''); e.preventDefault(); e.stopPropagation(); }
  }, true);   // capture: before the generic chip click flips aria-pressed
})();

/* The sidebar folds on its collapse trigger. `sidebar--collapsed` is the drawn variant
 * (sidebar.default.collapsed in Penpot); the menu entries swap to their icon-only variant
 * (nav-menu.default.icon) here, because an instance's variant lives in its markup, not in
 * the sidebar's CSS. The logos and the view drawer follow by CSS (eye on / off).
 * Folded, it stays folded on the page one goes to; without that every page came up as it is
 * drawn, and a click on an icon of the folded menu opened it again (user 2026-12-28). Left
 * open, a page keeps its drawn state: the pixel studio is drawn folded for its room. */
(function () {
  var KEY = 'pilot_menu_folded';
  function fold(sb, on) {
    sb.classList.toggle('sidebar--collapsed', on);
    sb.querySelectorAll('.nav-menu').forEach(function (m) { m.classList.toggle('nav-menu--icon', on); });
  }
  function keep(sb) { try { localStorage.setItem(KEY, sb.classList.contains('sidebar--collapsed') ? '1' : ''); } catch (e) { /* no storage: as drawn */ } }
  document.addEventListener('click', function (e) {
    var sb = e.target.closest && e.target.closest('.sidebar'); if (!sb) return;
    var t = e.target.closest('.sidebar > .collapse .trigger');
    if (t) { fold(sb, !sb.classList.contains('sidebar--collapsed')); pressTrigger(t); }
    if (!document.documentElement.classList.contains('is-phone')) keep(sb);   // a phone's menu is a sheet, it does not fold
  });
  // before the first paint; the width is NARROW of js/phone.js, which has not run yet
  var own = document.querySelector('.page > .sidebar'), kept = '';
  try { kept = localStorage.getItem(KEY); } catch (e) { /* as drawn */ }
  if (own && kept && !own.classList.contains('sidebar--collapsed') && !window.matchMedia('(max-width: 768px), (max-height: 500px) and (pointer: coarse)').matches) fold(own, true);
})();

/* input-value: a number that is stepped or typed. The triggers (chevron-up, chevron-down)
 * and the arrow keys step it; typing takes digits and one decimal mark only, so the unit
 * behind the number is out of reach. A click anywhere in the field goes to the number.
 * Step and limits are the placed field's own: data-step (1), data-min (0), data-max
 * (none); the number shows as many decimals as the step has (no step: as it was placed with). What was typed is put right
 * when the field is left or on Enter. A changed number dispatches "value-change" ({value}).
 * window.inputValueSet(root, value) sets it from outside, without the event. */
(function () {
  function field(root) { return root.querySelector(':scope > .value > .number > input'); }
  function num(root, key, fallback) { var n = parseFloat(root.dataset[key]); return isNaN(n) ? fallback : n; }
  // decimals: those of the step; without one, those the number was placed with
  function decimals(root) { return ((root.dataset.step || field(root).defaultValue).split('.')[1] || '').length; }
  function read(root) { var n = parseFloat(field(root).value.replace(',', '.')); return isNaN(n) ? null : n; }
  // the hidden twin of the number is the field's width (compiled CSS)
  function show(root, text) { var f = field(root); f.value = text; f.parentNode.dataset.value = text; }
  function put(root, n, quiet) {
    var f = field(root); if (!f) return;
    var was = root.dataset.value, max = num(root, 'max', Infinity);
    n = Math.min(max, Math.max(num(root, 'min', 0), n));
    var text = n.toFixed(decimals(root));
    show(root, text); root.dataset.value = text;
    if (!quiet && was !== text) root.dispatchEvent(new CustomEvent('value-change', { bubbles: true, detail: { value: parseFloat(text) } }));
  }
  function settle(root) { var n = read(root); put(root, n === null ? parseFloat(root.dataset.value) || num(root, 'min', 0) : n); }
  function step(root, dir) {
    var n = read(root); if (n === null) n = parseFloat(root.dataset.value) || 0;
    var by = num(root, 'step', 1), d = decimals(root);
    put(root, parseFloat((Math.round(n / by) * by + dir * by).toFixed(d + 2)));   // onto the step's grid, without float dust
  }
  function dirOf(el) {
    var use = el.querySelector('use'), href = use ? use.getAttribute('href') || '' : '';
    return /chevron-up$/.test(href) ? 1 : /chevron-down$/.test(href) ? -1 : 0;
  }
  window.inputValueSet = function (root, value) { put(root, parseFloat(value), true); };
  document.addEventListener('click', function (e) {
    var root = e.target.closest && e.target.closest('.input-value'); if (!root || !field(root)) return;
    if (root.dataset.value == null) root.dataset.value = field(root).value;
    var arrow = e.target.closest('.input-value > .trigger, .input-value > .ico'), dir = arrow ? dirOf(arrow) : 0;
    if (dir) { step(root, dir); e.preventDefault(); return; }
    if (e.target !== field(root)) { field(root).focus(); field(root).select(); }
  });
  document.addEventListener('input', function (e) {
    var root = e.target.closest && e.target.closest('.input-value'); if (!root || e.target !== field(root)) return;
    // digits and one decimal mark; a comma is taken as the mark
    var text = e.target.value.replace(',', '.').replace(/[^\d.]/g, ''), dot = text.indexOf('.');
    if (dot >= 0) text = text.slice(0, dot + 1) + text.slice(dot + 1).replace(/\./g, '');
    show(root, text);
  });
  document.addEventListener('keydown', function (e) {
    var root = e.target.closest && e.target.closest('.input-value'); if (!root || e.target !== field(root)) return;
    if (root.dataset.value == null) root.dataset.value = e.target.defaultValue;
    if (e.key === 'ArrowUp' || e.key === 'ArrowDown') { step(root, e.key === 'ArrowUp' ? 1 : -1); e.preventDefault(); }
    else if (e.key === 'Enter') { settle(root); e.target.blur(); e.preventDefault(); }
    else if (e.key === 'Escape') { show(root, root.dataset.value); e.target.blur(); }
  });
  document.addEventListener('focusout', function (e) {
    var root = e.target.closest && e.target.closest('.input-value'); if (!root || e.target !== field(root)) return;
    if (root.dataset.value == null) root.dataset.value = e.target.defaultValue;
    settle(root);
  });
})();

/* input-slider, input-slider-labeled: a number that is set by dragging. A slider is what
 * says role="slider" and holds a .track (the compiled markup of both types); its number, if
 * it shows one, is the .value anywhere inside. A press anywhere on the track puts the
 * knob there and drags it; the arrow keys step it, PageUp/PageDown by ten steps, Home and
 * End go to the ends. Range and step are the placed slider's own: data-min (0), data-max
 * (100), data-step (1); the number shows as many decimals as the step has. The place of
 * the knob is --slider-at (0 to 1), the compiled CSS turns it into the fill's width. While
 * it is dragged the slider keeps its hover look (is-hover), wherever the pointer goes.
 * A changed number dispatches "value-change" ({value}), on every step of a drag.
 * window.inputSliderSet(root, value) sets it from outside, without the event; without a
 * value it only puts the knob where the slider's number says.
 * data-axis="y" (input-mixer-labeled): the slider stands upright, its lower end is below. */
(function () {
  function num(root, key, fallback) { var n = parseFloat(root.dataset[key]); return isNaN(n) ? fallback : n; }
  function off(root) { return root.classList.contains('is-disabled') || root.getAttribute('aria-disabled') === 'true'; }
  function decimals(root) { return ((root.dataset.step || '').split('.')[1] || '').length; }
  function shown(root) { return root.querySelector('.value > .number'); }
  // the number the slider stands at: what was set, else what its text says, else the lower end
  function now(root) {
    var n = parseFloat(root.dataset.value), el = shown(root);
    if (isNaN(n) && el) n = parseFloat(el.textContent.replace(',', '.'));
    return isNaN(n) ? num(root, 'min', 0) : n;
  }
  function put(root, n, quiet) {
    var min = num(root, 'min', 0), max = num(root, 'max', 100), by = num(root, 'step', 1), d = decimals(root);
    if (max <= min) max = min + 1;
    n = min + Math.round((n - min) / by) * by;                // onto the step's grid, counted from the lower end
    n = Math.min(max, Math.max(min, n));
    var text = n.toFixed(d), was = root.dataset.value, el = shown(root);
    root.dataset.value = text;
    root.style.setProperty('--slider-at', ((n - min) / (max - min)).toFixed(4));
    root.setAttribute('aria-valuemin', min); root.setAttribute('aria-valuemax', max); root.setAttribute('aria-valuenow', text);
    if (el) el.textContent = text;
    if (!quiet && was !== text) root.dispatchEvent(new CustomEvent('value-change', { bubbles: true, detail: { value: parseFloat(text) } }));
  }
  // where on the knob's way the pointer is: the way is the track less the knob, the knob is held at its middle
  function at(root, e) {
    var track = root.querySelector(':scope > .track'), knob = track.querySelector(':scope > .knob');
    var box = track.getBoundingClientRect(), up = root.dataset.axis === 'y', size = knob ? knob.getBoundingClientRect() : { width: 0, height: 0 };
    var k = up ? size.height : size.width, way = (up ? box.height : box.width) - k;
    var share = way > 0 ? ((up ? box.bottom - e.clientY : e.clientX - box.left) - k / 2) / way : 0, min = num(root, 'min', 0), max = num(root, 'max', 100);
    return min + Math.min(1, Math.max(0, share)) * (max - min);
  }
  window.inputSliderSet = function (root, value) { put(root, value == null ? now(root) : parseFloat(value), true); };
  function sweep() { document.querySelectorAll('[role="slider"]').forEach(function (r) { if (r.querySelector(':scope > .track')) put(r, now(r), true); }); }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', sweep); else sweep();

  var held = null;
  document.addEventListener('pointerdown', function (e) {
    var track = e.target.closest && e.target.closest('[role="slider"] > .track'); if (!track || e.button > 0) return;
    var root = track.parentNode; if (off(root)) return;
    held = root; root.classList.add('is-hover');
    if (track.setPointerCapture) { try { track.setPointerCapture(e.pointerId); } catch (err) { /* a synthetic pointer has nothing to capture */ } }
    root.focus({ preventScroll: true });
    put(root, at(root, e));
    e.preventDefault();
  });
  document.addEventListener('pointermove', function (e) { if (held) put(held, at(held, e)); });
  function release() { if (held) { held.classList.remove('is-hover'); held = null; } }
  document.addEventListener('pointerup', release);
  document.addEventListener('pointercancel', release);
  document.addEventListener('keydown', function (e) {
    var root = e.target.getAttribute && e.target.getAttribute('role') === 'slider' ? e.target : null;
    if (!root || off(root) || !root.querySelector(':scope > .track')) return;
    var by = num(root, 'step', 1), n = now(root);
    if (e.key === 'ArrowRight' || e.key === 'ArrowUp') n += by;
    else if (e.key === 'ArrowLeft' || e.key === 'ArrowDown') n -= by;
    else if (e.key === 'PageUp') n += 10 * by;
    else if (e.key === 'PageDown') n -= 10 * by;
    else if (e.key === 'Home') n = num(root, 'min', 0);
    else if (e.key === 'End') n = num(root, 'max', 100);
    else return;
    put(root, n); e.preventDefault();
  });
})();

/* The icon column of a page (.iconsright) holds icons that open into a panel: the bucket,
 * the feedback form. What they share stands here.
 *
 * window.iconPanel(label, {close}) is the place of one such icon (the trigger with that
 * aria-label). One panel is open at a time: a panel that opens asks the others to close
 * (`close` is how a panel puts its closed form back - the bucket's icon may carry its dot).
 * A page that gets a third panel in this column registers it the same way.
 *   put(el)   shows el there. An icon (the drawn trigger, or notify) stands in the column
 *             itself. A panel (a sidebar-...) stands in a holder that is as large as the
 *             panel and gets there in motion (--motion-base, as the builder's sidebar
 *             does): it grows out of the icon's 40 px when the panel opens, follows when
 *             its content changes, and shrinks back before the icon returns. The panel
 *             inside keeps its own size all the while (the holder clips it), so nothing
 *             in it reflows, and what stands below in the column moves along.
 *   fit()     the open panel changed where it stands: the holder follows. A panel that
 *             changes its own size (a text field that grows while one types) is seen
 *             without being told
 *   icon()    the drawn icon trigger; shown() what was put last; host() the column
 * css/screen.css holds the holder's mechanics (has-panel-open, .panel-holder).
 *
 * window.drawnDoc() is the gallery as a document, fetched once: it holds every component
 * as it is compiled, and a page takes from it what it shows only on demand.
 * window.drawnRows(list, entries, fill) fills a drawn list, one row per entry.
 * window.drawnNews(notify, label) gives the drawn notify the icon of that place: the closed
 * form of an icon that has something in it.
 * window.drawnWidth(el) gives such a component the width it is drawn in (the gallery holds
 * it at that width; a sidebar takes its width from what holds it). */
(function () {
  var doc = null;
  window.drawnDoc = function () {
    doc = doc || fetch('gallery.html', { cache: 'no-store' }).then(function (r) { return r.text(); })
      .then(function (text) { return new DOMParser().parseFromString(text, 'text/html'); });
    return doc;
  };
  window.drawnWidth = function (el) {
    var wide = el && /(\d+)px/.exec((el.parentNode && el.parentNode.getAttribute('style')) || '');
    if (wide) el.style.width = wide[1] + 'px';
    return el;
  };
  window.drawnNews = function (notify, label) {
    var dot = notify.cloneNode(true), trigger = dot.querySelector('.trigger'), use = dot.querySelector('use');
    if (trigger) trigger.setAttribute('aria-label', label);
    if (use) use.setAttribute('href', 'icons/icons.svg#' + label);
    return dot;
  };
  // one row per entry in a drawn list: the first row is the pattern, the lines keep their rhythm
  window.drawnRows = function (list, entries, fill) {
    if (!list._pattern) {
      var kids = Array.prototype.slice.call(list.children), isLine = function (k) { return k.classList.contains('static-divider'); };
      list._pattern = { row: kids.filter(function (k) { return !isLine(k); })[0], line: kids.filter(isLine)[0],
                        first: !!kids.length && isLine(kids[0]), last: kids.length > 1 && isLine(kids[kids.length - 1]) };
    }
    var p = list._pattern;
    list.textContent = '';
    if (!p.row) return;
    entries.forEach(function (entry, i) {
      if (p.line && (i || p.first)) list.appendChild(p.line.cloneNode(true));
      var row = p.row.cloneNode(true);
      fill(row, entry, i);
      list.appendChild(row);
    });
    if (p.line && p.last && entries.length) list.appendChild(p.line.cloneNode(true));
    list.classList.toggle('is-hidden', !entries.length);   // nothing in it: no lines of an empty list
  };
  var ICON = 40, panels = [];
  // One thing open at the page's edge at a time, also for what a screen holds there
  // beside these panels (the flows screen's sidebar of steps): it asks the open panel to
  // close when it opens itself, and folds when a panel opens (the column carries
  // has-panel-open then).
  window.iconPanels = {
    closeAll: function () { panels.forEach(function (p) { if (p.isOpen()) p.close(); }); },
    anyOpen: function () { return panels.some(function (p) { return p.isOpen(); }); }
  };
  /* What lies over the page goes when one turns back to the page: a click anywhere beside the
   * open panel closes it, and so does Escape. A click into the panel does not (it holds
   * fields and buttons), nor one that began in it, nor one that put something into the
   * bucket. What was written stays, as with the header. On a phone the bar does this. */
  var from = null, filled = false;
  function overPage() { return window.iconPanels.anyOpen() && !document.documentElement.classList.contains('is-phone'); }
  function inColumn(el) { return !!(el && el.closest && el.closest('.iconsright')); }
  document.addEventListener('pointerdown', function (e) { from = inColumn(e.target); }, true);
  document.addEventListener('bucket-change', function () { filled = true; });
  document.addEventListener('click', function (e) {
    if (!e.isTrusted || from || inColumn(e.target) || !overPage()) return;
    filled = false;
    setTimeout(function () { if (!filled && overPage()) window.iconPanels.closeAll(); }, 0);
  }, true);
  document.addEventListener('keydown', function (e) {
    if (e.key !== 'Escape' || !overPage() || document.querySelector('.panel-holder .field[aria-expanded="true"]')) return;   // an open pulldown closes first
    e.stopPropagation(); e.preventDefault(); window.iconPanels.closeAll();
  }, true);
  window.iconPanel = function (label, how) {
    var shown = null, plain = null, holder = null, closing = null, me = null;
    var grows = 'ResizeObserver' in window ? new ResizeObserver(function () { fit(); }) : null;
    function host() { return document.querySelector('.page > .main > .row > .iconsright'); }
    function icon() { var at = host(); if (!plain && at) plain = at.querySelector(':scope > .trigger[aria-label="' + label + '"]'); return plain; }
    function mark() { var at = host(); if (at) at.classList.toggle('has-panel-open', !!at.querySelector(':scope > .panel-holder')); }
    function fit() {
      var el = holder && holder.parentNode && holder.firstElementChild;
      if (!el || closing) return;
      holder.style.width = el.offsetWidth + 'px';
      holder.style.height = el.offsetHeight + 'px';
    }
    function put(el) {
      var at = host(); if (!at || !el) return;
      var now = shown || icon(); if (!now) return;
      var opens = /(^|\s)sidebar-/.test(el.className), there = holder && holder.parentNode ? holder : null;
      if (closing) { clearTimeout(closing.timer); closing = null; }
      if (opens) {
        if (!there) {
          if (!now.parentNode) return;
          holder = document.createElement('div');
          holder.className = 'panel-holder';
          holder.style.width = holder.style.height = ICON + 'px';
          now.replaceWith(holder);
        }
        // one panel at a time: the others go back to their icon
        panels.forEach(function (other) { if (other !== me && other.isOpen()) other.close(); });
        // the header says that it is open: its pixel icon draws its open picture (pixel-player.js)
        var head = el.querySelector(':scope > .header'); if (head) head.setAttribute('aria-expanded', 'true');
        if (window.pixEarly) window.pixEarly(el);
        if (holder.firstElementChild !== el) {
          holder.replaceChildren(el);
          if (grows) { grows.disconnect(); grows.observe(el); }
        }
        shown = el;
        mark();
        void holder.offsetWidth;   // the size it has now is where the motion starts
        fit();
        return;
      }
      shown = el;
      if (window.pixEarly) window.pixEarly(el);   // the drawn icon never shows before its picture
      if (!there) { if (now !== el && now.parentNode) now.replaceWith(el); mark(); return; }
      // closing: the holder shrinks to the icon's size, then the icon takes its place
      var box = holder, done = function () {
        if (!closing || closing.el !== el) return;
        closing = null;
        if (box.parentNode) box.replaceWith(el);
        mark();
      };
      box.addEventListener('transitionend', function ended(e) {
        if (e.target !== box || e.propertyName !== 'height') return;
        box.removeEventListener('transitionend', ended);
        done();
      });
      box.style.width = box.style.height = ICON + 'px';
      // the net under a transition that never ends (a hidden tab): later than the longest one may take
      var takes = Math.max.apply(null, getComputedStyle(box).transitionDuration.split(',').map(parseFloat)) * 1000 || 0;
      closing = { el: el, timer: setTimeout(done, Math.max(700, takes + 200)) };
    }
    me = { host: host, icon: icon, put: put, fit: fit, shown: function () { return shown; },
           isOpen: function () { return !!(holder && holder.parentNode) && !closing; },
           close: function () { if (how && how.close) how.close(); else if (icon()) put(icon()); } };
    panels.push(me);
    return me;
  };
})();

/* A drawer at the page's right edge, under the icon column: window.edgeDrawer(el, {min}).
 * It behaves as the sidebar of steps in the flow builder does (js/vocab-lab.js, which has
 * its own; this is the same behaviour for any other screen): the header folds it to its
 * icon, the folded one opens on a click anywhere, its left edge is pulled to size it, and
 * pulled narrower than its widest entry (`min` is a selector for them) it folds on release
 * and comes back later at the width it had. A panel of the icon column that opens lies over
 * the drawer and leaves it as it is; the drawer that opens closes the panel.
 * The body carries the state (data-drawer open / closed) and the width (--edge-drawer-w);
 * css/screen.css makes the room. A view that has no drawer hides it by its own rule. */
window.edgeDrawer = function (el, how) {
  var page = document.body, main = document.querySelector('.page > .main > .row > .body'), icons = document.querySelector('.page > .main > .row > .iconsright');
  var RAIL = 40, wide = el.offsetWidth || 240, pulled = 0, box = document.createElement('aside'), grip = document.createElement('div'), header = el.querySelector(':scope > .header');
  box.className = 'edge-drawer'; grip.className = 'edge-grip'; box.appendChild(el); box.appendChild(grip); main.appendChild(box);
  function isOpen() { return page.dataset.drawer === 'open'; }
  function width(w) { page.style.setProperty('--edge-drawer-w', Math.round(w) + 'px'); }
  function set(open) {
    page.dataset.drawer = open ? 'open' : 'closed';
    el.classList.toggle('sidebar-vocab--closed', !open); header.setAttribute('aria-expanded', String(open));
    if (open && window.iconPanels && window.iconPanels.anyOpen()) window.iconPanels.closeAll();
  }
  function least() {
    var cs = getComputedStyle(el), widest = 0;
    el.querySelectorAll(how.min).forEach(function (n) { widest = Math.max(widest, n.offsetWidth); });
    return Math.ceil(widest + parseFloat(cs.paddingLeft) + parseFloat(cs.paddingRight));
  }
  var narrow = 0;
  width(wide); set(window.innerWidth >= 1100);   // on a narrow window what is read comes first
  header.tabIndex = 0; header.setAttribute('role', 'button');
  el.addEventListener('click', function (e) { if (!isOpen()) set(true); else if (header.contains(e.target)) set(false); });
  header.addEventListener('keydown', function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); set(!isOpen()); } });
  grip.addEventListener('pointerdown', function (e) {
    if (e.button !== 0) return; e.preventDefault(); grip.setPointerCapture(e.pointerId);
    if (isOpen()) { wide = box.offsetWidth; narrow = least(); } page.classList.add('is-pulling');
  });
  grip.addEventListener('pointermove', function (e) {
    if (!page.classList.contains('is-pulling')) return;
    var r = main.getBoundingClientRect(); pulled = Math.max(RAIL, Math.min(r.right - e.clientX, r.width * 0.6));
    if (!isOpen()) { set(true); narrow = least(); }
    box.classList.toggle('is-folding', pulled < narrow); width(pulled);
  });
  function stop() {
    if (!page.classList.contains('is-pulling')) return;
    page.classList.remove('is-pulling'); box.classList.remove('is-folding');
    if (pulled && pulled < narrow) { set(false); width(wide); } else if (pulled) wide = pulled;
    pulled = 0;
  }
  grip.addEventListener('pointerup', stop); grip.addEventListener('pointercancel', stop);
  if (icons && 'ResizeObserver' in window) {   // under the last icon that shows; a panel that opens above lies over the drawer and leaves it where it is
    var under = function () { var last = Array.prototype.filter.call(icons.children, function (n) { return n.getClientRects().length; }).pop(); if (last && !icons.classList.contains('has-panel-open')) page.style.setProperty('--edge-drawer-top', Math.round(last.getBoundingClientRect().bottom - main.getBoundingClientRect().top + (parseFloat(getComputedStyle(icons).rowGap) || 0)) + 'px'); };
    var sizes = new ResizeObserver(under), entries = function () { sizes.disconnect(); sizes.observe(main); Array.prototype.forEach.call(icons.children, function (n) { sizes.observe(n); }); under(); };
    new MutationObserver(entries).observe(icons, { childList: true }); entries();
  }
  return { open: function () { set(true); }, close: function () { set(false); }, isOpen: isOpen };
};

/* sidebar-bucket: what a session keeps to hand - results put aside with a click, to be
 * looked at, saved under a name and brought back. It lives where the page draws the
 * bucket icon (.iconsright), in four forms:
 *
 *   closed, empty    the drawn icon trigger
 *   closed, filled   notify (the icon with the pulsing dot) - "something is in here"
 *   open             sidebar-bucket: one row per entry (thumb, name, cross), as high as
 *                    its entries; Save / Load / Clear on top; the header closes it
 *   save, load       sidebar-bucket--save (a name and Save) and sidebar-bucket--load (the
 *                    saved buckets: a click on one brings it back, its cross deletes it)
 *
 * The forms are the drawn ones, taken from the gallery when first needed; the drawn rows
 * are samples (the first is the pattern). An entry is a reference, not a copy:
 * {type, url, thumb, label, ref, source, added_at} - the format the pilot stores
 * (/bucket/save), with `ref`: the asset reference of the file (asset://store/name), which is
 * what a command needs to work on it. A row can be carried onto a drop zone (input-drop).
 * The entries stay with the tab (sessionStorage), so a reload keeps them.
 * window.bucket = { items(), add(item), has(url), remove(index), clear() }; "bucket-change"
 * on document says that the entries changed. */
(function () {
  var KEY = 'pilot_bucket', view = 'closed', forms = null, loading = null, panel = window.iconPanel('bucket', { close: function () { go('closed'); } }), host = panel.host;
  function items() { try { return JSON.parse(sessionStorage.getItem(KEY) || '[]') || []; } catch (e) { return []; } }
  // A bucket saved under one name of this machine (mora02.local) and opened under another
  // (its address, as a phone does through the tunnel): the same file, asked for here.
  function here(url) {
    try { var u = new URL(url); return location.port && u.port === location.port ? location.origin + u.pathname + u.search : url; }
    catch (e) { return url || ''; }
  }
  function keep(list) {
    try { sessionStorage.setItem(KEY, JSON.stringify(list)); } catch (e) { /* storage full or off: the bucket is the page's for now */ }
    render();
    document.dispatchEvent(new CustomEvent('bucket-change', { detail: { items: list } }));
  }
  function api(path, init) {
    if (typeof API_BASE === 'undefined') return Promise.reject(new Error('no pilot'));
    return fetch(API_BASE + path, init).then(function (r) { return r.json().catch(function () { return {}; }).then(function (d) { if (!r.ok) throw new Error(d.error || ('HTTP ' + r.status)); return d; }); });
  }
  // the drawn forms, once: the gallery holds every component as it is compiled
  function drawn() {
    if (forms) return Promise.resolve(forms);
    loading = loading || window.drawnDoc().then(function (doc) {
      var one = function (s) { return doc.querySelector(s); };
      forms = { open: one('.sidebar-bucket:not(.sidebar-bucket--save):not(.sidebar-bucket--load)'), save: one('.sidebar-bucket--save'),
                load: one('.sidebar-bucket--load'), notify: one('.notify'), error: one('.row-error') };
      ['open', 'save', 'load'].forEach(function (k) { window.drawnWidth(forms[k]); });
      return forms;
    });
    return loading;
  }
  var put = panel.put, fit = panel.fit;
  var rows = window.drawnRows;
  function say(el, text) {   // what went wrong, as the drawn error row above the buttons
    var sections = el.querySelector(':scope > .sections'); if (!sections) return;
    Array.prototype.slice.call(sections.querySelectorAll('.row-error')).forEach(function (r) { r.remove(); });
    if (!text || !forms.error) return;
    var row = forms.error.cloneNode(true), label = row.querySelector('.label');
    if (label) label.textContent = text;
    sections.insertBefore(row, sections.querySelector(':scope > [class*="row-trigger"]'));
    fit();
  }
  function render() {
    var at = host(); if (!at) return;
    var list = items();
    if (view === 'closed' && !list.length) { put(panel.icon()); return; }
    drawn().then(function (f) {
      if (view === 'closed') {
        if (!f.notify) return;
        var dot = window.drawnNews(f.notify, 'bucket');
        dot.dataset.bucket = 'closed';
        put(dot);
        return;
      }
      var form = f[view] || f.open; if (!form) return;
      var el = form.cloneNode(true);
      el.dataset.bucket = view;
      if (view === 'open') {
        var entries = el.querySelector('.list');
        if (entries) rows(entries, list, function (row, entry, i) {
          var thumb = row.querySelector('.static-thumb'), title = row.querySelector('.title');
          row.dataset.index = i;
          row.draggable = true;   // carried onto a drop zone of a command (input-drop takes it)
          if (thumb) thumb.style.backgroundImage = entry.thumb || (entry.type !== 'video' && entry.url) ? 'url("' + here(entry.thumb || entry.url).replace(/"/g, '%22') + '")' : 'none';
          if (title) { title.textContent = entry.label || entry.url.split('/').pop(); title.title = entry.url; }
        });
        // nothing to save or to clear in an empty bucket
        Array.prototype.forEach.call(el.querySelectorAll(':scope > .actions > .trigger'), function (t) {
          if (/^(save|clear)$/i.test(t.textContent.trim())) t.disabled = !list.length;
        });
      } else if (view === 'save') {
        var name = el.querySelector('.input-field'), hint = el.querySelector('.input > .label');
        if (hint) hint.textContent = 'Name...';
        put(el);
        if (name) name.focus();
        return;
      } else if (view === 'load') {
        var saved = el.querySelector('.list');
        if (saved) rows(saved, [], function () {});
        put(el);
        api('/bucket/list').then(function (d) {
          if (panel.shown() !== el || !saved) return;
          rows(saved, d.buckets || [], function (row, b) {
            var title = row.querySelector('.title'), meta = row.querySelector('.meta');
            row.dataset.saved = b.id;
            if (title) title.textContent = b.name || 'Untitled';
            if (meta) meta.textContent = (b.item_count || 0) + ' items \u00b7 ' + String(b.created_at || '').slice(0, 16).replace('T', ' ');
          });
          if (!(d.buckets || []).length) say(el, 'No saved buckets yet.');
          fit();
        }, function (err) { if (panel.shown() === el) say(el, 'The saved buckets could not be read (' + err.message + ').'); });
        return;
      }
      put(el);
    });
  }
  function go(to) { view = to; render(); }
  window.bucket = {
    items: items,
    has: function (url) { return items().some(function (it) { return it.url === url; }); },
    add: function (item) {
      var list = items();
      list.push({ type: item.type || 'image', url: item.url || '', thumb: item.thumb || '', label: item.label || '',
                  ref: item.ref || '', source: item.source || 'unknown', added_at: new Date().toISOString() });
      keep(list);
    },
    remove: function (index) { var list = items(); list.splice(index, 1); keep(list); },
    clear: function () { keep([]); }
  };
  document.addEventListener('click', function (e) {
    var at = host(); if (!at || !e.target.closest || !at.contains(e.target)) return;
    // closed: the icon (plain or with its dot) opens
    if (e.target.closest('.iconsright > .trigger[aria-label="bucket"], .iconsright > .notify[data-bucket]')) { go('open'); return; }
    var el = e.target.closest('.sidebar-bucket'); if (!el) return;
    if (e.target.closest('.sidebar-bucket > .header')) { go('closed'); return; }
    var t = e.target.closest('.trigger'), word = t ? t.textContent.trim().toLowerCase() : '';
    if (t && t.closest('.sidebar-bucket > .actions')) {
      if (word === 'clear') { window.bucket.clear(); go('open'); }
      else if (word === 'save') go(el.dataset.bucket === 'save' ? 'open' : 'save');
      else if (word === 'load') go(el.dataset.bucket === 'load' ? 'open' : 'load');
      return;
    }
    var row = e.target.closest('.list > .list-row');
    if (el.dataset.bucket === 'open' && row && t) { window.bucket.remove(+row.dataset.index); return; }   // the cross of an entry
    if (el.dataset.bucket === 'load' && row) {
      var id = row.dataset.saved;
      if (t) {   // the cross of a saved bucket: it is deleted where it is stored
        api('/bucket/' + encodeURIComponent(id), { method: 'DELETE' }).then(function () { if (panel.shown() === el) go('load'); },
          function (err) { say(el, 'Not deleted (' + err.message + ').'); });
      } else {   // the saved bucket takes the place of what is in the bucket now
        api('/bucket/' + encodeURIComponent(id)).then(function (d) {
          keep((d.items || []).map(function (it) { return { type: it.type || 'image', url: here(it.url), thumb: here(it.thumb), label: it.label || '', ref: it.ref || '', source: it.source || 'unknown', added_at: it.added_at || new Date().toISOString() }; }));
          go('open');
        }, function (err) { say(el, 'Not loaded (' + err.message + ').'); });
      }
      return;
    }
    if (t && word === 'cancel') { go('open'); return; }
    if (t && word === 'save' && el.dataset.bucket === 'save') saveAs(el);
  });
  function saveAs(el) {
    var field = el.querySelector('.input-field'), name = field ? field.value.trim() : '';
    if (!name) { say(el, 'Give the bucket a name.'); if (field) field.focus(); return; }
    api('/bucket/save', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name: name, items: items() }) })
      .then(function () { go('open'); }, function (err) { say(el, 'Not saved (' + err.message + ').'); });
  }
  document.addEventListener('dragstart', function (e) {
    var row = e.target.closest ? e.target.closest('.sidebar-bucket[data-bucket="open"] .list > .list-row') : null; if (!row) return;
    var entry = items()[+row.dataset.index]; if (!entry) return;
    e.dataTransfer.setData('application/x-bucket-item', JSON.stringify(entry));
    e.dataTransfer.effectAllowed = 'copy';
  });
  // Return in the name field saves, as its trigger does
  document.addEventListener('keydown', function (e) {
    var el = e.key === 'Enter' && e.target.closest ? e.target.closest('.sidebar-bucket[data-bucket="save"]') : null;
    if (el && e.target.classList.contains('input-field')) { e.preventDefault(); saveAs(el); }
  });
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', render); else render();
})();

/* sidebar-feedback: a word to the builders, from wherever one stands - something got in
 * the way, a bug, an idea. The feedback icon of the icon column opens the drawn form in
 * its place (iconPanel above): what kind and how bad (two pulldowns that carry their title
 * in the field: "Type: Bug"), what happened (the text), a picture of the page as it is
 * (Screenshot; it shows below the triggers once taken), Cancel and Send. The header closes
 * the form and keeps what was written; Cancel throws it away. Send writes a row where the
 * pilot keeps feedback (POST /feedback), with the page, the session and the model it
 * came from. What goes wrong is said in the form, as the drawn error row.
 * A pulldown starts on a value and shows it - what is sent is what stands there. */
(function () {
  var TYPES = [['stolperstein', 'Stumbling block'], ['bug', 'Bug'], ['ui-ux', 'UI / UX'], ['feature', 'Feature idea']];
  var LEVELS = [['low', 'Low'], ['medium', 'Medium'], ['high', 'High']];
  var panel = window.iconPanel('feedback', { close: function () { close(); } }), form = null, error = null, shot = '';
  function pulldowns() { return form ? Array.prototype.slice.call(form.querySelectorAll('.select-pulldown')) : []; }
  // a pulldown with its title in the field: the choices, and "<title>: <choice>" shown
  function dress(root, title, choices, start) {
    var menu = root.querySelector('.menu'), first = menu && menu.querySelector('.option'); if (!first) return;
    Array.prototype.slice.call(menu.querySelectorAll('.option')).slice(1).forEach(function (o) { o.remove(); });
    root.dataset.title = title;
    choices.forEach(function (c, i) {
      var option = i ? first.cloneNode(true) : first;
      if (i) menu.appendChild(option);
      option.dataset.value = c[0]; option.textContent = c[1];
    });
    choose(root, start);
  }
  function choose(root, value) {
    var option = Array.prototype.filter.call(root.querySelectorAll('.option'), function (o) { return o.dataset.value === value; })[0];
    if (!option) return;
    window.selectPulldownSet(root, option);
    root.dataset.value = value;
    root.querySelector('.value').textContent = root.dataset.title + ': ' + option.textContent;
  }
  function say(text) {
    var sections = form && form.querySelector(':scope > .sections'); if (!sections) return;
    Array.prototype.slice.call(sections.querySelectorAll('.row-error')).forEach(function (r) { r.remove(); });
    if (text && error) {
      var row = error.cloneNode(true), label = row.querySelector('.label');
      if (label) label.textContent = text;
      sections.insertBefore(row, sections.querySelector(':scope > [class*="row-trigger"]'));
    }
    panel.fit();
  }
  function preview() {   // the picture taken, below the triggers; no picture, no row
    var row = form && form.querySelector('.row-preview-full'), media = row && row.querySelector('.media'); if (!row) return;
    row.classList.toggle('is-hidden', !shot);
    if (media) media.style.cssText = shot ? 'background-image:url(' + shot + ');background-size:contain;background-repeat:no-repeat;background-position:center top' : '';
    panel.fit();
  }
  function reset() {
    if (!form) return;
    var field = form.querySelector('.input-field'), downs = pulldowns();
    if (field) { field.value = ''; field.dispatchEvent(new Event('input', { bubbles: true })); }
    if (downs[0]) choose(downs[0], TYPES[0][0]);
    if (downs[1]) choose(downs[1], LEVELS[1][0]);
    shot = '';
    say(''); preview();
  }
  function open() {
    if (form) { panel.put(form); return; }
    window.drawnDoc().then(function (doc) {
      var drawn = doc.querySelector('.sidebar-feedback'); if (!drawn) return;
      error = doc.querySelector('.row-error');
      form = window.drawnWidth(drawn).cloneNode(true);
      var downs = pulldowns();
      if (downs[0]) dress(downs[0], 'Type', TYPES, TYPES[0][0]);
      if (downs[1]) dress(downs[1], 'Severity', LEVELS, LEVELS[1][0]);
      preview();
      panel.put(form);
    });
  }
  function close() { var icon = panel.icon(); if (icon) panel.put(icon); }
  var canvasLib = null;
  function html2canvasLib() {   // loaded when first asked for: no page needs it otherwise
    canvasLib = canvasLib || new Promise(function (done, fail) {
      if (typeof window.html2canvas === 'function') { done(window.html2canvas); return; }
      var tag = document.createElement('script');
      // the -pro build: the plain one gives up on the colour functions this page is drawn with
      tag.src = 'js/vendor/html2canvas-pro.min.js';
      tag.onload = function () { done(window.html2canvas); };
      tag.onerror = function () { canvasLib = null; fail(new Error('the screenshot tool did not load')); };
      document.head.appendChild(tag);
    });
    return canvasLib;
  }
  var sprite = null;
  function iconSprite() {   // the icon file, read once: the picture cannot follow a <use> into another file
    sprite = sprite || fetch(new URL('icons/icons.svg', document.baseURI).href)
      .then(function (r) { return r.ok ? r.text() : ''; })
      .then(function (text) { return text ? new DOMParser().parseFromString(text, 'image/svg+xml') : null; })
      .catch(function () { return null; });
    return sprite;
  }
  function drawIcons(doc, icons) {   // in the copy the picture is taken of, each icon carries its own shapes
    if (!icons) return;
    Array.prototype.forEach.call(doc.querySelectorAll('svg > use'), function (use) {
      var ref = use.getAttribute('href') || use.getAttribute('xlink:href') || '', svg = use.parentNode;
      var symbol = ref.indexOf('#') < 0 ? null : icons.getElementById(ref.split('#')[1]);
      if (!symbol) return;
      var view = doc.defaultView, ink = view ? view.getComputedStyle(svg).color : '';
      ['viewBox', 'fill', 'stroke'].forEach(function (name) {
        if (symbol.hasAttribute(name)) svg.setAttribute(name, symbol.getAttribute(name));
      });
      if (ink) svg.style.color = ink;   // currentColor has nothing to inherit from once the icon is a picture
      Array.prototype.forEach.call(symbol.childNodes, function (node) { svg.insertBefore(doc.importNode(node, true), use); });
      svg.removeChild(use);
    });
  }
  function capture() {
    var at = panel.host(); if (!at) return;
    say('');
    Promise.all([html2canvasLib(), iconSprite()]).then(function (got) {
      at.style.visibility = 'hidden';   // the page as it is without the form and the icons over it
      var phone = window.phone && window.phone.on();   // what is pushed out at the sides is not part of the picture
      return got[0](document.body, { width: phone ? window.innerWidth : undefined, height: phone ? window.innerHeight : undefined, scale: 1, useCORS: true, logging: false, backgroundColor: '#000',
        onclone: function (doc) { if (window.phone) window.phone.still(doc); drawIcons(doc, got[1]); } });
    }).then(function (canvas) {
      at.style.visibility = '';
      shot = canvas.toDataURL('image/jpeg', 0.85);
      preview();
    }, function (err) {
      at.style.visibility = '';
      say('The screenshot could not be taken (' + (err && err.message ? err.message : err) + ').');
    });
  }
  function send(trigger) {
    var field = form.querySelector('.input-field'), text = field ? field.value.trim() : '', downs = pulldowns();
    if (!text) { say('Describe what happened.'); if (field) field.focus(); return; }
    if (typeof API_BASE === 'undefined') { say('No pilot to send it to.'); return; }
    var sid = ''; try { sid = sessionStorage.getItem('pilot_next_sid') || ''; } catch (e) { sid = ''; }
    if (sid === 'undefined' || sid === 'null') sid = '';   // a session that never came about
    var model = document.querySelector('.llm-switcher .select-switch-option[aria-checked="true"]');
    var page = [document.body.dataset.screen, document.body.dataset.view].filter(Boolean).join(' / ');
    trigger.disabled = true;
    fetch(API_BASE + '/feedback', { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ type: (downs[0] && downs[0].dataset.value) || TYPES[0][0], severity: (downs[1] && downs[1].dataset.value) || LEVELS[1][0],
                             description: text, page: page, session_id: sid, model: model ? model.textContent.trim() : '', screenshot: shot || undefined }) })
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (d) { if (!r.ok || d.success === false) throw new Error(d.error || ('HTTP ' + r.status)); }); })
      .then(function () { trigger.disabled = false; reset(); close(); },
            function (err) { trigger.disabled = false; say('Not sent (' + err.message + ').'); });
  }
  document.addEventListener('pulldown-change', function (e) {
    var root = form && e.target.closest ? e.target.closest('.sidebar-feedback .select-pulldown') : null;
    if (root && form.contains(root)) choose(root, e.detail.value);
  });
  document.addEventListener('click', function (e) {
    var at = panel.host(); if (!at || !e.target.closest || !at.contains(e.target)) return;
    if (e.target.closest('.iconsright > .trigger[aria-label="feedback"]')) { open(); return; }
    var el = e.target.closest('.sidebar-feedback'); if (!el) return;
    if (e.target.closest('.sidebar-feedback > .header')) { close(); return; }
    var t = e.target.closest('.trigger'), word = t ? t.textContent.trim().toLowerCase() : '';
    if (word === 'screenshot') capture();
    else if (word === 'cancel') { reset(); close(); }
    else if (word === 'send') send(t);
  });
})();

/* sidebar-inbox: the runs that wait for a person. The inbox icon of the icon column opens
 * the drawn panel in its place: one row per run, as the bucket's are - a picture of what is
 * to be approved, the flow's name and what is asked. A click opens the run on the flows
 * screen, where it is decided; "See all" leads to that screen's list (flows.html#inbox).
 * The drawn rows are the bucket's: its buttons mean nothing here and are left out.
 *
 * window.inboxItems() reads what waits, longest first (GET /inbox): the pilot's items, each
 * with `made`, the last thing its run made before it stopped: {url, type} or {text}.
 * window.inboxFace(el, item) puts that picture into a drawn thumb.
 *
 * While something waits, the closed icon is the drawn notify, as the bucket's is when it
 * holds something. How many wait is asked when a page opens, when one comes back to it,
 * every half minute while it is looked at, and after a decision (window.inboxNews());
 * "inbox-change" on document says that the number changed. */
(function () {
  var panel = window.iconPanel('inbox', { close: function () { close(); } }), runs = {};
  function here(url) {   // a file of this machine under the name the page was opened by (as the bucket does)
    try { var u = new URL(url); return location.port && u.port === location.port ? location.origin + u.pathname + u.search : url; }
    catch (e) { return url || ''; }
  }
  function json(path) { return fetch(API_BASE + path).then(function (r) { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); }); }
  window.inboxItems = function () {
    return json('/inbox').then(function (d) {
      count((d.items || []).length);
      return Promise.all((d.items || []).map(function (item) {
        if (!item.run_id) return item;
        // a run may stop more than once: what it made is asked for once per stop
        var key = item.run_id + ' ' + (item.resume_token || '');
        runs[key] = runs[key] || json('/sr/pipeline/run/' + encodeURIComponent(item.run_id)).then(function (run) {
          var last = (run.steps || []).filter(function (s) { return s.url || (typeof s.out === 'string' && s.out); }).pop();
          return !last ? null : last.url ? { url: here(last.url), type: last.out_type || '' } : { text: last.out };
        }).catch(function () { delete runs[key]; return null; });   // no picture is no reason to hide the entry
        return runs[key].then(function (made) { return Object.assign({}, item, { made: made }); });
      }));
    });
  };
  window.inboxFace = function (el, item) {
    if (!el) return;
    var made = item.made || {}, film = made.url && (made.type === 'video' || /\.(mp4|webm|mov)$/i.test(made.url));
    el.textContent = '';
    el.style.backgroundImage = made.url && !film && /^(image|gif|)$/.test(made.type) ? 'url("' + made.url.replace(/"/g, '%22') + '")' : 'none';
    if (!film) return;
    var v = document.createElement('video'); v.muted = true; v.playsInline = true; v.preload = 'metadata'; v.src = made.url + '#t=0.5'; v.tabIndex = -1;
    v.style.cssText = 'width:100%;height:100%;object-fit:contain;display:block';
    el.appendChild(v);
  };
  // the number the tab knew last stands until the answer comes: no dot that blinks on every page
  var KEEP = 'inbox_waiting', waits = 0;
  try { waits = +sessionStorage.getItem(KEEP) || 0; } catch (e) { /* storage off: it starts at none */ }
  window.inboxWaits = function () { return waits; };
  function close() {
    var icon = panel.icon(); if (!icon) return;
    if (!waits) { panel.put(icon); return; }
    var was = panel.shown();
    window.drawnDoc().then(function (doc) {
      var notify = doc.querySelector('.notify');
      if (panel.shown() !== was) return;   // opened, or put back, meanwhile
      if (!notify || !waits) { panel.put(icon); return; }
      var dot = window.drawnNews(notify, 'inbox'); dot.dataset.inbox = 'closed'; panel.put(dot);
    });
  }
  function count(n) {
    if (n === waits) return;
    waits = n;
    try { sessionStorage.setItem(KEEP, String(n)); } catch (e) { /* storage off */ }
    if (!panel.isOpen()) close();
    document.dispatchEvent(new CustomEvent('inbox-change', { detail: { waits: n } }));
  }
  window.inboxNews = function () {
    if (typeof API_BASE === 'undefined' || !panel.host()) return Promise.resolve();
    return json('/inbox').then(function (d) { count((d.items || []).length); }).catch(function () { /* not reached: what was known stays */ });
  };
  function say(el, row, text) {
    var label = row && row.querySelector('.label'); if (!label) return;
    label.textContent = text; el.querySelector(':scope > .sections').appendChild(row); panel.fit();
  }
  function lead(to) {
    close();
    if (document.body.dataset.screen !== 'flows') { location.href = 'next/flows.html' + to; return; }
    // the run that is open already: its address does not change, what is asked is brought into view all the same
    if (location.hash === to) window.dispatchEvent(new Event('hashchange')); else location.hash = to;
  }
  function open() {
    window.drawnDoc().then(function (doc) {
      var drawn = doc.querySelector('.sidebar-inbox'); if (!drawn) return;
      var el = window.drawnWidth(drawn).cloneNode(true), list = el.querySelector('.list'), error = doc.querySelector('.row-error');
      if (error) error = error.cloneNode(true);
      if (list) window.drawnRows(list, [], function () {});   // the samples never show
      panel.put(el);
      if (!list || typeof API_BASE === 'undefined') return;
      window.inboxItems().then(function (items) {
        if (panel.shown() !== el) return;
        window.drawnRows(list, items, function (row, item) {
          var title = row.querySelector('.title'), asks = document.createElement('span');
          row.querySelectorAll('.ico-drag, .input-value, .board').forEach(function (n) { n.remove(); });
          window.inboxFace(row.querySelector('.static-thumb'), item);
          asks.className = 'asks typo-meta'; asks.textContent = item.prompt || '';
          if (title) { title.textContent = item.title || 'Untitled'; if (item.prompt) title.appendChild(asks); row.title = item.prompt || ''; }
          if (item.run_id) row.dataset.run = item.run_id;
        });
        panel.fit();
      }).catch(function (err) { if (panel.shown() === el) say(el, error, 'The inbox could not be read (' + err.message + ').'); });
    });
  }
  document.addEventListener('click', function (e) {
    var at = panel.host(); if (!at || !e.target.closest || !at.contains(e.target)) return;
    if (e.target.closest('.iconsright > .trigger[aria-label="inbox"], .iconsright > .notify[data-inbox]')) { open(); return; }
    if (e.target.closest('.sidebar-inbox > .header')) { close(); return; }
    var t = e.target.closest('.sidebar-inbox > .actions > .trigger');
    if (t && t.textContent.trim().toLowerCase() === 'see all') { lead('#inbox'); return; }
    var row = e.target.closest('.sidebar-inbox .list-row[data-run]');
    if (row) lead('#run=' + encodeURIComponent(row.dataset.run));
  });
  if (!panel.icon()) return;   // a page without the icon column
  if (waits) close();
  window.inboxNews();
  document.addEventListener('visibilitychange', function () { if (!document.hidden) window.inboxNews(); });
  setInterval(function () { if (!document.hidden) window.inboxNews(); }, 30000);
})();

/* The sessions in the sidebar (list--sessions): the saved chats, the one last written to
 * first, as many as fit between the menu and the footer - the drawing holds a few rows
 * as a pattern, the first of them is the one every row is made from. A click opens the
 * chat: on the chat screen in place, from any other screen by going there (the chat
 * screen opens the session its tab holds). The open one is the current page of the
 * list (aria-current, as the compiled CSS styles it). Titles come from the pilot
 * (GET /sessions); a chat nobody has written in yet is not in the list. */
(function () {
  var list = document.querySelector('.sidebar .list--sessions .list--nav-text');
  var pattern = list && list.querySelector('.nav-text');
  if (!pattern || typeof API_BASE === 'undefined') return;
  var menu = list.closest('.menu'), spacer = menu && menu.querySelector(':scope > .spacer');
  var onChat = document.body.dataset.screen === 'chat';
  var sessions = [], rows = [];
  pattern = pattern.cloneNode(true);
  while (list.firstChild) list.removeChild(list.firstChild);   // the pattern rows say nothing true

  function held() {
    var id = ''; try { id = sessionStorage.getItem('pilot_next_sid') || ''; } catch (e) { id = ''; }
    return id === 'undefined' || id === 'null' ? '' : id;
  }
  /* How many rows fit: the spacer below the lists is what is free when no row is shown;
   * rows are added while their heights (a long title wraps) and the gaps stay within it.
   * One row is always shown: a list that hides its only entry tells nothing. */
  function fit() {
    if (!rows.length) return;
    var expander = list.closest('.view-expander');
    if (!spacer || (expander && !expander.classList.contains('is-open')) || !list.offsetParent && !rows[0].offsetParent) {
      rows.forEach(function (row) { row.classList.remove('is-hidden'); });   // not on show: nothing to measure against
      return;
    }
    rows.forEach(function (row) { row.classList.add('is-hidden'); });
    var free = spacer.getBoundingClientRect().height;
    rows.forEach(function (row) { row.classList.remove('is-hidden'); });
    var gap = parseFloat(getComputedStyle(list).rowGap) || 0, used = 0, shown = 0;
    var heights = rows.map(function (row) { return row.getBoundingClientRect().height; });
    for (var i = 0; i < rows.length; i++) {
      var need = heights[i] + (i ? gap : 0);
      if (i && used + need > free) break;
      used += need; shown = i + 1;
    }
    rows.forEach(function (row, n) { row.classList.toggle('is-hidden', n >= shown); });
  }
  function mark() {
    var now = onChat ? held() : '';
    rows.forEach(function (row) {
      if (now && row.dataset.sid === now) row.setAttribute('aria-current', 'page'); else row.removeAttribute('aria-current');
    });
  }
  function draw() {
    while (list.firstChild) list.removeChild(list.firstChild);
    rows = sessions.map(function (s) {
      var row = pattern.cloneNode(true), label = row.querySelector('.label');
      row.dataset.sid = s.session_id;
      row.setAttribute('href', 'next/chat.html');   // the screens set <base href="../">: a link is read from the UI's root
      if (label) label.textContent = s.title || 'New chat';
      list.appendChild(row);
      return row;
    });
    mark(); fit();
  }
  /* The list as the tab last knew it stands at once, before the page is first painted: read
   * anew on every page it was empty for a moment, and the menu jumped (user 2026-12-23). */
  var KEEP = 'sidebar_sessions', known = '';
  function take(rows) {
    var text = JSON.stringify(rows.map(function (s) { return { session_id: s.session_id, title: s.title }; }));
    if (text === known) { mark(); return; }   // nothing new: the rows on show stay
    known = text; sessions = JSON.parse(text); draw();
    try { sessionStorage.setItem(KEEP, text); } catch (e) { /* storage off: the list comes with the answer */ }
  }
  function load() {
    return fetch(API_BASE + '/sessions?limit=50')
      .then(function (r) { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); })
      .then(function (d) { take((d.sessions || []).filter(function (s) { return s.session_id; })); })
      .catch(function () { /* the pilot or its table is away: the list stays as it is, the chat itself still works */ });
  }
  window.sidebarSessionsRefresh = load;   // the chat calls it when a session was written to or opened

  list.addEventListener('click', function (e) {
    var row = e.target.closest('.nav-text'); if (!row || !row.dataset.sid) return;
    if (!onChat) {   // the chat screen opens what its tab holds: say which, then go there by the link
      try { sessionStorage.setItem('pilot_next_sid', row.dataset.sid); } catch (err) {}
      return;
    }
    e.preventDefault();
    if (row.dataset.sid === held() || !window.chatOpenSession) return;
    window.chatOpenSession(row.dataset.sid).then(function (ok) { if (ok) mark(); });
  });
  var again = null;
  function later() { clearTimeout(again); again = setTimeout(fit, 260); }   // after a fold has run its transition
  window.addEventListener('resize', later);
  document.addEventListener('click', function (e) {
    if (e.target.closest && e.target.closest('.sidebar .view-expander > .header, .sidebar > .collapse .trigger')) later();
  });
  try { var last = JSON.parse(sessionStorage.getItem(KEEP) || '[]'); if (last && last.length) take(last); } catch (e) { /* not ours */ }
  load();
})();

/* The menu of the sidebar. An entry is known by its word, as the drawing names it:
 *   "New Chat" (or "Chat")  a new chat - the chat screen has no content of its own, it
 *                           always shows one chat: a new one from here, a kept one from
 *                           the list of sessions below. On the chat screen it starts in
 *                           place; from another screen it goes there with no session held.
 *   "Flows", "Agents", "Library"  its screen; the entry of the screen one is on is the current page
 *                           ("New Chat" on the chat screen, whichever chat is open there).
 * An entry whose screen is not built yet is disabled: it looks it and goes nowhere (a bare
 * "#" would leave the screen, the screens read their links from the UI's root). */
(function () {
  var SCREENS = { 'flows': 'next/flows.html', 'library': 'next/library.html', 'agents': 'next/agents.html', 'settings': 'next/dashboard.html' };
  var NEW_CHAT = { 'new chat': true, 'chat': true };
  var screen = document.body.dataset.screen || '';
  document.querySelectorAll('.sidebar > .menu .nav-menu').forEach(function (entry) {
    var label = entry.querySelector('.label'), word = (label ? label.textContent : '').trim().toLowerCase();
    if (!word) {   // drawn folded, an entry has only its icon: it is called like the entry
      var use = entry.querySelector('.icon use'); word = use ? (use.getAttribute('href') || '').split('#').pop() : '';
      if (word) entry.setAttribute('aria-label', word.charAt(0).toUpperCase() + word.slice(1));
    }
    if (NEW_CHAT[word]) { entry.setAttribute('href', 'next/chat.html'); entry.dataset.action = 'new-chat'; if (screen === 'chat') entry.setAttribute('aria-current', 'page'); }
    else if (SCREENS[word]) {
      entry.setAttribute('href', SCREENS[word]);
      if (word === screen || (word === 'settings' && screen === 'dashboard')) entry.setAttribute('aria-current', 'page');
    } else entry.setAttribute('aria-disabled', 'true');
  });
  // "Show all" above the list of the last sessions: its own page. The only button of that
  // list, so it is not looked up by its words - they are Penpot's and changed once already.
  var every = document.querySelector('.sidebar .list--sessions .trigger');
  if (every) {
    if (screen === 'sessions') every.setAttribute('aria-current', 'page');
    every.addEventListener('click', function () { if (screen !== 'sessions') location.href = new URL('next/sessions.html', document.baseURI).href; });
  }
  document.addEventListener('click', function (e) {
    var entry = e.target.closest && e.target.closest('.sidebar .nav-menu[data-action="new-chat"]');
    if (!entry) return;
    if (screen === 'chat' && window.chatNew) { e.preventDefault(); window.chatNew(); return; }
    try { sessionStorage.removeItem('pilot_next_sid'); } catch (err) {}   // the chat screen then starts a new one
  });
})();

/* Pixel animations (js/pixel-player.js, data in pixel/): a page that names one on an
 * element (data-pix) or shows a part the index maps to one (pixel/index.json "use": the
 * loader) gets the player. It is fetched from here because every page of the UI loads
 * this file, and the compiled screens' script tags are the compiler's to write. A page
 * without animations pays one small request for the index and nothing else. */
(function () {
  if (window.pixelPlayer || !document.body) return;
  var me = document.currentScript && document.currentScript.src;
  var ui = me ? me.replace(/js\/base\.js.*$/, '') : '';
  // The frame's pictures (menu, logo, the icons at the right) as they were last drawn, before
  // the first paint: without them every page showed the drawn icons for a moment and then the
  // pictures. The player puts the living ones in their place (keepEarly in js/pixel-player.js).
  try {
    var early = JSON.parse(localStorage.getItem('pix-early') || '{}');
    var known = function (key) { return Object.prototype.hasOwnProperty.call(early, key) ? early[key] : ''; };
    var put = function (before, cls, style, html) {
      var span = document.createElement('span');
      span.setAttribute('class', cls + ' pix-early'); span.setAttribute('aria-hidden', 'true');
      span.style.cssText = style; span.innerHTML = html;
      before.parentNode.insertBefore(span, before);
    };
    var dress = function (svg) {
      if (svg.dataset.pixTaken || svg.classList.contains('pix') || svg.style.display === 'none') return;   // it has its picture
      var use = svg.querySelector('use'), name = use && (use.getAttribute('href') || '').split('#')[1];
      var html = name && (svg.closest('[aria-current], [aria-expanded="true"]') && known(name + '+chosen') || known(name)); if (!html) return;
      put(svg, svg.getAttribute('class') + ' pix-icon', 'display:inline-flex;align-items:center;justify-content:center;box-sizing:border-box', html);
      svg.style.display = 'none';
    };
    document.querySelectorAll('.sidebar svg.ico, .iconsright svg.ico').forEach(dress);
    // the same for a part that comes into the icon column later (a panel's header, the icon with its dot)
    window.pixEarly = function (el) {
      try { early = JSON.parse(localStorage.getItem('pix-early') || '{}'); } catch (e) { return; }
      el.querySelectorAll('svg.ico').forEach(dress);
    };
    var head = document.querySelector('.sidebar > .menu > .header'), logo = head && known(head.closest('.sidebar').classList.contains('sidebar--collapsed') ? 'logo+on' : 'logo+off');
    if (logo && head.firstElementChild) {
      if (getComputedStyle(head).position === 'static') head.style.position = 'relative';
      Array.prototype.forEach.call(head.children, function (c) { c.style.display = 'none'; });
      put(head.firstElementChild, '', 'display:contents', logo);
    }
  } catch (e) { /* nothing kept: the icons show until the pictures are there */ }
  function player() {
    if (window.pixelPlayer || player.on) return; player.on = true;
    var s = document.createElement('script');
    s.src = ui + 'js/pixel-player.js';
    document.head.appendChild(s);
  }
  // a browser that has shown pictures before gets the player at once, the index comes beside it
  var before = ''; try { before = localStorage.getItem('pix-early') || ''; } catch (e) { /* asked below */ }
  if (before) { player(); return; }
  fetch(ui + 'pixel/index.json', { cache: 'no-store' }).then(function (r) { return r.ok ? r.json() : null; }).then(function (ix) {
    // an animation may stand for an icon of its name or for a part named in `use`: both come and go with the page
    if (ix && (ix.animations || []).length) player();
  }).catch(function () {});
})();
