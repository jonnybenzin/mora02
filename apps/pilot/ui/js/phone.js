/* The screens on a phone (Penpot: page "06 mobile"). Hand-written; the look is in
 * css/phone.css, which reads one class: html.is-phone. This file sets that class (one
 * place for the breakpoint) and adds the three things a phone needs and the desktop
 * drawing does not hold:
 *
 *   the bar      at the left the menu's icon and the logo, at the right the icons the
 *                screen has in its column (bucket, inbox, feedback), one by one, and in a
 *                builder the steps. The menu opens the sidebar, an icon its own panel;
 *                either takes the whole width and pushes the page out at the other side.
 *                The icon turns into a cross and leads back; another icon changes over.
 *   the header   a screen's own header is as high as what stands in it here, so it is
 *                measured (--phone-header-h) instead of taken from the drawing
 *   the builder  a button that leads to the steps, and the place a carried step is dropped
 *                on to remove it (js/vocab-lab.js asks window.phone for both)
 *
 * window.phone: on() - are we on a phone; side() - '', 'left' or 'right'; open(what) -
 * 'left', or the name of an icon at the right ('bucket', 'feedback', 'steps'); close();
 * still(doc) - a copy of the page with nothing open, for a picture of it; step(el) - a step was added, show it; carrying(bool) - a step is being carried;
 * over(x, y) - is that point on the place that removes. */
