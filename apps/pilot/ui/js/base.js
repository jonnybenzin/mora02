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
 * this script only moves those classes and the aria state. */
(function () {
  function closeAll(except) {
    document.querySelectorAll('.select-pulldown.is-open').forEach(function (el) {
      if (el !== except) { el.classList.remove('is-open'); el.querySelector('.field').setAttribute('aria-expanded', 'false'); }
    });
  }
  function choose(root, opt) {
    root.querySelectorAll('.option').forEach(function (o) { o.classList.remove('is-selected'); o.setAttribute('aria-selected', 'false'); });
    opt.classList.add('is-selected'); opt.setAttribute('aria-selected', 'true');
    root.querySelector('.value').textContent = opt.textContent;
    root.classList.add('is-filled');
    closeAll(); root.querySelector('.field').focus();
  }
  function focusOpt(root, dir) {
    var opts = Array.prototype.filter.call(root.querySelectorAll('.option'), function (o) { return !o.classList.contains('is-disabled'); });
    var i = opts.findIndex(function (o) { return o.classList.contains('is-focus'); });
    opts.forEach(function (o) { o.classList.remove('is-focus'); });
    i = i < 0 ? (dir > 0 ? 0 : opts.length - 1) : Math.max(0, Math.min(opts.length - 1, i + dir));
    if (opts[i]) opts[i].classList.add('is-focus');
  }
  document.addEventListener('click', function (e) {
    var opt = e.target.closest('.select-pulldown .option');
    if (opt && !opt.classList.contains('is-disabled')) { choose(opt.closest('.select-pulldown'), opt); return; }
    var field = e.target.closest('.select-pulldown .field');
    if (field && !field.disabled) {
      var root = field.closest('.select-pulldown'); var open = !root.classList.contains('is-open');
      closeAll(root); root.classList.toggle('is-open', open); field.setAttribute('aria-expanded', String(open));
      return;
    }
    closeAll();
  });
  document.addEventListener('keydown', function (e) {
    var root = e.target.closest && e.target.closest('.select-pulldown'); if (!root) return;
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
    if (!animate) ind.style.transition = 'none';
    ind.style.left = sel.offsetLeft + 'px'; ind.style.width = sel.offsetWidth + 'px';
    bar.classList.add('has-indicator');
    if (!animate) { void ind.offsetWidth; ind.style.transition = ''; }
  }
  function select(tab) {
    var bar = tab.closest('.view-tabs');
    bar.querySelectorAll('.view-tab').forEach(function (t) { t.setAttribute('aria-selected', 'false'); });
    tab.setAttribute('aria-selected', 'true'); place(bar, true);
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
})();

/* A link that is disabled (aria-disabled) looks it and must act it: no navigation,
 * no focus. Anchors have no disabled attribute, so this is the one place it lives. */
document.addEventListener('click', function (e) {
  var a = e.target.closest('a[aria-disabled=true]'); if (a) { e.preventDefault(); e.stopPropagation(); }
}, true);

/* view-tooltip: any element with data-tooltip gets the page's one tooltip box above it,
 * on hover, on keyboard focus, and after a long press on a touch screen. The compiled
 * CSS gives the box its look and its fade; this only fills and places it. */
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
