/* The vocabulary lab (vocab-lab.html): carry and drop, open a step.
 *
 * A vocabulary is carried out of the sidebar (a pill there, a step with ports while it
 * is carried and in the chain), dropped into the chain, reordered inside it and pulled
 * out of it again. A step in the chain opens to its large face on a click and closes on
 * its header; the title field in that header gives the step a name of its own.
 * While a step is carried, the neighbours of its slot whose ports fit its
 * own show is-matching; a fitting neighbour pulls the carried step towards the slot, and
 * ports that do not fit draw back from each other (the magnet). The Runner key plays a
 * run: one step after the other goes busy and done, or fails.
 *
 * The gate is the one step that is not a vocabulary: it hands on what it gets, and in a
 * run it stops, shows what the step above made and waits for Approve or Decline.
 *
 * Nothing here draws. The pill, the step and the sidebar's sections are the samples the
 * designer drew in Penpot, cloned from the compiled gallery; this file only moves them
 * and sets the classes the drawing knows (is-dragging, is-matching, is-busy, is-done with its tone). The vocabulary itself is the
 * live one (GET /sr/pipeline/ops through the pilot), so the port types are the real ones.
 *
 * The part that decides where a carried step lands (indexAt, the slot, the drop) is
 * what the builder screen will keep; the scaffolding around it stays in the lab.
 */
