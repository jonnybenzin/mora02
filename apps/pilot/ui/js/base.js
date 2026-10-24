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