(function () {
  var NARROW = '(max-width: 768px), (max-height: 500px) and (pointer: coarse)';
  var root = document.documentElement, query = window.matchMedia(NARROW);
  var page = document.querySelector('body.screen > .page');
  if (!page) return;
  var sidebar = page.querySelector(':scope > .sidebar'), bodyBox = page.querySelector(':scope > .main > .row > .body'), icons = page.querySelector(':scope > .main > .row > .iconsright');
  var bar, left, rights = {}, add, remove, side = '', what = '';

  var FACES = { steps: 'vocab', outputs: 'agentoutput-pix' };   // where the icon is not called as the entry

  function on() { return root.classList.contains('is-phone'); }
  function icon(name) { return '<svg class="ico" aria-hidden="true"><use href="icons/icons.svg#' + name + '"/></svg>'; }
  function button(cls, name, label, act) {
    var b = document.createElement('button');
    b.type = 'button'; b.className = 'prim-reset trigger trigger--iconbox ' + cls;
    b.innerHTML = icon(name); b.setAttribute('aria-label', label);
    b.addEventListener('click', act);
    return b;
  }
  function face(b, name, label, open) {
    b.querySelector('use').setAttribute('href', 'icons/icons.svg#' + name);
    b.setAttribute('aria-label', label); b.setAttribute('aria-expanded', String(open));
  }

  function build() {
    bar = document.createElement('div'); bar.className = 'phone-bar';
    left = button('phone-left', 'menu', 'menu', function () { go(what === 'left' ? '' : 'left'); });
    var logo = document.createElement('span'); logo.className = 'phone-logo'; logo.setAttribute('aria-hidden', 'true');
    var group = document.createElement('div'); group.className = 'phone-icons';
    bar.append(left, logo, group);
    var names = icons ? Array.prototype.map.call(icons.querySelectorAll(':scope > .trigger'), function (t) { return t.getAttribute('aria-label'); }) : [];
    if (document.body.dataset.screen === 'agents' && names.indexOf('outputs') < 0) names.push('outputs');   // js/screen-agents.js puts it into the column
    names.concat('steps').forEach(function (name) {
      rights[name] = button('phone-' + name, FACES[name] || name, name, function () { go(what === name ? '' : name); });
      group.appendChild(rights[name]);
    });
    document.body.insertBefore(bar, page);
  }
  var PANELS = { bucket: 1, inbox: 1, feedback: 1, outputs: 1 };

  /* The menu, one of the panels, or the page. What is out of sight is out of reach too
     (css: visibility), so the focus goes with the page. */
  function go(to) {
    if (!on() || to === what) return;
    if (to && to !== 'left' && (!rights[to] || rights[to].disabled)) return;
    what = to; side = !to ? '' : to === 'left' ? 'left' : 'right';
    if (side) root.dataset.side = side; else delete root.dataset.side;
    if (side === 'right') root.dataset.what = to;   // stays while the page comes back: what leaves keeps its look
    faces();
    if (document.activeElement && document.activeElement !== document.body && !bar.contains(document.activeElement)) document.activeElement.blur();
    if (to === 'steps') steps(); else if (PANELS[to]) panel(to, 6);
  }
  function faces() {
    face(left, what === 'left' ? 'close' : 'menu', what === 'left' ? 'close the menu' : 'menu', what === 'left');
    Object.keys(rights).forEach(function (n) { var open = what === n; face(rights[n], open ? 'close' : FACES[n] || n, open ? 'close ' + n : n, open); });
  }
  function shown(name) { return icons.querySelector(':scope > .panel-holder > .sidebar-' + name); }
  // The panel is opened by its own icon, which the column still holds out of sight. While
  // another panel folds, its icon is not back yet: asked again a moment later.
  function panel(name, more) {
    if (what !== name || (shown(name) && window.iconPanels.anyOpen())) return;
    var t = icons.querySelector(':scope > .trigger[aria-label="' + name + '"], :scope > .notify .trigger[aria-label="' + name + '"]');
    if (t) t.click(); else if (more) setTimeout(function () { panel(name, more - 1); }, 80);
  }
  function steps() {
    if (window.iconPanels) window.iconPanels.closeAll();
    var drawer = bodyBox.querySelector('.edge-drawer > .sidebar-vocab');
    if (drawer && document.body.dataset.drawer === 'closed') drawer.click();
    if (bodyBox.dataset.vocabs === 'closed') bodyBox.dataset.vocabs = 'open';
  }
  // the steps belong to a builder that is being built in
  function offer() { if (rights.outputs) rights.outputs.hidden = document.body.dataset.view !== 'chat'; rights.steps.hidden = document.body.dataset.view !== 'builder' || bodyBox.dataset.run === 'on' || !bodyBox.querySelector('.edge-drawer, .lab-vocabs'); }

  // the bucket holds something, a run waits in the inbox: the drawn dot, on the bar's icon as well
  function dot() {
    if (rights.bucket) rights.bucket.classList.toggle('has-news', !!(window.bucket && window.bucket.items().length));
    if (rights.inbox) rights.inbox.classList.toggle('has-news', !!(window.inboxWaits && window.inboxWaits()));
  }

  function say(name, px) { if (document.body.style.getPropertyValue(name) !== px + 'px') document.body.style.setProperty(name, px + 'px'); }

  /* the header of the view on show: as high as it is, nothing when nothing stands in it */
  function measure() {
    if (!on() || !bodyBox) return;
    var h = 0;
    bodyBox.querySelectorAll(':scope > .header').forEach(function (head) {
      if (!head.offsetParent) return;
      var full = Array.prototype.some.call(head.children, function (c) { return c.offsetHeight > 0 && c.offsetWidth > 0 && (c.textContent.trim() || c.querySelector('svg, input')); });
      if (head.classList.contains('is-empty') === full) head.classList.toggle('is-empty', !full);   // only a change: this very function watches the class
      if (full) h = head.offsetHeight;
    });
    say('--phone-header-h', h);
    var foot = bodyBox.querySelector(':scope > .footer .chat-composer');
    say('--phone-footer-h', foot ? foot.offsetHeight : 0);
    offer();
  }

  function builder() {
    if (add || document.body.dataset.view !== 'builder' || document.body.dataset.screen !== 'flows') return;
    add = document.createElement('button');
    add.type = 'button'; add.className = 'prim-reset trigger trigger--iconlabel tone-blue typo-btn phone-add';
    add.innerHTML = icon('plus') + '<span class="label">Add step</span>';
    add.addEventListener('click', function () { go('steps'); });
    remove = document.createElement('div');
    remove.className = 'phone-remove typo-body-strong'; remove.innerHTML = icon('trash') + '<span>Drop here to remove</span>';
    bodyBox.append(add, remove);
  }

  build();
  function follow() {
    root.classList.toggle('is-phone', query.matches);
    if (!query.matches && side) { side = what = ''; delete root.dataset.side; delete root.dataset.what; faces(); }
    if (window.masonryLayout) document.querySelectorAll('.masonry').forEach(window.masonryLayout);
    measure();
  }
  query.addEventListener('change', follow);
  follow(); dot();

  document.addEventListener('bucket-change', dot);
  document.addEventListener('inbox-change', dot);
  if (icons) {
    // a panel that is closed from inside (its header, Cancel, a feedback that was sent) leads back to the page
    icons.addEventListener('click', function (e) { if (on() && e.isTrusted && e.target.closest('.panel-holder > * > .header')) go(''); }, true);
    new MutationObserver(function () { if (PANELS[what] && !window.iconPanels.anyOpen() && icons.querySelector(':scope > .trigger[aria-label="' + what + '"], :scope > .notify .trigger[aria-label="' + what + '"]')) setTimeout(function () { if (PANELS[what] && !window.iconPanels.anyOpen()) go(''); }, 0); }).observe(icons, { childList: true });
  }
  new MutationObserver(function () { builder(); requestAnimationFrame(measure); }).observe(document.body, { attributes: true, attributeFilter: ['data-view'] });
  if (bodyBox) new MutationObserver(offer).observe(bodyBox, { childList: true, attributes: true, attributeFilter: ['data-run'] });
  if ('ResizeObserver' in window) {
    var sizes = new ResizeObserver(measure);
    if (bodyBox) bodyBox.querySelectorAll(':scope > .header, :scope > .header > *').forEach(function (h) { sizes.observe(h); });
    var composer = bodyBox && bodyBox.querySelector(':scope > .footer .chat-composer'); if (composer) sizes.observe(composer);
  }
  // a header is filled by its screen, after its data came
  if (bodyBox) bodyBox.querySelectorAll(':scope > .header').forEach(function (h) { new MutationObserver(function () { requestAnimationFrame(measure); }).observe(h, { childList: true, subtree: true, attributes: true, attributeFilter: ['class'] }); });
  builder();

  // an entry of the menu leads somewhere: the page comes back (what only folds a list does not)
  if (sidebar) sidebar.addEventListener('click', function (e) {
    if (e.target.closest('.nav-menu, .nav-text, .list--sessions .content .trigger')) go('');
  });
  // so does a change of view or address while a side is open
  window.addEventListener('hashchange', function () { go(''); });
  document.addEventListener('keydown', function (e) { if (e.key === 'Escape' && side && !e.defaultPrevented) go(''); });

  window.phone = {
    on: on, side: function () { return side; }, open: go, close: function () { go(''); },
    still: function (doc) {
      var copy = doc.documentElement, bar = doc.querySelector('.phone-bar');
      delete copy.dataset.side; delete copy.dataset.what; 
      var calm = doc.createElement('style'); calm.textContent = '*, ::before, ::after { animation: none !important; transition: none !important; }';   // else the copy is caught fading in
      doc.head.appendChild(calm);
      if (bar) bar.querySelectorAll('.trigger').forEach(function (t) { var n = /phone-(\w+)/.exec(t.className)[1]; face(t, n === 'left' ? 'menu' : FACES[n] || n, '', false); });
    },
    step: function (el) {
      go('');
      setTimeout(function () { el.scrollIntoView({ block: 'center', behavior: 'smooth' }); }, 60);
      el.classList.add('phone-new'); setTimeout(function () { el.classList.remove('phone-new'); }, motionOf('phone-new-step', 1600).ms);
    },
    carrying: function (yes) { root.classList.toggle('is-carrying', !!yes); if (!yes && remove) remove.classList.remove('is-over'); },
    over: function (x, y) {
      if (!remove) return false;
      var r = remove.getBoundingClientRect(), hit = y >= r.top - 12 && x >= r.left && x <= r.right;
      remove.classList.toggle('is-over', hit);
      return hit;
    }
  };
})();