(function () {
  'use strict';
  var lab = document.querySelector('.lab');
  if (!lab) return;
  var q = function (s, el) { return (el || document).querySelector(s); };
  var qa = function (s, el) { return Array.prototype.slice.call((el || document).querySelectorAll(s)); };
  var chain = q('.lab-chain'), canvas = q('.lab-canvas'), sidebarBox = q('.lab-vocabs'), sidebar = null;   // sidebar: the drawn vocab-sidebar, once it is cloned
  var TPL = {};    // drawn samples, cloned from the compiled gallery
  var OPS = {};    // op name -> op

  /* When the API cannot be reached the lab still has to move something. These are
     stand-ins with made-up names, marked as such in the sidebar - not the vocabulary. */
  var STAND_INS = [
    { name: 'sample.source', bucket: 'sample', consumes: 'none', input_type: 'any', output_type: 'text', runs_on: 'local-cpu' },
    { name: 'sample.text-to-image', bucket: 'sample', consumes: 'one', input_type: 'text', output_type: 'image', runs_on: 'local-gpu' },
    { name: 'sample.image-to-image', bucket: 'sample', consumes: 'one', input_type: 'image', output_type: 'image', runs_on: 'cloud' },
    { name: 'sample.images-to-video', bucket: 'sample', consumes: 'many', input_type: 'image', output_type: 'video', runs_on: 'local-gpu' },
    { name: 'sample.any-to-text', bucket: 'sample', consumes: 'one', input_type: 'any', output_type: 'text', runs_on: 'local-cpu' }
  ];

  /* ── the drawn samples ─────────────────────────────────────────────────── */

  function loadTemplates() {
    return fetch('gallery.html', { cache: 'no-store' }).then(function (r) { return r.text(); }).then(function (text) {
      var doc = new DOMParser().parseFromString(text, 'text/html');
      var exact = function (cls) { return qa('.vocab', doc).filter(function (e) { return e.className === cls; })[0]; };
      TPL.small = exact('vocab vocab--small');
      TPL.medium = exact('vocab vocab--medium');
      TPL.large = exact('vocab vocab--large');
      // the large face has parts of its own per state (loader and cancel, error message)
      TPL.largeBy = { busy: exact('vocab vocab--large is-busy'), done: exact('vocab vocab--large tone-green is-done'),
                      failed: exact('vocab vocab--large tone-red is-done') };
      // the sidebar as drawn (open), and one of its sections as the sample for every bucket
      TPL.sidebar = qa('.vocab-sidebar', doc).filter(function (e) { return e.className === 'vocab-sidebar'; })[0];
      TPL.expander = TPL.sidebar && q('.sections > .view-expander', TPL.sidebar);
      TPL.trigger = q('button.trigger.trigger--compact', doc);
      // the gate: a type of its own with the same three faces
      var gate = function (cls) { return qa('.gate', doc).filter(function (e) { return e.className === cls; })[0]; };
      TPL.gate = { small: gate('gate gate--small'), medium: gate('gate gate--medium'), large: gate('gate gate--large') };
      // the drawn settings table and its first row (the step's name): the samples for every row
      var values = TPL.gate.large && q('.setting-expander .setting-values', TPL.gate.large);
      TPL.settings = values && { table: q('.table', values), row: q('.table > .row', values) };
      TPL.gate.largeBy = { busy: gate('gate gate--large is-busy'), done: gate('gate gate--large is-done'),
                           failed: gate('gate gate--large tone-red is-done') };
      ['small', 'medium', 'large'].forEach(function (k) {
        if (!TPL.gate[k]) throw new Error('the gallery has no sample for the gate, "' + k + '"');
      });
      ['small', 'medium', 'large', 'sidebar', 'expander', 'trigger'].forEach(function (k) {
        if (!TPL[k]) throw new Error('the gallery has no sample for "' + k + '"');
      });
    });
  }

  function loadOps() {
    return fetch(API_BASE + '/sr/pipeline/ops').then(function (r) {
      if (!r.ok) throw new Error('HTTP ' + r.status);
      return r.json();
    }).then(function (d) { return { ops: d.ops || [], live: true }; })
      .catch(function () { return { ops: STAND_INS, live: false }; });
  }

  /* The ports of an op as the drawing names them. No input = no socket; every type is
     its own symbol. An op that may collect several images shows the plain image socket
     too (user 2026-11-20: "an image input", one or many) - a single image from the step
     above is a valid wire, and only one symbol can meet the image output. */
  /* The gate is not in the vocabulary (the engine knows it as a pause). It takes whatever
     comes and hands it on unchanged, so its output is the output of the step above. */
  var GATE = { name: 'gate', gate: true, consumes: 'one', input_type: 'any', output_type: 'any',
               plain: 'Stops the run, shows the result so far and waits for your approval.' };
  var STEP = '.lab-chain > .vocab, .lab-chain > .gate';
  var MEDIUM = '.lab-chain > .vocab--medium, .lab-chain > .gate--medium';
  var LARGE = '.lab-chain > .vocab--large, .lab-chain > .gate--large';
  function isStep(el) { return el.classList.contains('vocab') || el.classList.contains('gate'); }
  function isLarge(el) { return el.classList.contains('vocab--large') || el.classList.contains('gate--large'); }
  function tpl(op) { return op.gate ? TPL.gate : TPL; }
  // a step's port symbol: the drawn port of a vocabulary, the bare any-symbol of a gate
  function port(el, side) { return q(':scope > .static-port-' + side + ', :scope > .ico-port-' + side + '-any', el); }

  function portIn(op) {
    if (op.consumes === 'none') return null;
    return op.input_type || 'any';
  }
  function portOut(op) { return op.output_type || 'any'; }

  function setPort(root, side, type) {
    var port = q('.static-port-' + side, root);
    if (!port) return;
    if (!type) { port.classList.add('is-hidden'); return; }
    port.className = 'static-port-' + side + ' static-port-' + side + '--' + type;
    var svg = q('svg', port), use = q('use', port);
    svg.setAttribute('class', 'ico-port-' + side + '-' + type + ' ico');
    use.setAttribute('href', 'icons/icons.svg#port-' + side + '-' + type);
  }

  function makePill(op) {
    var el = tpl(op).small.cloneNode(true);
    q('.name', el).textContent = op.name;
    el.dataset.op = op.name;
    // what the vocabulary does, in plain words: the page's tooltip (base.js) shows it
    if (op.plain) el.dataset.tooltip = op.plain;
    return el;
  }

  /* The step: the drawn medium vocabulary with this op's name, ports and tone. The tone
     says where the step runs (green = on this machine, pink = an API that costs money);
     the dot stays in its "off" look until a run lights it. */
  function dress(el, op, label) {
    el.dataset.op = op.name;
    setLabel(el, label);
    setPort(el, 'in', portIn(op));
    setPort(el, 'out', portOut(op));
    var dot = q('.static-dot', el);
    if (dot && op.runs_on) {
      dot.className = 'static-dot static-dot--' + (op.runs_on === 'cloud' ? 'pink' : op.runs_on.indexOf('local') === 0 ? 'green' : 'gray');
    }
    return el;
  }
  function makeStep(op, label) { return dress(tpl(op).medium.cloneNode(true), op, label); }

  /* A step can carry a name of its own (data-label). The closed step shows it in place
     of the vocabulary's name, which then moves into the tooltip. The open step has the
     drawn title field in its header: the vocabulary's name is the field's label, the
     step's own name is what stands in the field - an empty field is a step without a
     name of its own. */
  function clean(label, op) {
    label = (label || '').replace(/\s+/g, ' ').trim();
    return label === op ? '' : label;
  }
  function titleField(step) { return q(':scope > .panel > .header .input-title-field', step); }
  function setLabel(step, label) {
    var op = step.dataset.op, field = titleField(step);
    label = clean(label, op);
    if (label) step.dataset.label = label; else delete step.dataset.label;
    if (field) {
      q('.label', field.parentNode).textContent = op;
      field.placeholder = op;          // unseen; it gives the empty field its width
      field.value = label;
      field.readOnly = lab.dataset.run === 'on';   // the Runner shows the chain, nothing is written there
      return step;
    }
    var name = q('.name', step);
    name.textContent = label || op;
    if (label) name.dataset.tooltip = op; else delete name.dataset.tooltip;
    return step;
  }

  /* Writing the name: what stands in the field is the step's name, letter by letter.
     Enter leaves the field, Escape brings back the name it had when the field was
     entered; leaving tidies what was typed (spaces at the ends, the vocabulary's own
     name counts as none). */
  document.addEventListener('focusin', function (e) {
    var step = e.target.closest(LARGE);
    if (step && e.target === titleField(step)) e.target.dataset.before = step.dataset.label || '';
  });
  document.addEventListener('input', function (e) {
    var step = e.target.closest(LARGE);
    if (!step || e.target !== titleField(step)) return;
    var label = clean(e.target.value, step.dataset.op);
    if (label) step.dataset.label = label; else delete step.dataset.label;
  });
  document.addEventListener('keydown', function (e) {
    var step = e.target.closest(LARGE);
    if (!step || e.target !== titleField(step)) return;
    if (e.key === 'Enter') { e.preventDefault(); e.target.blur(); }
    if (e.key === 'Escape') { e.preventDefault(); setLabel(step, e.target.dataset.before); e.target.blur(); }
  });
  document.addEventListener('focusout', function (e) {
    var step = e.target.closest(LARGE);
    if (step && e.target === titleField(step)) { setLabel(step, e.target.value); settle(); }   // a gate below shows the new name
  });

  /* The open gate: its instruction is what the gate asks, written in the Builder right
     where it stands (the drawn text, made writable; an empty one shows the lab's own
     prompt). Once decided, the stamp says when. The instruction and the stamp live on
     the step (data-instruction, data-stamp) and go along through every change of face. */
  function fillGate(el) {
    if (!el.classList.contains('gate--large')) return el;
    var text = q(':scope > .panel > .instruction', el), stamp = q('.approval > .stamp', el);
    var writable = lab.dataset.run !== 'on';
    // the resting board draws the empty instruction: its words are the prompt (see the lab's :empty rule)
    text.dataset.prompt = q(':scope > .panel > .instruction', TPL.gate.large).textContent.trim();
    text.textContent = el.dataset.instruction || '';
    if (writable) text.setAttribute('contenteditable', 'plaintext-only'); else text.removeAttribute('contenteditable');
    if (stamp && el.dataset.stamp) stamp.textContent = el.dataset.stamp;
    return el;
  }
  /* The settings of an open gate are those of the step it checks, so that an approval can
     be read on its own: the drawn table (setting-values), its first row the step's name,
     then one row per parameter of the vocabulary. The lab has no form yet, so the values
     are the vocabulary's defaults. No step above (it was taken away): no table. */
  function fillSettings(el, source) {
    var list = q('.setting-expander .setting-values', el);
    if (!list) return;
    var table = TPL.settings.table.cloneNode(false);
    var add = function (name, value) {
      var row = TPL.settings.row.cloneNode(true);
      if (name) q('.name', row).textContent = name + ':';   // the first row keeps its drawn word
      q('.value', row).textContent = value;
      table.appendChild(row);
    };
    list.textContent = '';
    if (!source) return;
    var op = OPS[source.dataset.op];
    add(null, source.dataset.label || op.name);
    (op.params || []).forEach(function (p) { add(p.name, p.default == null ? '\u2013' : String(p.default)); });
    list.appendChild(table);
  }
  function keep(from, to) {
    if (from.dataset.instruction) to.dataset.instruction = from.dataset.instruction;
    if (from.dataset.stamp && to.dataset.state !== 'idle') to.dataset.stamp = from.dataset.stamp;   // a resting gate is undecided
    return fillGate(to);
  }
  function instructionOf(e) { return e.target.closest ? e.target.closest('.lab-chain > .gate--large > .panel > .instruction') : null; }
  document.addEventListener('input', function (e) {
    var text = instructionOf(e);
    if (!text) return;
    var said = text.textContent.replace(/\s+/g, ' ').trim(), gate = text.closest('.gate');
    if (said) gate.dataset.instruction = said; else delete gate.dataset.instruction;
  });
  document.addEventListener('keydown', function (e) {
    if (instructionOf(e) && (e.key === 'Enter' || e.key === 'Escape')) { e.preventDefault(); e.target.blur(); }
  });
  document.addEventListener('focusout', function (e) {
    var text = instructionOf(e);
    if (text) text.textContent = text.closest('.gate').dataset.instruction || '';   // tidy; an emptied one shows the prompt again
  });

  /* A pill is as wide as its name. With an odd width its edges fall on half pixels around
     the chain's axis; the browser then moves the pill to whole pixels but not the ports
     (SVG), and the two stand one pixel apart. So a step in the page gets an even width,
     at most two pixels more than drawn. Called once the step is in the document, and
     again when a font arrives (the name's font loads with the first step that shows it
     and changes the width); a minimum, so a name that grows is never squeezed. The
     builder's chain will need this as a rule of its own. */
  function evenWidth(step) {
    var body = q(':scope > .body', step);
    if (!body) return step;
    body.style.minWidth = '';
    var w = body.getBoundingClientRect().width, even = 2 * Math.ceil(w / 2 - 0.01);
    if (even !== w) body.style.minWidth = (parseFloat(getComputedStyle(body).width) + even - w) + 'px';
    return step;
  }
  if (document.fonts) document.fonts.addEventListener('loadingdone', function () { qa('.vocab--medium, .gate--medium').forEach(evenWidth); });

  /* The large face is the drawn sample as it is, and that sample is the form of one op
     (image.generate). Only that op opens in the lab (user 2026-11-18); building a form
     from any op's own parameters is the builder's work. Radios are grouped by their
     name attribute, so every clone needs names of its own, or two open steps would
     share one choice. The gate has one form for every use, so it always opens. */
  var OPENS = { 'image.generate': true, 'gate': true };
  var serial = 0;
  function makeLarge(op, state, label) {
    var el = dress((tpl(op).largeBy[state] || tpl(op).large).cloneNode(true), op, label), n = ++serial;
    qa('input[name]', el).forEach(function (i) { i.name = i.name + '-' + n; });
    qa('[id]', el).forEach(function (i) {
      qa('[for="' + i.id + '"]', el).forEach(function (l) { l.setAttribute('for', i.id + '-' + n); });
      i.id = i.id + '-' + n;
    });
    return el;
  }

  /* Open or close a step in its place. The swap grows or shrinks from the old height to
     the new one, so the chain below follows instead of jumping; how the real change
     should look is not drawn yet. */
  function swapFace(step, large) {
    // the step keeps its state through the change of face, also in the middle of a run
    var op = OPS[step.dataset.op], state = step.dataset.state || 'idle';
    var label = step.dataset.label;       // its own name goes along
    var next = keep(step, setLook(large ? makeLarge(op, state, label) : makeStep(op, label), state));
    var from = step.getBoundingClientRect().height;
    chain.replaceChild(next, step);
    evenWidth(next);
    settle();
    var to = next.getBoundingClientRect().height;
    next.style.height = from + 'px';
    next.style.overflow = 'hidden';
    void next.offsetHeight;
    next.style.transition = 'height var(--motion-base)';
    next.style.height = to + 'px';
    var done = function () { next.style.height = ''; next.style.overflow = ''; next.style.transition = ''; };
    next.addEventListener('transitionend', done, { once: true });
    setTimeout(done, 600);
    return next;
  }

  /* ── the sidebar: one section per bucket, the ops as pills ─────────────── */

  /* The search is a filter: every letter typed leaves the pills whose name (or whose
     section's name) contains the text, and the sections that still hold one. */
  function filterPills(text) {
    var term = text.trim().toLowerCase(), any = false;
    qa('.view-expander', sidebar).forEach(function (sec) {
      var bucket = q('.label', sec).textContent.toLowerCase(), left = 0;
      qa('.content-inner > .vocab', sec).forEach(function (pill) {
        var hit = !term || pill.dataset.op.toLowerCase().indexOf(term) >= 0 || bucket.indexOf(term) >= 0;
        pill.classList.toggle('lab-out', !hit);
        if (hit) left++;
      });
      sec.classList.toggle('lab-out', !left);
      any = any || !!left;
    });
    q('.lab-none', sidebar).classList.toggle('lab-out', any);
  }

  /* The drawn sidebar keeps its header and its search field; its sample sections give
     way to one section per bucket, the pills straight in the section's content (which
     wraps them, as drawn). The sections lie in the sidebar's sections part, the drawn place for
     them below the header and the field. */
  function fillSidebar(ops, live) {
    sidebar = TPL.sidebar.cloneNode(true);
    // the pills lie close above each other: their tooltips stand left of the sidebar (base.js)
    sidebar.dataset.tooltipSide = 'left';
    // the drawn samples (sections, and the gate's pill that marks its place) give way to the live ones
    qa('.view-expander, .sections > .gate', sidebar).forEach(function (sample) { sample.remove(); });
    q('.input input', sidebar).addEventListener('input', function (e) { filterPills(e.target.value); });
    var list = q('.sections', sidebar), none = document.createElement('p');
    none.className = 'lab-none lab-out lab-note typo-meta';
    none.textContent = 'No vocabulary matches.';
    list.appendChild(none);
    if (!live) {
      var note = document.createElement('p');
      note.className = 'lab-note typo-meta';
      note.textContent = 'Stand-ins: the vocabulary API did not answer.';
      list.appendChild(note);
    }
    // the gate stands above the sections, always there: the search does not filter it
    OPS.gate = GATE;
    list.insertBefore(makePill(GATE), list.firstChild);
    var buckets = {};
    ops.forEach(function (op) { OPS[op.name] = op; (buckets[op.bucket] = buckets[op.bucket] || []).push(op); });
    Object.keys(buckets).sort().forEach(function (bucket) {
      var sec = TPL.expander.cloneNode(true);
      q('.label', sec).textContent = bucket;
      var inner = q('.content-inner', sec);
      inner.textContent = '';
      buckets[bucket].sort(function (a, b) { return a.name.localeCompare(b.name); })
        .forEach(function (op) { inner.appendChild(makePill(op)); });
      list.appendChild(sec);
    });
    sidebarBox.insertBefore(sidebar, sidebarBox.firstChild);
    // The drawing knows the folded sidebar as a variant; the lab's switch is data-vocabs
    // (buttons, the grip, a test), so the variant follows it from one place.
    var follow = function () { sidebar.classList.toggle('vocab-sidebar--closed', lab.dataset.vocabs === 'closed'); };
    new MutationObserver(follow).observe(lab, { attributes: true, attributeFilter: ['data-vocabs'] });
    follow();
    // not drawn: the folded sidebar opens on a click anywhere, the open one folds on its header
    sidebar.addEventListener('click', function (e) {
      if (lab.dataset.vocabs === 'closed') lab.dataset.vocabs = 'open';
      else if (e.target.closest('.vocab-sidebar > .header')) lab.dataset.vocabs = 'closed';
    });
  }

  /* ── the lab's own switches ────────────────────────────────────────────── */

  function button(label, onClick) {
    var b = TPL.trigger.cloneNode(true);
    b.textContent = label;
    b.addEventListener('click', onClick);
    return b;
  }

  function wireControls() {
    var slot = q('[data-lab=buttons]');
    slot.appendChild(button('Menu', function () { lab.dataset.menu = lab.dataset.menu === 'open' ? 'closed' : 'open'; }));
    slot.appendChild(button('Vocabulary', function () { lab.dataset.vocabs = lab.dataset.vocabs === 'open' ? 'closed' : 'open'; }));
    // a long chain at a click, to see it scroll: the live vocabulary in its own order
    slot.appendChild(button('Add 8 steps', function () {
      var names = Object.keys(OPS).filter(function (n) { return !OPS[n].gate; }), at = steps().length;
      for (var i = 0; i < 8; i++) evenWidth(chain.appendChild(makeStep(OPS[names[(at + i) % names.length]])));
      settle();
    }));
    slot.appendChild(button('Clear', function () { chain.textContent = ''; }));
    q('[data-lab=mode]').addEventListener('change', function (e) { lab.dataset.mode = e.target.checked ? 'space' : 'over'; });
    q('[data-lab=foot]').addEventListener('change', function (e) { lab.dataset.foot = e.target.checked ? 'on' : 'off'; });
    // the page's scrollbar is always there (stable gutter); the header, the foot and the
    // sidebar stop left of it, as the float icons of the real screens do
    lab.style.setProperty('--lab-scrollbar-w', (canvas.offsetWidth - canvas.clientWidth) + 'px');
    q('[data-lab=joint]').addEventListener('input', function (e) {
      lab.style.setProperty('--lab-joint', e.target.value + 'px');
      q('[data-lab=joint-out]').textContent = e.target.value;
      setShy();
    });
    q('[data-lab=attract]').addEventListener('input', function (e) {
      lab.style.setProperty('--lab-attract', e.target.value / 100);
      q('[data-lab=attract-out]').textContent = e.target.value;
    });
    q('[data-lab=repel]').addEventListener('input', function (e) {
      lab.style.setProperty('--lab-repel', e.target.value + 'px');
      q('[data-lab=repel-out]').textContent = e.target.value;
      setShy();
    });
  }

  /* ── the sidebar's width ───────────────────────────────────────────────────
     The left edge is pulled. Wider, the pills of a section find room next to each other
     (they wrap, as drawn) and the sidebar gets shorter; narrower than its widest pill
     plus padding it has no useful width left and folds. Pulling the folded sidebar
     open past that width unfolds it again. */

  var minWidth = 0, resizing = false, openWidth = 214, pulled = 0;

  function measureMin() {
    var widest = qa('.content-inner > .vocab', sidebar).reduce(function (w, el) { return Math.max(w, el.offsetWidth); }, 0);
    var cs = getComputedStyle(sidebar);
    minWidth = Math.ceil(widest + parseFloat(cs.paddingLeft) + parseFloat(cs.paddingRight));
    q('[data-lab=min-out]').textContent = minWidth;
  }
  function setWidth(w) {
    lab.style.setProperty('--lab-vocabs-w', Math.round(w) + 'px');
    q('[data-lab=width-out]').textContent = Math.round(w);
  }
  function wireResize() {
    var grip = q('.lab-grip');
    grip.addEventListener('pointerdown', function (e) {
      if (e.button !== 0) return;
      e.preventDefault();
      resizing = true;
      // the width to come back to if this pull ends in a fold: the one it started from
      if (lab.dataset.vocabs === 'open') openWidth = q('.lab-vocabs').getBoundingClientRect().width;
      lab.classList.add('is-resizing');
      grip.setPointerCapture(e.pointerId);
    });
    // While it is pulled the sidebar follows the pointer, also below its smallest useful
    // width (dimmed there, as the sign that letting go folds it); the decision falls on
    // release (user 2026-11-18), and a folded sidebar comes back at its last open width.
    grip.addEventListener('pointermove', function (e) {
      if (!resizing) return;
      var main = q('.lab-main').getBoundingClientRect();
      var rail = parseFloat(getComputedStyle(lab).getPropertyValue('--lab-rail-w')) || 0;
      pulled = Math.max(rail, Math.min(main.right - e.clientX, main.width * 0.6));
      lab.dataset.vocabs = 'open';
      lab.classList.toggle('is-folding', pulled < minWidth);
      setWidth(pulled);
    });
    var stop = function () {
      if (!resizing) return;
      resizing = false;
      lab.classList.remove('is-resizing', 'is-folding');
      if (pulled && pulled < minWidth) { lab.dataset.vocabs = 'closed'; setWidth(openWidth); }
      else if (pulled) openWidth = pulled;
      pulled = 0;
    };
    grip.addEventListener('pointerup', stop);
    grip.addEventListener('pointercancel', stop);
  }

  /* ── carrying ──────────────────────────────────────────────────────────── */

  var drag = null;
  var START = 4;   // px the pointer travels before a press becomes a carry

  function steps() { return qa(STEP); }
  function joint() { return parseFloat(getComputedStyle(lab).getPropertyValue('--lab-joint')) || 0; }
  function inside(r, x, y) { return x >= r.left && x <= r.right && y >= r.top && y <= r.bottom; }

  /* Where the carried step would land: before the first step whose middle lies below
     the carried one's middle. */
  function indexAt(y) {
    var list = steps();
    for (var i = 0; i < list.length; i++) {
      var r = list[i].getBoundingClientRect();
      if (y < r.top + r.height / 2) return i;
    }
    return list.length;
  }

  /* The pointer is over the chain's ground when it is over the canvas and not over the
     sidebar (open or folded to its rail) lying on top of it. */
  function overCanvas(x, y) {
    if (!inside(canvas.getBoundingClientRect(), x, y)) return false;
    return !inside(sidebarBox.getBoundingClientRect(), x, y);
  }

  /* The slot is the room the chain makes for the carried step. Closed it is as high as
     the joint overlap, so it adds nothing; open it is as high as the step. */
  function makeSlot(height) {
    var s = document.createElement('div');
    s.className = 'lab-slot';
    s.style.height = height + 'px';
    return s;
  }
  function closeSlot() {
    var s = drag.slot;
    if (!s) return;
    drag.slot = null;
    s.style.height = joint() + 'px';
    s.addEventListener('transitionend', function () { s.remove(); }, { once: true });
    setTimeout(function () { s.remove(); }, 600);   // a transition that never runs must not leave the slot behind
  }
  function placeSlot(index) {
    var list = steps(), before = list[index] || null;
    // a slot that has to move does not jump: the old one closes while a new one opens,
    // so the chain flows from one place to the other (slots still closing are skipped)
    if (drag.slot && (neighbour(drag.slot, 'nextElementSibling') || null) !== before) closeSlot();
    if (!drag.slot) {
      drag.slot = makeSlot(joint());
      chain.insertBefore(drag.slot, before);
      void drag.slot.offsetHeight;                // the closed height has to be painted before it opens
      drag.slot.style.height = drag.h + 'px';
    }
  }

  /* ── matching ──────────────────────────────────────────────────────────────
     An output fits an input of the same type; "any" fits on either side - the engine's
     own rule (check_wire_types). A step without an input (consumes none) connects to
     nothing above it. */
  function fits(out, inp) {
    return !!inp && (inp === 'any' || out === 'any' || inp === out);
  }
  // the next step in a direction, past slots that are still closing
  function neighbour(el, dir) {
    do { el = el[dir]; } while (el && !isStep(el));
    return el;
  }
  // what a step in the chain hands on: a gate hands on what the step above it made
  function outAt(el) {
    while (el && OPS[el.dataset.op].gate) el = neighbour(el, 'previousElementSibling');
    return el ? portOut(OPS[el.dataset.op]) : 'any';
  }
  /* The steps above and below the open slot show is-matching when the carried step's
     ports fit theirs: its input to the upper one's output, its output to the lower one's
     input. Without a slot nothing matches. */
  // how an output meets an input: 'fit', 'miss', or null where there is nothing to connect
  function relation(out, inp) { return inp ? (fits(out, inp) ? 'fit' : 'miss') : null; }
  function markMatches() {
    var hit = [], rel = { up: null, down: null };
    if (drag && drag.slot) {
      var op = OPS[drag.el.dataset.op];
      var up = neighbour(drag.slot, 'previousElementSibling'), down = neighbour(drag.slot, 'nextElementSibling');
      if (up) rel.up = relation(outAt(up), portIn(op));
      if (down) rel.down = relation(op.gate ? (up ? outAt(up) : 'any') : portOut(op), portIn(OPS[down.dataset.op]));
      if (rel.up === 'fit') hit.push(up);
      if (rel.down === 'fit') hit.push(down);
    }
    qa('.lab-chain > .is-matching').forEach(function (el) { if (hit.indexOf(el) < 0) el.classList.remove('is-matching'); });
    hit.forEach(function (el) { el.classList.add('is-matching'); });
    return rel;
  }

  /* ── the magnet ────────────────────────────────────────────────────────────
     The pills keep their distance; only the port symbols act, like a magnetic rubber
     band (user 2026-11-20):

     ports that do not fit   slide back into their own pill (lab-shy), both of them, so
                             a gap stands between the two symbols - in the chain as it
                             lies and against a step that is carried over its slot. The
                             engine would refuse that wire anyway (check_wire_types); the
                             step may lie there, it is just not connected.
     ports that fit          meet as drawn (the joint overlap). While a step is carried
                             and no side objects, it is drawn a part of the way from the
                             pointer to its slot inside REACH, more the closer it is
                             (attract = that part right at the slot, 0 to 1).

     "repel" is the gap between the two symbols. Both values are the lab's sliders until
     they become tokens. */
  var REACH = 160, PORT = 25;   // PORT: the drawn height of a port symbol, the most it can slide in
  function knob(name) { return parseFloat(getComputedStyle(lab).getPropertyValue(name)) || 0; }

  /* How far a shy port moves into its pill: two ports overlap by the joint; to leave
     "repel" between them each gives up half of joint + repel. The symbol keeps its
     shape, it slides in (user 2026-11-20: not squeezed). */
  function setShy() {
    var d = Math.min(PORT, (joint() + knob('--lab-repel')) / 2);
    // on the document: a carried step hangs on the body, outside the lab's box
    document.documentElement.style.setProperty('--lab-shy', d + 'px');
  }

  /* Every joint of the chain, the carried step counted in where its slot is open. */
  function settle() {
    var row = [];
    qa(':scope > *', chain).forEach(function (el) {
      if (drag && drag.slot && el === drag.slot) row.push(drag.el);
      else if (isStep(el)) row.push(el);
    });
    var shy = [], outs = [], made = [];   // made: the step whose work arrives here (a gate hands it on)
    if (drag && drag.el && OPS[drag.el.dataset.op].gate && row.indexOf(drag.el) < 0) showsOut(drag.el, 'any');
    for (var i = 0; i < row.length; i++) {
      var op = OPS[row[i].dataset.op];
      outs.push(op.gate ? (i ? outs[i - 1] : 'any') : portOut(op));
      made.push(op.gate ? (i ? made[i - 1] : null) : row[i]);
      if (op.gate) { showsOut(row[i], outs[i]); fillSettings(row[i], made[i]); }
      if (!i || relation(outs[i - 1], portIn(op)) !== 'miss') continue;
      shy.push(port(row[i - 1], 'out'), port(row[i], 'in'));
    }
    qa('.lab-shy').forEach(function (port) { if (shy.indexOf(port) < 0) port.classList.remove('lab-shy'); });
    shy.forEach(function (port) { if (port) port.classList.add('lab-shy'); });
  }

  /* The gate's output symbol says what the gate hands on: the type of the step above it,
     "any" while it is carried outside the chain. Only the symbol changes; the port stays
     the drawn one (its class carries size, place and colour). */
  function showsOut(gate, type) {
    var use = q(':scope > .ico-port-out-any > use', gate);
    if (use) use.setAttribute('href', 'icons/icons.svg#port-out-' + type);
  }

  function magnet(rel, x, y) {
    var slot = drag.slot;
    drag.pull = [0, 0];
    if (!slot) return [x, y];
    if (rel.up === 'miss' || rel.down === 'miss' || (rel.up !== 'fit' && rel.down !== 'fit')) return [x, y];
    var r = slot.getBoundingClientRect(), w = drag.el.getBoundingClientRect().width;
    var tx = r.left + r.width / 2 - w / 2, ty = r.top, d = Math.hypot(tx - x, ty - y);
    var part = knob('--lab-attract') * Math.max(0, 1 - d / REACH);
    drag.pull = [(tx - x) * part, (ty - y) * part];
    return [x + drag.pull[0], y + drag.pull[1]];
  }

  function start(e) {
    var src = drag.src, r;
    if (drag.fromChain) {
      r = src.getBoundingClientRect();
      drag.el = src;
      drag.h = r.height;
      drag.dx = e.clientX - r.left; drag.dy = e.clientY - r.top;
      drag.slot = makeSlot(r.height);             // its place stays open, nothing jumps when it lifts
      chain.insertBefore(drag.slot, src);
      document.body.appendChild(src);
    } else {
      drag.el = makeStep(OPS[src.dataset.op]);
      document.body.appendChild(drag.el);
      evenWidth(drag.el);
      r = drag.el.getBoundingClientRect();
      drag.h = r.height;
      drag.dx = r.width / 2; drag.dy = r.height / 2;   // a new step is held by its middle
    }
    drag.el.classList.add('lab-carried', 'is-dragging');
    // the pill's tooltip leaves with the carry (a prevented press sends no mouseout itself)
    src.dispatchEvent(new MouseEvent('mouseout', { bubbles: true }));
    document.body.classList.add('lab-dragging');
    drag.started = true;
    drag.last = e;
    drag.raf = requestAnimationFrame(edgeScroll);
  }

  /* Near the canvas's upper or lower edge a carried step scrolls the chain, faster the
     closer it gets, so a long chain can be reached without letting go. */
  var EDGE = 90, SPEED = 14;
  function edgeScroll() {
    if (!drag || !drag.started) return;
    var r = canvas.getBoundingClientRect(), y = drag.last.clientY, v = 0;
    if (y < r.top + EDGE) v = -SPEED * Math.min(1, (r.top + EDGE - y) / EDGE);
    else if (y > r.bottom - EDGE) v = SPEED * Math.min(1, (y - (r.bottom - EDGE)) / EDGE);
    if (v && overCanvas(drag.last.clientX, Math.max(r.top + 1, Math.min(r.bottom - 1, y)))) {
      var before = canvas.scrollTop;
      canvas.scrollTop += v;
      if (canvas.scrollTop !== before) move(drag.last);   // the chain moved under a still pointer
    }
    drag.raf = requestAnimationFrame(edgeScroll);
  }

  function move(e) {
    drag.last = e;
    var x = e.clientX - drag.dx, y = e.clientY - drag.dy;
    var index = indexAt(y + drag.h / 2);
    // a gate checks what the step above made: on top of the chain it has no place
    if (overCanvas(e.clientX, e.clientY) && !(OPS[drag.el.dataset.op].gate && !steps()[index - 1])) {
      placeSlot(index);
    } else {
      closeSlot();
    }
    // the slot follows the pointer; only where the step is drawn follows the magnet
    settle();
    var at = magnet(markMatches(), x, y);
    drag.el.style.translate = at[0] + 'px ' + at[1] + 'px';
  }

  /* Drop: into the open slot (the step glides the last bit from where it was let go),
     or nowhere (the step fades; one carried out of the chain is thereby removed). */
  function drop() {
    var el = drag.el, slot = drag.slot;
    cancelAnimationFrame(drag.raf);
    document.body.classList.remove('lab-dragging');
    qa('.lab-chain > .is-matching').forEach(function (m) { m.classList.remove('is-matching'); });
    if (!slot) {
      drag.slot = null; settle();
      el.style.transition = 'opacity var(--motion-base)';
      el.style.opacity = '0';
      setTimeout(function () { el.remove(); }, 400);
      return;
    }
    var from = el.getBoundingClientRect();
    el.classList.remove('lab-carried', 'is-dragging');
    el.style.translate = '';
    chain.insertBefore(el, slot);
    slot.remove();
    drag.slot = null;
    settle();
    var to = el.getBoundingClientRect();
    el.style.transition = 'none';
    el.style.translate = (from.left - to.left) + 'px ' + (from.top - to.top) + 'px';
    void el.offsetWidth;
    el.style.transition = 'translate var(--motion-base)';
    el.style.translate = '0px 0px';
    var done = function () { el.style.transition = ''; el.style.translate = ''; };
    el.addEventListener('transitionend', done, { once: true });
    setTimeout(done, 600);
  }

  /* ── the run (played) ──────────────────────────────────────────────────────
     Nothing runs: the Runner key walks down the chain and sets the states as they are
     drawn, so their look and pace can be judged before a real run exists.

     busy    is-busy, the dot pulses in the step's own tone
     done    is-done in the tone of where it ran (green = this machine, pink = an API)
     failed  is-done in red; nothing below it runs. A step below an open joint fails
             without running: the engine refuses a wire of the wrong type.

     In the Runner the chain is not rebuilt (no carrying), but every step opens and
     closes whatever its state (user 2026-11-20); the Builder key gives every step its
     resting look back. The large face has parts of its own per state, so an open step
     that changes state is exchanged for the drawn sample of that state.

     The gate: busy is waiting. It opens by itself, shows the drawn output and its two
     actions, and the run stands until one is pressed. Approve = done (blue, no tone of
     its own), the run goes on; Decline = done in red, nothing below it runs. A gate on
     top of the chain has nothing to check and fails. */
  var STEP_MS = 1400, run = 0, waiting = null;   // waiting: the decision the run stands on, a function (approved)
  function toneOf(op) { return op.gate ? 'blue' : op.runs_on === 'cloud' ? 'pink' : 'green'; }
  function setLook(el, state) {
    var op = OPS[el.dataset.op], dot = q('.static-dot', el), rest = dot ? dot.dataset.rest || (dot.dataset.rest = dot.className) : '';
    el.classList.remove('is-busy', 'is-done', 'tone-green', 'tone-pink', 'tone-red');
    el.dataset.state = state;
    if (state === 'idle') delete el.dataset.stamp;
    if (state === 'busy') el.classList.add('is-busy');
    if (state === 'done') el.classList.add('is-done');
    if (state === 'done' && !op.gate) el.classList.add('tone-' + toneOf(op));
    if (state === 'failed') el.classList.add('is-done', 'tone-red');
    if (dot) {
      dot.className = state === 'busy' ? 'static-dot static-dot--' + toneOf(op) + ' is-pulse'
        : state === 'done' ? 'static-dot static-dot--' + toneOf(op) + ' is-active'
        : state === 'failed' ? 'static-dot static-dot--red is-active' : rest;
    }
    return el;
  }
  function setState(el, state) {
    if ((el.dataset.state || 'idle') === state) return el;
    if (!isLarge(el)) return setLook(el, state);
    var next = keep(el, setLook(makeLarge(OPS[el.dataset.op], state, el.dataset.label), state));
    chain.replaceChild(next, el);
    settle();
    return next;
  }
  function stopRun() {
    run++;
    waiting = null;
    steps().forEach(function (el) { setState(el, 'idle'); });
  }
  function startRun() {
    var mine = ++run, failAt = parseInt(q('[data-lab=fail]').value, 10) || 0;
    waiting = null;
    steps().forEach(function (el) { setState(el, 'idle'); });
    // by position, not by element: an open step is exchanged when its state changes
    (function next(i) {
      var el = steps()[i];
      if (mine !== run || !el) return;
      var shyIn = port(el, 'in');
      if (shyIn && shyIn.classList.contains('lab-shy')) { setState(el, 'failed'); return; }   // an open joint above
      if (OPS[el.dataset.op].gate) {
        if (!i) { setState(el, 'failed'); return; }
        el = setState(el, 'busy');
        if (!isLarge(el)) el = swapFace(el, true);
        el.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
        waiting = function (approved) {
          var gate = steps()[i];
          waiting = null;
          if (mine !== run || !gate) return;
          gate.dataset.stamp = new Date().toLocaleString('de-DE', { dateStyle: 'medium', timeStyle: 'short' }) + ' by _default';
          setState(gate, approved ? 'done' : 'failed');
          if (approved) next(i + 1);
        };
        return;
      }
      setState(el, 'busy');
      setTimeout(function () {
        if (mine !== run || !steps()[i]) return;
        if (i + 1 === failAt) { setState(steps()[i], 'failed'); return; }
        setState(steps()[i], 'done');
        next(i + 1);
      }, STEP_MS);
    })(0);
  }
  function setMode(mode) {
    lab.dataset.run = mode === 'runner' ? 'on' : 'off';
    qa(LARGE).forEach(function (el) { titleField(el).readOnly = mode === 'runner'; fillGate(el); });
    if (mode !== 'runner') { stopRun(); return; }
    startRun();
  }
  document.addEventListener('switch-change', function (e) {
    if (e.target.closest('.lab-head')) setMode(e.detail.value);
  });

  document.addEventListener('pointerdown', function (e) {
    if (e.button !== 0 || drag) return;
    // an open step is a form: its controls keep their pointer, it is not carried
    var pill = e.target.closest('.lab-vocabs .content-inner > .vocab, .lab-vocabs .sections > .gate'), step = e.target.closest(MEDIUM);
    if (!pill && !step) return;
    e.preventDefault();
    drag = { src: pill || step, fromChain: !!step, x0: e.clientX, y0: e.clientY, started: false, slot: null };
  });
  document.addEventListener('pointermove', function (e) {
    if (!drag) return;
    if (!drag.started) {
      if (lab.dataset.run === 'on') return;   // the Runner shows the chain, it does not rebuild it: a press stays a click
      if (Math.abs(e.clientX - drag.x0) + Math.abs(e.clientY - drag.y0) < START) return;
      start(e);
    }
    move(e);
  });
  function end() {
    if (!drag) return;
    if (drag.started) drop();
    else if (drag.fromChain && OPENS[drag.src.dataset.op]) swapFace(drag.src, true);   // a press that went nowhere is a click: open the step
    drag = null;
  }
  document.addEventListener('pointerup', end);
  document.addEventListener('pointercancel', end);

  // An open step closes on its header, never on its form - and not on the title field in
  // the header (the field and its pen): a click there writes the step's own name.
  document.addEventListener('click', function (e) {
    var head = e.target.closest('.lab-chain > .vocab--large > .panel > .header, .lab-chain > .gate--large > .panel > .header');
    if (!head || e.target.closest('.input-title')) return;
    swapFace(head.parentNode.parentNode, false);
  });

  // the waiting gate's two actions decide the run
  document.addEventListener('click', function (e) {
    var act = e.target.closest('.lab-chain > .gate--large.is-busy .actions > .trigger');
    if (act && waiting) waiting(act.classList.contains('tone-blue'));
  });

  /* What the chain holds, for a test or the console: [{op, label (its own name or null), in, out, open, matching, shyIn, shyOut, state}, …] (shy: that port has
     drawn back; state: idle, busy, done or failed). A gate also says gate (its instruction, the
     engine's {"gate": "…"}) and stamp (when it was decided, or null); waiting it is busy, declined failed. */
  window.vocabLab = {
    chain: function () {
      return steps().map(function (el) {
        var op = OPS[el.dataset.op];
        var shy = function (side) { var p = port(el, side); return !!p && p.classList.contains('lab-shy'); };
        var item = { op: op.name, label: el.dataset.label || null, in: portIn(op), out: op.gate ? outAt(el) : portOut(op), open: isLarge(el),
          matching: el.classList.contains('is-matching'),
          shyIn: shy('in'), shyOut: shy('out'),
          state: el.dataset.state || 'idle' };
        if (op.gate) { item.gate = el.dataset.instruction || ''; item.stamp = el.dataset.stamp || null; }
        return item;
      });
    },
    // while a step is carried: how far the magnet draws it from the pointer, and
    // whether its own ports have drawn back from the neighbours of its slot
    magnet: function () {
      if (!drag || !drag.started) return null;
      var shy = function (side) { var p = port(drag.el, side); return !!p && p.classList.contains('lab-shy'); };
      return { pull: drag.pull || [0, 0], shyIn: shy('in'), shyOut: shy('out') };
    }
  };

  Promise.all([loadTemplates(), loadOps()]).then(function (res) {
    wireControls();
    setShy();
    fillSidebar(res[1].ops, res[1].live);
    measureMin();
    wireResize();
    lab.dataset.ready = 'true';
  }).catch(function (err) {
    sidebarBox.textContent = 'The lab could not start: ' + err.message;
  });
})();
