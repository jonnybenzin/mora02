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
  var SIDEBAR = 'sidebar-vocab';   // the sidebar's type name in the compiled gallery (see loadTemplates)
  /* What a person reads for an op: its display label (vocab.py). The op's name is the
     identifier and stands in the tooltip; an op without a label shows its name. */
  function shown(op) { return (op && op.label) || (op && op.name) || ''; }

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
      // a vocabulary's own form carries the same classes as the plain large face: told apart by data-form
      var exact = function (cls) { return qa('.vocab', doc).filter(function (e) { return e.className === cls && !e.dataset.form; })[0]; };
      TPL.small = exact('vocab vocab--small');
      TPL.medium = exact('vocab vocab--medium');
      TPL.large = exact('vocab vocab--large');
      // the large face has parts of its own per state (loader and cancel, error message)
      TPL.largeBy = { busy: exact('vocab vocab--large is-busy'), done: exact('vocab vocab--large tone-green is-done'),
                      failed: exact('vocab vocab--large tone-red is-done') };
      // the forms drawn for single vocabularies, by the vocabulary's name
      TPL.forms = {};
      qa('.vocab.vocab--large[data-form]', doc).forEach(function (e) { TPL.forms[e.dataset.form] = e; });
      // the sidebar as drawn (open), and one of its sections as the sample for every bucket
      // (the type is `sidebar-vocab` since the sidebars moved onto one board; a gallery compiled
      // before that still says `vocab-sidebar` - SIDEBAR is whichever this gallery holds, and
      // the old name goes once the gallery in the repository is compiled anew)
      SIDEBAR = q('.sidebar-vocab', doc) ? 'sidebar-vocab' : 'vocab-sidebar';
      TPL.sidebar = qa('.' + SIDEBAR, doc).filter(function (e) { return e.className === SIDEBAR; })[0];
      TPL.expander = TPL.sidebar && q('.sections > .view-expander', TPL.sidebar);
      TPL.trigger = q('button.trigger.trigger--compact', doc);
      // the port of a step that reads a named step, and an entry of a field's source menu
      TPL.fanIn = q('.static-port-in.static-port-in--fan-in', doc);
      TPL.fanOut = q('.static-port-out.static-port-out--fan-out', doc);
      TPL.chip = TPL.large && q('.input-source > .menu > .select-chip-step', TPL.large);
      // a source in the list at the fan-in port: the smallest face of a step
      TPL.mini = exact('vocab vocab--mini');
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
      ['small', 'medium', 'large', 'sidebar', 'expander', 'trigger', 'fanIn', 'fanOut', 'chip', 'mini'].forEach(function (k) {
        if (!TPL[k]) throw new Error('the gallery has no sample for "' + k + '"');
      });
    });
  }

  function loadOps() {
    return fetch(API_BASE + '/sr/pipeline/ops').then(function (r) {
      if (!r.ok) throw new Error('HTTP ' + r.status);
      return r.json();
    }).then(function (d) { return { ops: d.ops || [], groups: d.groups || [], live: true }; })
      .catch(function () { return { ops: STAND_INS, groups: [], live: false }; });
  }

  /* The ports of an op as the drawing names them. No input = no socket; every type is
     its own symbol. An op that may collect several images shows the plain image socket
     too (user 2026-11-20: "an image input", one or many) - a single image from the step
     above is a valid wire, and only one symbol can meet the image output. */
  /* The gate is not in the vocabulary (the engine knows it as a pause). It takes whatever
     comes and hands it on unchanged, so its output is the output of the step above. */
  var GATE = { name: 'gate', label: 'Approval', gate: true, consumes: 'one', input_type: 'any', output_type: 'any',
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
    q('.name', el).textContent = shown(op);
    el.dataset.op = op.name;
    // the op's name and what it does, in plain words: the page's tooltip (base.js) shows it
    var tip = (op.label ? [op.name] : []).concat(op.plain ? [op.plain] : []).join(': ');
    if (tip) el.dataset.tooltip = tip;
    return el;
  }

  /* The step: the drawn medium vocabulary with this op's name, ports and tone. The tone
     says where the step runs (green = on this machine, pink = an API that costs money);
     the dot stays in its "off" look until a run lights it. */
  /* Where a step runs is the op's word (runs_on) unless a chosen value says otherwise:
     image.generate runs on this machine, but not with the model nanban (the parameter's
     runs_on, {value: place}, from the vocabulary). The dot says so as soon as the value
     is picked - that a step costs money is worth knowing before the run. */
  function runsOn(el, op) {
    var place = op.runs_on || '', values = {};
    try { values = JSON.parse(el.dataset.values || '{}'); } catch (e) { values = {}; }
    (op.params || []).forEach(function (p) {
      if (!p.runs_on) return;
      var now = values[p.name] != null ? values[p.name] : p.default;
      if (now != null && p.runs_on[now]) place = p.runs_on[now];
    });
    return place;
  }
  function restDot(el, op) {
    var dot = q('.static-dot', el), place = runsOn(el, op);
    if (!dot || !place) return;
    dot.className = 'static-dot static-dot--' + (place === 'cloud' ? 'pink' : place.indexOf('local') === 0 ? 'green' : 'gray');
    dot.dataset.rest = dot.className;
  }
  function dress(el, op, label) {
    el.dataset.op = op.name;
    setLabel(el, label);
    setPort(el, 'in', portIn(op));
    setPort(el, 'out', portOut(op));
    restDot(el, op);
    return el;
  }
  function makeStep(op, label) { return dress(tpl(op).medium.cloneNode(true), op, label); }

  /* A step can carry a name of its own (data-label). The closed step shows it in place
     of the vocabulary's label; the op's name stands in the tooltip either way. The open
     step has the drawn title field in its header: the vocabulary's label is the field's
     label, the step's own name is what stands in the field - an empty field is a step
     without a name of its own. */
  function clean(label, op) {
    label = (label || '').replace(/\s+/g, ' ').trim();
    return label === op || label === shown(OPS[op]) ? '' : label;
  }
  function titleField(step) { return q(':scope > .panel > .header .input-title-field', step); }
  function setLabel(step, label) {
    var op = step.dataset.op, field = titleField(step), word = shown(OPS[op]) || op;
    label = clean(label, op);
    if (label) step.dataset.label = label; else delete step.dataset.label;
    if (field) {
      q('.label', field.parentNode).textContent = word;
      field.placeholder = word;        // unseen; it gives the empty field its width
      field.value = label;
      field.readOnly = lab.dataset.run === 'on';   // the Runner shows the chain, nothing is written there
      return step;
    }
    var name = q('.name', step);
    name.textContent = label || word;
    if (label || word !== op) name.dataset.tooltip = op; else delete name.dataset.tooltip;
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
    add(null, source.dataset.label || shown(op));
    (op.params || []).forEach(function (p) { add(p.name, p.default == null ? '\u2013' : String(p.default)); });
    list.appendChild(table);
  }
  function keep(from, to) {
    // what the step is and where its fields read from goes along through every change of face
    if (from.dataset.id) to.dataset.id = from.dataset.id;
    if (from.dataset.sources) to.dataset.sources = from.dataset.sources;
    if (from.dataset.values) to.dataset.values = from.dataset.values;
    if (from.dataset.instruction) to.dataset.instruction = from.dataset.instruction;
    if (from.dataset.error && to.dataset.state === 'failed') to.dataset.error = from.dataset.error;
    if (from.dataset.stamp && to.dataset.state !== 'idle') to.dataset.stamp = from.dataset.stamp;   // a resting gate is undecided
    // the dot of a resting step follows the values it now carries (a paid model: pink)
    if ((!to.dataset.state || to.dataset.state === 'idle') && OPS[to.dataset.op] && !OPS[to.dataset.op].gate) restDot(to, OPS[to.dataset.op]);
    return fillGate(fillForm(to));
  }
  /* A form says how a parameter is laid out, the vocabulary says what it holds (user
     2026-12-04: design in Penpot, logic from the vocabulary's code). A part of a form that
     stands for a parameter carries data-param (the bracket behind its name in Penpot). What
     is drawn inside it is a sample: the first option of a row is the pattern, any further
     drawn ones are dropped, and the row gets one option per choice of the parameter. A
     switch (bool) keeps its one drawn option. What the user picks is the step's own
     (data-values, {parameter: value}) and goes along through every change of face; a
     parameter nobody touched is not in there and runs on the vocabulary's default. */
  function valuesOf(el) { try { return JSON.parse(el.dataset.values || '{}'); } catch (e) { return {}; } }
  function paramOf(el, name) { return ((OPS[el.dataset.op] || {}).params || []).filter(function (p) { return p.name === name; })[0]; }
  function isTrue(v) { return v === true || v === 'true' || v === 1 || v === '1'; }
  /* Choices that exist only at run time (param.choices_from in the vocabulary: the tables
     of the database, the style packs on the disk, the fields of the table another
     parameter names - "fields:table"). The form asks the script-runner once per source
     and argument and fills the choice when the answer is there; until then, and when
     there is nothing to choose, the field says so and offers nothing. A changed `table`
     asks again for the fields (setValue). */
  var CHOICES = {};   // "source|argument" -> the values, or 'wait' while the question is out
  function choiceKey(el, param) {
    var from = param.choices_from.split(':'), dep = from[1] || '', arg = '';
    if (dep) { var values = valuesOf(el), other = paramOf(el, dep) || {}; arg = values[dep] != null ? values[dep] : (other.default || ''); }
    return { source: from[0], dep: dep, arg: String(arg), key: from[0] + '|' + arg };
  }
  function dynamicChoices(el, param) {
    var k = choiceKey(el, param);
    if (Array.isArray(CHOICES[k.key])) return CHOICES[k.key];
    if (CHOICES[k.key] !== 'wait') {
      CHOICES[k.key] = 'wait';
      fetch(API_BASE + '/sr/pipeline/choices?source=' + encodeURIComponent(k.source) + (k.dep ? '&' + encodeURIComponent(k.dep) + '=' + encodeURIComponent(k.arg) : ''))
        .then(function (r) { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); })
        .then(function (d) { CHOICES[k.key] = d.choices || []; }, function () { CHOICES[k.key] = []; })   // no answer: nothing to choose, asked once
        .then(function () { qa(LARGE).forEach(function (step) { if (step.dataset.op === el.dataset.op) fillForm(step); }); });
    }
    return null;   // not known yet
  }
  /* A part that stands for a parameter holds ONE field, and its kind is the drawing's:
     options (radio, check), a pulldown, a toggle, a stepped number (input-value) or a line
     of text (input). What the field offers and where it starts is the vocabulary's. A part
     with several text fields (width and height of a format) is not one field and is left
     as drawn; a field with a source chip (input-source) is the port's business, see
     showSource. A number's range - smallest, largest, step - and the unit behind it are the
     parameter's too (min, max, step, unit): a slider or a stepped number takes them over
     from the drawn sample's, and a unit the vocabulary does not name is not shown. */
  function word(choice) { return choice === '' ? 'auto' : String(choice).replace(/_/g, ' '); }   // the word as a person reads it, the value as the vocabulary takes it
  function textOf(part) {
    var fields = qa('.input', part);
    return fields.length === 1 && !q('.input-source', part) ? q('.input-field', fields[0]) : null;
  }
  /* Two more kinds of field (vocabulary: param.kind). A PAIR is one value made of two
     numbers, joined by the parameter's sign (pair: "x" -> 1024x768): the part holds two
     text fields, and only both together are a value. MULTI is several of the choices at
     once, written as a comma list: the part holds chips that stay pressed (select-chip,
     base.js flips aria-pressed), one per choice; the drawn ones are samples. */
  function pairOf(part, param) {
    var fields = qa('.input', part);
    return param && param.pair && fields.length === 2 && !q('.input-source', part)
      ? fields.map(function (f) { return q('.input-field', f); }) : null;
  }
  // what the two fields of a pair are called: a size is the only pair there is so far
  var PAIR_LABELS = { x: ['Width', 'Height'] };
  function chipsOf(part, param) {
    var chips = qa('.select-chip', part).filter(function (c) { return !c.classList.contains('select-chip--removable'); });
    return param && param.kind === 'multi' && chips.length ? chips : null;
  }
  function chipText(chip, text) {
    var node = [].filter.call(chip.childNodes, function (n) { return n.nodeType === 3; })[0];
    if (node) node.nodeValue = text; else chip.insertBefore(document.createTextNode(text), chip.firstChild);
  }
  /* A parameter can be made from others (vocabulary: follows, sizes - a size from ratio
     and size preset). While nobody typed a value of its own, its field shows what the
     others make; it is not the step's value then, the handler makes it the same way. */
  function madeFrom(el, param) {
    if (!param.follows || !param.follows.length || !param.sizes) return null;
    var values = valuesOf(el), at = param.sizes;
    for (var i = 0; i < param.follows.length && at; i++) {
      var other = paramOf(el, param.follows[i]) || {};
      var now = values[other.name] != null ? values[other.name] : other.default;
      at = now == null ? null : at[now];
    }
    return typeof at === 'string' ? at : null;
  }
  /* A parameter can count only while another one holds certain values (vocabulary:
     only_when - a start image says nothing to text-to-video). Its row is not there
     meanwhile (user 2026-12-14: what does not count is taken away, not dimmed - for every
     vocabulary). A row is hidden; a cell of a row that others share keeps its place and
     is only not shown (`is-away`, base.css), with the line that parts it from its
     neighbour - the cells that stay must not jump. What holds nothing but hidden rows
     goes with them: the shared row, a column, the advanced part and the line above it. */
  function counts(el, param, values) {
    var when = param.only_when;
    values = values || valuesOf(el);
    return !when || Object.keys(when).every(function (name) {
      var other = paramOf(el, name) || {}, now = values[name] != null ? values[name] : other.default;
      return when[name].indexOf(String(now)) >= 0;
    });
  }
  function isCell(part) { return /(^|\s)cell-/.test(part.className); }
  function reach(part, on) {
    part.inert = !on;
    // the page's own mark: `inert` alone will not do, a closed expander makes its content inert as well
    if (on) delete part.dataset.out; else part.dataset.out = '';
    // a cell's way of going is its row's business (tidy); one that counts again shows at once
    if (!isCell(part)) part.classList.toggle('is-hidden', !on);
    else if (on) part.classList.remove('is-hidden', 'is-away');
  }
  function out(part) { return part.dataset.out != null; }
  function gone(part) { return out(part) || part.classList.contains('is-hidden'); }
  function tidy(el) {
    // innermost first: a shared row, then the column it stands in, then the advanced part
    qa('[class*="row-"], .col, .advanced', el).reverse().forEach(function (holder) {
      if (holder.hasAttribute('data-param')) return;
      var parts = qa('[data-param]', holder);
      if (!parts.length) return;
      var empty = parts.every(function (part) {
        for (var at = part; at && at !== holder; at = at.parentNode) if (gone(at)) return true;
        return false;
      });
      holder.classList.toggle('is-hidden', empty);
      if (holder.classList.contains('advanced')) {
        var line = holder.previousElementSibling;
        if (line && line.classList.contains('static-divider')) line.classList.toggle('is-hidden', empty);
      }
      if (holder.classList.contains('col')) { lines(holder); return; }
      if (!/(^|\s)row-/.test(holder.className)) return;
      /* The cells of a shared row. Two or more that count: the others keep their place
         unseen, so the ones that stay do not jump. One alone has the row to itself
         (user 2026-12-16): the others are taken out, it grows to the row's width and
         its label stands where every row's label stands. */
      var kids = qa(':scope > *', holder), cells = kids.filter(function (k) { return k.hasAttribute('data-param') && isCell(k); });
      var alone = cells.filter(function (c) { return !out(c); }).length === 1;
      cells.forEach(function (c) {
        c.classList.toggle('is-hidden', out(c) && alone);
        c.classList.toggle('is-away', out(c) && !alone);
      });
      // the lines between the cells: one shows only between two cells that show
      kids.forEach(function (kid, i) {
        if (!kid.classList.contains('static-divider')) return;
        var before = kids[i - 1], after = kids[i + 1], off = !!((before && out(before)) || (after && out(after)));
        kid.classList.toggle('is-hidden', off && alone);
        kid.classList.toggle('is-away', off && !alone);
      });
    });
  }
  /* A line drawn between the rows of a column parts what stands above it from what
     stands below. With nothing showing on one of its sides it parts nothing and goes. */
  function lines(col) {
    var kids = qa(':scope > *', col), isLine = function (k) { return k.classList.contains('static-divider'); };
    var shows = function (k) { return !isLine(k) && !k.classList.contains('is-hidden'); };
    kids.forEach(function (kid, i) {
      if (!isLine(kid)) return;
      var above = false, below = false, j;
      for (j = i - 1; j >= 0 && !isLine(kids[j]); j--) above = above || shows(kids[j]);
      for (j = i + 1; j < kids.length && !isLine(kids[j]); j++) below = below || shows(kids[j]);
      // nothing above up to the line before: that line (or the column's top) already stands there
      kid.classList.toggle('is-hidden', !(above && below));
    });
  }
  /* The choices a parameter offers can hang on another one (vocabulary: choices_when - a
     size tier only shows for the model that makes it). A value of the other parameter
     that is not named offers none. */
  function offered(el, param, choices, values) {
    var when = param.choices_when;
    if (!when) return choices;
    values = values || valuesOf(el);
    Object.keys(when).forEach(function (name) {
      var other = paramOf(el, name) || {}, now = values[name] != null ? values[name] : other.default;
      var only = when[name][String(now)] || [];
      choices = choices.filter(function (choice) { return only.indexOf(choice) >= 0; });
    });
    return choices;
  }
  function listOf(value) { return value == null ? [] : String(value).split(',').map(function (v) { return v.trim(); }).filter(Boolean); }
  function sliderOf(part) {
    // a slider that stands for a parameter itself (one of several in a row-slider-many)
    if (part.getAttribute('role') === 'slider') return part;
    var all = qa('[role="slider"]', part);
    return all.length === 1 ? all[0] : null;
  }
  // the vocabulary's range and unit onto a placed slider or stepped number
  function setRange(root, param) {
    ['min', 'max', 'step'].forEach(function (k) { if (param[k] != null) root.dataset[k] = String(param[k]); });
    // a whole number counts in ones unless the vocabulary says otherwise: the drawn sample's step
    // (0.1) would show "8.0" for a limit of 8
    if (param.type === 'int' && param.step == null) root.dataset.step = '1';
    var unit = q('.value > .unit', root), value = q('.value', root);
    if (unit) unit.textContent = param.unit || '';
    // the widest number the field can show keeps its width still (the compiled twin reads data-widest)
    if (value && value.dataset.widest != null && param.max != null) {
      value.dataset.widest = Number(param.max).toFixed(((String(param.step == null ? '' : param.step)).split('.')[1] || '').length) + (param.unit || '');
    }
  }
  /* The field that shows a result (static-preview) keeps a shape, and the shape is the one
     the step will make: the compiled CSS reads --media-ratio, and the parameter that
     decides the proportions says what each of its values stands for (shapes, from the
     vocabulary: {"portrait": "2 / 3"}). A value that is not named and reads WxH is its own
     shape. No such parameter, no value or one that says nothing: the variable is taken
     away and the preview keeps the shape it is drawn in. */
  function shapeForm(el) {
    var op = OPS[el.dataset.op], values = valuesOf(el), ratio = '';
    // exact pixels win over a named ratio, as in the handler: the parameter without
    // names (a size, WxH) is asked first, whatever the order of declaration
    var deciding = ((op && op.params) || []).filter(function (p) { return p.shapes; });
    deciding.sort(function (a, b) { return Object.keys(a.shapes).length - Object.keys(b.shapes).length; });
    deciding.forEach(function (param) {
      if (!param.shapes || ratio) return;
      var now = values[param.name] != null ? values[param.name] : param.default, size;
      if (now == null) return;
      now = String(now).trim().toLowerCase();
      if (param.shapes[now]) ratio = param.shapes[now];
      else if ((size = /^(\d+)\s*[x×*]\s*(\d+)$/.exec(now)) && +size[1] && +size[2]) ratio = size[1] + ' / ' + size[2];
    });
    if (ratio) el.style.setProperty('--media-ratio', ratio); else el.style.removeProperty('--media-ratio');
    return el;
  }
  /* Why a step failed, as a row of its own in the form (row-error; a copy of it stands in
     the pattern form, that is where it is taken from): right behind the row of the
     parameter the reason is about, or on top of the first column where it is about none.
     The reason is the step's (data-error: {param, text}) and goes when the state does. */
  function errorRow(el) {
    qa('.row-error', el).forEach(function (r) { r.remove(); });
    var said = null;
    try { said = JSON.parse(el.dataset.error || 'null'); } catch (e) { said = null; }
    var sample = TPL.forms.pattern && q('.row-error', TPL.forms.pattern);
    if (!said || !said.text || !sample || el.dataset.state !== 'failed') return;
    var row = sample.cloneNode(true), label = q('.label', row);
    if (label) label.textContent = said.text;
    var at = said.param ? q('[data-param="' + said.param + '"]', el) : null;
    // a parameter that shares a row (a cell of a double row): the reason goes behind the whole row
    while (at && !/(^|\s)row-/.test(at.className) && at.parentNode && at.parentNode !== el) at = at.parentNode;
    var col = q('.cols > .col', el);
    if (at && at.parentNode && /(^|\s)row-/.test(at.className)) at.parentNode.insertBefore(row, at.nextSibling);
    else if (col) {
      // on top of the column, below the divider that opens it
      var top = col.firstElementChild;
      col.insertBefore(row, top && top.classList.contains('static-divider') ? top.nextSibling : top);
    }
  }
  // the cross on the message puts it away; the step stays failed (its edge and dot say so)
  document.addEventListener('click', function (e) {
    var cross = e.target.closest ? e.target.closest('.lab-chain .row-error .trigger') : null, el = cross && cross.closest(STEP);
    if (!el) return;
    delete el.dataset.error;
    errorRow(el);
  });
  function fillForm(el) {
    shapeForm(el);
    errorRow(el);
    // a slider that comes into the page after it was loaded has not been put yet (base.js sweeps once)
    qa('[role="slider"]', el).forEach(function (r) { if (q(':scope > .track', r)) window.inputSliderSet(r); });
    if (!el.dataset.form) return el;
    var values = valuesOf(el);
    qa('[data-param]', el).forEach(function (part) {
      var param = paramOf(el, part.dataset.param);
      if (!param) return;
      reach(part, counts(el, param));
      // what the parameter does, in the vocabulary's own words, on its label: the page's
      // tooltip (base.js) shows it. Nobody knows what "Prepare" does, and there was nowhere
      // to look it up (user 2026-12-08). A label inside a cell of its own row counts, not
      // one of a row further in.
      var name = qa('.cell-label .label', part).filter(function (l) { return l.closest('[data-param]') === part; })[0];
      if (name && param.desc) name.dataset.tooltip = param.desc;
      var now = values[param.name] != null ? values[param.name] : param.default;
      // what a row of options or a pulldown offers: the choices, or - where the parameter is free
      // text with named formats (portrait, or a size typed out) - those names
      var choices = param.choices && param.choices.length ? param.choices : Object.keys(param.shapes || {});
      var asked = param.choices_from ? dynamicChoices(el, param) : undefined;
      if (param.choices_from) choices = asked || [];
      choices = offered(el, param, choices, values);
      var options = qa('.select-radio-option, .select-check-option', part), sample = options[0];
      var pulldown = q('.select-pulldown', part), toggle = q('.toggle > input', part), number = q('.input-value', part), text = textOf(part);
      var slider = sliderOf(part);
      var pair = pairOf(part, param), chips = chipsOf(part, param);
      if (pair) {
        var shown = now != null ? now : madeFrom(el, param);
        var halves = shown == null ? [] : String(shown).toLowerCase().split(param.pair);
        var names = PAIR_LABELS[param.pair] || [];
        pair.forEach(function (field, i) {
          field.value = halves.length === 2 ? halves[i].trim() : '';
          field.setAttribute('inputmode', 'numeric');
          var label = q('.label', field.parentNode);
          if (label && names[i]) label.textContent = names[i];
        });
        return;
      }
      if (chips) {
        if (!choices.length) return;   // nothing to choose (yet): the samples stay as drawn
        var pressed = listOf(now), first = chips[0];
        chips.slice(1).forEach(function (c) { c.remove(); });
        choices.forEach(function (choice, i) {
          var chip = i ? first.cloneNode(true) : first;
          if (i) first.parentNode.appendChild(chip);
          chip.dataset.value = choice;
          chipText(chip, word(choice));
          chip.setAttribute('aria-pressed', pressed.indexOf(choice) >= 0 ? 'true' : 'false');
        });
        return;
      }
      // a colour (select-color): the swatch shows the step's colour; base.js paints it
      var swatch = q('.select-color', part);
      if (swatch) { if (window.selectColorSet) window.selectColorSet(swatch, now || '#000000'); return; }
      /* A switch (select-switch, row-select-switch-fourth) is a row of options in another
         dress: one key per choice, the chosen one lit (aria-checked). The first drawn key
         is the sample; base.js lights the key that is clicked and says so (switch-change). */
      var rail = q('.select-switch', part);
      if (rail) {
        if (!choices.length) return;
        // the sample is the key that is drawn lit, where there is one: it carries the tone the
        // lit key has in this switch (a gray switch lights gray)
        var keys = qa(':scope > .select-switch-option', rail);
        var firstKey = keys.filter(function (k) { return k.getAttribute('aria-checked') === 'true' && !k.classList.contains('is-hidden'); })[0] || keys[0];
        if (!firstKey) return;
        keys.forEach(function (k) { if (k !== firstKey) k.remove(); });
        choices.forEach(function (choice, i) {
          var key = i ? firstKey.cloneNode(true) : firstKey, words = q('.label', key), lit = String(now) === choice;
          if (i) rail.appendChild(key);
          key.dataset.value = choice;
          key.classList.remove('is-in', 'is-hidden');
          if (words) words.textContent = word(choice);
          key.setAttribute('aria-checked', String(lit));
          key.setAttribute('tabindex', lit ? '0' : '-1');
        });
        return;
      }
      if (sample) {
        options.slice(1).forEach(function (o) { o.remove(); });
        var input = q('input', sample);
        if (param.type === 'bool') { input.checked = isTrue(now); return; }
        if (!choices.length) return;
        var last = sample, group = 'param-' + idOf(el) + '-' + param.name, boxes = [];
        choices.forEach(function (choice, i) {
          var option = i ? sample.cloneNode(true) : sample, box = q('input', option), label = q('.label', option);
          if (i) { last.parentNode.insertBefore(option, last.nextSibling); last = option; }
          box.name = group; box.value = choice; box.removeAttribute('checked');
          boxes.push(box);
          if (label) label.textContent = word(choice);
        });
        // only once all of them stand in the group: a checked sample cloned into its own
        // radio group takes the mark away from the one before, and a form filled a second
        // time (a linked parameter) ended with nothing chosen
        boxes.forEach(function (box) { box.checked = String(now) === box.value; });
      } else if (pulldown) {
        var menu = q('.menu', pulldown), first = menu && q('.option', menu);
        if (first && param.choices_from && !choices.length) {
          // nothing to offer: the one line says why, and cannot be chosen
          if (pulldown.dataset.empty == null) pulldown.dataset.empty = q('.value', pulldown).textContent;
          qa('.option', menu).slice(1).forEach(function (o) { o.remove(); });
          delete first.dataset.value;
          first.textContent = asked === null ? 'loading \u2026' : 'nothing to choose';
          first.classList.remove('is-selected', 'is-focus'); first.classList.add('is-disabled'); first.setAttribute('aria-disabled', 'true');
          window.selectPulldownSet(pulldown, null, pulldown.dataset.empty);
          return;
        }
        if (!first || !choices.length) return;
        first.removeAttribute('aria-disabled');
        if (pulldown.dataset.empty == null) pulldown.dataset.empty = q('.value', pulldown).textContent;   // the drawn placeholder
        qa('.option', menu).slice(1).forEach(function (o) { o.remove(); });
        var chosen = null;
        choices.forEach(function (choice, i) {
          var option = i ? first.cloneNode(true) : first;
          if (i) menu.appendChild(option);
          option.dataset.value = choice; option.textContent = word(choice); option.classList.remove('is-disabled');
          if (now != null && String(now) === choice) chosen = option;
        });
        if (param.more) {
          // the vocabulary's list is a selection: its note stands below the choices in the
          // drawn disabled look, and cannot be chosen (base.js skips disabled options)
          var note = first.cloneNode(true);
          delete note.dataset.value;
          note.textContent = param.more;
          note.classList.remove('is-selected', 'is-focus');
          note.classList.add('is-disabled');
          note.setAttribute('aria-disabled', 'true');
          menu.appendChild(note);
        }
        window.selectPulldownSet(pulldown, chosen, pulldown.dataset.empty);
      } else if (toggle) {
        toggle.checked = isTrue(now);
      } else if (slider) {
        setRange(slider, param);
        // no default: the lower end, not the number the sample happened to be drawn with
        window.inputSliderSet(slider, now != null && !isNaN(parseFloat(now)) ? now : slider.dataset.min || 0);
      } else if (number) {
        setRange(number, param);
        if (now != null && !isNaN(parseFloat(now))) window.inputValueSet(number, now);
        else {
          // no start: the field is empty - the number the sample was drawn with (1.5) is no value of this parameter
          var blank = q(':scope > .value > .number > input', number);
          if (blank) { blank.value = ''; blank.parentNode.dataset.value = ''; delete number.dataset.value; }
        }
      } else if (text) {
        text.value = now != null ? now : '';
      }
    });
    tidy(el);
    return el;
  }
  // what is set in a form is the step's own (data-values); an emptied text falls back to the vocabulary's default
  function setValue(target, value) {
    var part = target.closest ? target.closest('[data-param]') : null, el = part && part.closest(STEP);
    var param = el && paramOf(el, part.dataset.param);
    if (!param) return;
    var values = valuesOf(el);
    if (value === '' && (!(param.choices || []).length || param.kind === 'multi')) delete values[param.name]; else values[param.name] = value;
    // parameters that hang together (vocabulary: sets, follows): a size preset turns the
    // ratio to the form it is named for, and a value typed into a field made from this
    // parameter gives way - the last click decides
    var all = OPS[el.dataset.op].params || [], linked = false;
    Object.keys(param.sets || {}).forEach(function (name) { if (paramOf(el, name)) { values[name] = param.sets[name]; linked = true; } });
    var moved = [param.name].concat(Object.keys(param.sets || {}));
    all.forEach(function (p) {
      if (p !== param && (p.follows || []).some(function (name) { return moved.indexOf(name) >= 0; })) { delete values[p.name]; linked = true; }
    });
    // a row that counts only for some values of this parameter (only_when) is looked at again
    if (all.some(function (p) { return p.only_when && p.only_when[param.name]; })) linked = true;
    // a choice that this parameter narrows (choices_when): a value it no longer offers is no value
    all.forEach(function (p) {
      if (!p.choices_when || !p.choices_when[param.name]) return;
      linked = true;
      if (values[p.name] != null && offered(el, p, p.choices || [], values).indexOf(String(values[p.name])) < 0) delete values[p.name];
    });
    if (Object.keys(values).length) el.dataset.values = JSON.stringify(values); else delete el.dataset.values;
    shapeForm(el);
    if (param.runs_on) restDot(el, OPS[el.dataset.op]);
    if (linked) fillForm(el);
    // a choice that hangs on this parameter (the fields of the chosen table) is asked for again
    var hangs = (OPS[el.dataset.op].params || []).filter(function (p) { return p.choices_from && p.choices_from.split(':')[1] === param.name; });
    if (hangs.length) {
      hangs.forEach(function (p) { delete values[p.name]; });   // a field of the table before is no field of this one
      if (Object.keys(values).length) el.dataset.values = JSON.stringify(values); else delete el.dataset.values;
      fillForm(el);
    }
  }
  document.addEventListener('change', function (e) {
    var input = e.target, part = input.closest ? input.closest('[data-param]') : null;
    if (!part) return;
    if (input.closest('.toggle')) { setValue(input, input.checked); return; }
    if (!input.closest('.select-radio-option, .select-check-option')) return;
    var el = part.closest(STEP), param = el && paramOf(el, part.dataset.param);
    setValue(input, param && param.type === 'bool' ? input.checked : input.value);
  });
  document.addEventListener('pulldown-change', function (e) { setValue(e.target, e.detail.value); });
  document.addEventListener('color-change', function (e) { if (e.target.closest && e.target.closest('[data-param]')) setValue(e.target, e.detail.value); });
  document.addEventListener('switch-change', function (e) { if (e.target.closest && e.target.closest('[data-param]')) setValue(e.target, e.detail.value); });
  document.addEventListener('value-change', function (e) { if (e.target.closest('.input-value, [role="slider"]')) setValue(e.target, e.detail.value); });
  document.addEventListener('input', function (e) {
    var part = e.target.closest ? e.target.closest('[data-param]') : null;
    if (!part) return;
    if (e.target === textOf(part)) { setValue(e.target, e.target.value); return; }
    var el = part.closest(STEP), param = el && paramOf(el, part.dataset.param), pair = pairOf(part, param);
    if (pair && pair.indexOf(e.target) >= 0) {
      // digits only, and a value only when both halves are there: "1024x" is no size
      e.target.value = e.target.value.replace(/\D/g, '');
      setValue(e.target, pair[0].value && pair[1].value ? pair[0].value + param.pair + pair[1].value : '');
    }
  });
  document.addEventListener('click', function (e) {
    var chip = e.target.closest ? e.target.closest('[data-param] .select-chip') : null;
    if (!chip || chip.disabled) return;
    var part = chip.closest('[data-param]'), el = part.closest(STEP), param = el && paramOf(el, part.dataset.param);
    if (!chipsOf(part, param)) return;
    // after base.js has flipped the chip, whichever of the two listeners ran first
    setTimeout(function () {
      var said = chipsOf(part, param).filter(function (c) { return c.getAttribute('aria-pressed') === 'true'; }).map(function (c) { return c.dataset.value; });
      setValue(chip, said.join(','));
      if (!said.length) fillForm(el);   // nothing pressed is no value: the default shows again
    }, 0);
  });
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
  /* A vocabulary with a form drawn for it (`vocab.default.large (clip.generate)`) opens
     too. Only the form is its own: the header, the ports and every state stay the ones
     drawn once, so the form's parts take the place of the plain form below the header.
     data-form is the address of the form's rules; a running or finished step shows no
     form and carries none. */
  function opens(op) { return !!(OPENS[op.name] || (!op.gate && formFor(op))); }
  /* A vocabulary without a form of its own gets one put together from the pattern form
     (`vocab.default.large (pattern)`): one row per KIND of parameter is drawn there
     (`row-toggle-fourth (bool)`, the kinds are the vocabulary's: param.kind), and every
     parameter gets a copy of its kind's row with its own name and label. The first column
     holds the parameters of the main area in the vocabulary's order, the second the
     expander with the advanced ones; a vocabulary without advanced parameters has one
     column, and so has one with a single advanced parameter: that one stands in the main
     area, an expander is for two or more. Dividers stand where the pattern has them: on
     top of a column and above the expander. A kind the pattern has no row for takes the row for text. The result is
     kept: a form is built once per vocabulary. A drawn form always wins. */
  var MADE = {};
  function formFor(op) {
    if (op.gate) return null;
    if (TPL.forms[op.name]) return TPL.forms[op.name];
    if (MADE[op.name] !== undefined) return MADE[op.name];
    return (MADE[op.name] = TPL.forms.pattern && (op.params || []).length ? madeForm(op, TPL.forms.pattern) : null);
  }
  function madeForm(op, pattern) {
    /* The frame of a step: header, cols (the parameters), advanced (an expander over the
       whole width whose content is laid out in columns again) and footer, lines between
       them. Both pairs of columns are rows that wrap: at the width of a step the second
       column stands below the first, wider they stand side by side. The parameters fill
       the columns of `cols` half and half, the advanced ones those of the expander, as
       scripts/penpot-form-build.py does for a drawn form. Without advanced parameters the
       part and the line above it go, and so does a second column that got nothing. */
    var form = pattern.cloneNode(true), cols = qa(':scope > .panel > .cols > .col', form);
    var rowOf = function (kind) { return q('[data-param="' + kind + '"]', pattern) || q('[data-param="text"]', pattern); };
    var advanced = q(':scope > .panel > .advanced', form), expander = advanced && q('.view-expander', advanced);
    var inner = expander ? qa('.content-inner > .col', expander) : [];
    if (!cols.length || !expander || !inner.length) return null;   // not the build the rule is written for: left to the drawn forms
    var row = function (param) {
      var from = rowOf(param.kind);
      if (!from) return null;
      var r = from.cloneNode(true), label = q('.cell-label .label', r);
      r.dataset.param = param.name;
      if (label) label.textContent = param.label || param.name;
      return r;
    };
    var fill = function (box, params) { params.forEach(function (param) { var r = row(param); if (r) box.appendChild(r); }); };
    var main = op.params.filter(function (p) { return !p.advanced; }), more = op.params.filter(function (p) { return p.advanced; });
    // an expander for one setting hides it behind a click and saves nothing: a single
    // advanced parameter stands in the main area, after the others (user 2026-12-08)
    if (more.length === 1) { main = main.concat(more); more = []; }
    // a column keeps the line it is drawn with on top; its sample rows go
    var spread = function (pair, params) {
      pair.slice(2).forEach(function (c) { c.remove(); });
      pair = pair.slice(0, 2);
      pair.forEach(function (c) { qa(':scope > :not(.static-divider)', c).forEach(function (r) { r.remove(); }); });
      var half = pair.length > 1 ? Math.ceil(params.length / 2) : params.length;
      fill(pair[0], params.slice(0, half));
      if (pair[1]) { if (params.length > half) fill(pair[1], params.slice(half)); else pair[1].remove(); }
    };
    spread(cols, main);
    if (more.length) spread(inner, more);
    else {
      var line = advanced.previousElementSibling;
      if (line && line.classList.contains('static-divider')) line.remove();
      advanced.remove();
    }
    return form;   // data-form stays "pattern": that is the address of the form's rules
  }
  function withForm(el, form) {
    var panel = q(':scope > .panel', el), from = q(':scope > .panel', form);
    if (!panel || !from) return el;
    qa(':scope > :not(.header)', panel).forEach(function (part) { part.remove(); });
    qa(':scope > :not(.header)', from).forEach(function (part) { panel.appendChild(part.cloneNode(true)); });
    el.dataset.form = form.dataset.form;
    return el;
  }
  var serial = 0;
  function makeLarge(op, state, label) {
    // A step that failed shows its FORM again, not a face of its own (user 2026-12-11): the
    // reason stands as a row at the place it is about, and the value can be put right there.
    // That the step failed shows in its red edge and dot, which the classes of the drawn
    // vocab.done.large.red give the panel. A gate has no form and keeps its own face.
    var face = state === 'failed' && !op.gate ? null : tpl(op).largeBy[state], form = !face && formFor(op);
    var el = (face || tpl(op).large).cloneNode(true);
    if (form) withForm(el, form);
    dress(el, op, label);
    var n = ++serial;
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

  /* ── the sidebar: one section per group, the ops as pills ──────────────── */

  /* The search is a filter: every letter typed leaves the pills whose label or name (or
     whose section's name) contains the text, and the sections that still hold one. */
  function filterPills(text) {
    var term = text.trim().toLowerCase(), any = false;
    qa('.view-expander', sidebar).forEach(function (sec) {
      var group = q('.label', sec).textContent.toLowerCase(), left = 0;
      qa('.content-inner > .vocab', sec).forEach(function (pill) {
        var words = pill.dataset.op + ' ' + shown(OPS[pill.dataset.op]) + ' ' + group;
        var hit = !term || words.toLowerCase().indexOf(term) >= 0;
        pill.classList.toggle('lab-out', !hit);
        if (hit) left++;
      });
      sec.classList.toggle('lab-out', !left);
      any = any || !!left;
    });
    q('.lab-none', sidebar).classList.toggle('lab-out', any);
  }

  /* The drawn sidebar keeps its header and its search field; its sample sections give
     way to one section per group (what a step does for the chain: read, generate, ...),
     in the order the vocabulary declares, the pills straight in the section's content
     (which wraps them, as drawn). An op without a group - the stand-ins - falls back to
     its bucket, after the declared groups. The sections lie in the sidebar's sections
     part, the drawn place for them below the header and the field. */
  function fillSidebar(ops, live, groups) {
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
    var byGroup = {};
    ops.forEach(function (op) { var g = op.group || op.bucket || ''; OPS[op.name] = op; (byGroup[g] = byGroup[g] || []).push(op); });
    var order = (groups || []).filter(function (g) { return byGroup[g]; });
    Object.keys(byGroup).sort().forEach(function (g) { if (order.indexOf(g) < 0) order.push(g); });
    order.forEach(function (group) {
      var sec = TPL.expander.cloneNode(true);
      q('.label', sec).textContent = group.charAt(0).toUpperCase() + group.slice(1);
      var inner = q('.content-inner', sec);
      inner.textContent = '';
      byGroup[group].sort(function (a, b) { return shown(a).localeCompare(shown(b)); })
        .forEach(function (op) { inner.appendChild(makePill(op)); });
      list.appendChild(sec);
    });
    sidebarBox.insertBefore(sidebar, sidebarBox.firstChild);
    // The drawing knows the folded sidebar as a variant; the lab's switch is data-vocabs
    // (buttons, the grip, a test), so the variant follows it from one place.
    var follow = function () { sidebar.classList.toggle(SIDEBAR + '--closed', lab.dataset.vocabs === 'closed'); };
    new MutationObserver(follow).observe(lab, { attributes: true, attributeFilter: ['data-vocabs'] });
    follow();
    // not drawn: the folded sidebar opens on a click anywhere, the open one folds on its header
    sidebar.addEventListener('click', function (e) {
      if (lab.dataset.vocabs === 'closed') lab.dataset.vocabs = 'open';
      else if (e.target.closest('.' + SIDEBAR + ' > .header')) lab.dataset.vocabs = 'closed';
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
      // a joint is open where the types miss, and where the lower step does not read the
      // step above at all (its field is typed, or reads a named step). A fan port stays
      // as it is: it is connected, only not to its neighbour.
      var rel = i ? relation(outs[i - 1], portIn(op)) : null;
      if (!rel || (rel === 'fit' && readsAbove(row[i], row, i, outs[i - 1]))) continue;
      shy.push(isFanOut(row[i - 1]) ? null : port(row[i - 1], 'out'), isFanIn(row[i]) ? null : port(row[i], 'in'));
    }
    qa('.lab-shy').forEach(function (port) { if (shy.indexOf(port) < 0) port.classList.remove('lab-shy'); });
    shy.forEach(function (port) { if (port) port.classList.add('lab-shy'); });
    // while a step is carried it is out of the chain: what reads it keeps its source until it lands
    if (!drag || !drag.started || drag.landed) syncSources();
  }

  /* ── where a field's value comes from ──────────────────────────────────────
     A parameter that takes a value from a step (Param.takes in the vocabulary: text, image,
     audio, any) reads the step above ("previous"), what is typed ("custom"), or a named
     step further up. The drawn field with its chip (input-source, base.js) shows and
     changes that; the lab fills its menu, remembers the choice on the step and shows it
     at the port.

     data-id       the step's name for the engine, kept through every change of face
     data-sources  {"<param>": {"from": "<id>"} and/or {"text": "…"}}; a parameter that is
                   not in it reads the step above. "text" alone is "custom", also while
                   nothing is typed yet; beside "from" it is what was typed before a step
                   was chosen, and it comes back with "custom".

     "previous" goes along when the chain is reordered, a named step stays named. A named
     step that is taken away or carried below its reader is no source any more: the field
     falls back. "previous" is offered only where the step above hands on something the
     parameter takes (a picture is no prompt); where it is not, a field without a choice
     of its own is "custom" (user 2026-12-02), and so is the field of a first step. The
     gate is no source, it only hands on.

     A step whose field is typed or reads a named step does not read the step above: the
     joint between the two is open, as between two types that miss - but that is no fault,
     the run goes on. (Which parameter stands for the input from above is not in the
     vocabulary; the lab takes the field it shows, and only for an op whose input may be
     absent - consumes_optional.)

     A form may hold several such fields (music.generate: prompt, lyrics, ref_audio): each
     row that stands for a parameter (data-param) shows that parameter's source. The op's
     FIRST parameter that takes a value is the one the input from above is meant for, and
     only it reads "previous" without being told; another one is "custom" until "previous"
     is chosen for it (prev in data-sources) - two fields must not both drink from the
     step above just because its type fits. A face without such rows (the plain large
     face, one field) shows the first parameter. */
  var ids = 0;
  function idOf(el) { return el.dataset.id || (el.dataset.id = 's' + (++ids)); }
  function sourcesOf(el) { try { return JSON.parse(el.dataset.sources || '{}'); } catch (e) { return {}; } }
  function setSources(el, map) {
    Object.keys(map).forEach(function (k) { if (!map[k] || (!map[k].from && map[k].text == null && !map[k].prev)) delete map[k]; });
    if (Object.keys(map).length) el.dataset.sources = JSON.stringify(map); else delete el.dataset.sources;
  }
  function takers(op) { return (op.params || []).filter(function (p) { return p.takes; }); }
  function isFirstTaker(op, param) { var first = takers(op)[0]; return !!first && first.name === param.name; }
  function isFanIn(el) { return !!q(':scope > .static-port-in--fan-in', el); }
  function two(n) { return (n < 10 ? '0' : '') + n; }
  // a step as a field names it: its place in the chain and its name
  function nameAt(el, index) { return two(index + 1) + ' ' + (el.dataset.label || shown(OPS[el.dataset.op]) || el.dataset.op); }
  // the steps above `index` whose result fits what the parameter takes
  function candidates(list, index, param) {
    return list.slice(0, index).filter(function (el) {
      var op = OPS[el.dataset.op];
      return !op.gate && fits(portOut(op), param.takes);
    });
  }
  // what a parameter reads, as it stands in the chain `list` at `index` below a step that hands on `above`
  function sourceOf(el, list, index, param, above) {
    var mine = sourcesOf(el)[param.name] || {};
    var from = mine.from && candidates(list, index, param).filter(function (s) { return s.dataset.id === mine.from; })[0];
    var prev = index > 0 && fits(above, param.takes);
    var asked = isFirstTaker(OPS[el.dataset.op], param) || !!mine.prev;   // "previous" without a word: the first one only
    return { mine: mine, from: from || null, prev: prev, source: from ? mine.from : (mine.text != null || !prev || !asked) ? 'custom' : 'previous' };
  }
  function readsAbove(el, list, index, above) {
    var op = OPS[el.dataset.op], all = takers(op);
    if (op.gate || !all.length || !op.consumes_optional) return true;
    return all.some(function (param) { return sourceOf(el, list, index, param, above).source === 'previous'; });
  }
  /* The ports say it. A step with a named source shows the drawn fan-in port with the list
     of its sources; the step that is read shows the fan-out port with the list of its
     readers - the same list, seen from the other end.

     A list holds one mini step per step at the other end, in the order of the chain; each
     shows the state of the step it stands for (busy, done, failed), so a run can be read
     at either end. A click on a mini step scrolls the chain to that step: from the reader
     up to its source, from the source back down to its reader. At most FAN_MAX are shown -
     the ones nearest to the port - and a mini step "+n" on the far side stands for the n
     others. The step below such a port stands lower by the height of the lists that hang
     into the joint (--lab-fan: its own sources above it, the readers of the step above),
     so they have room and keep clear of each other and of the ports. */
  // how long the step a jump lands on stays lit after the scroll: the drawn motion.vocab.target
  function flashMs() {
    var v = getComputedStyle(lab).getPropertyValue('--motion-vocab-target').trim(), n = parseFloat(v);
    return isNaN(n) ? 0 : /ms$/.test(v) ? n : n * 1000;
  }
  var FAN_MAX = 3, FAN_GAP = 4;   // FAN_GAP: between two lists in one joint, the drawn gap between two mini steps
  function isFanOut(el) { return !!q(':scope > .static-port-out--fan-out', el); }
  function swapPort(el, side, sample, on) {
    var now = q(':scope > .static-port-' + side, el), op = OPS[el.dataset.op];
    if (!now || now.classList.contains('static-port-' + side + '--fan-' + side) === on) return;
    var next = (on ? sample : q(':scope > .static-port-' + side, tpl(op).medium)).cloneNode(true);
    if (on) q('.fan-' + side + 's', next).textContent = '';
    el.replaceChild(next, now);
    if (!on) setPort(el, side, side === 'in' ? portIn(op) : portOut(op));
  }
  function setFanIn(el, on) { swapPort(el, 'in', TPL.fanIn, on); }
  function setFanOut(el, on) { swapPort(el, 'out', TPL.fanOut, on); }
  // fills the list of a fan port and says how high it stands (0: no such port)
  function fillFan(el, side, others, list) {
    var box = q(':scope > .static-port-' + side + '--fan-' + side + ' > .fan-' + side + 's', el);
    if (!box) return 0;
    var mini = function (text, other) {
      var m = TPL.mini.cloneNode(true), state = other ? other.dataset.state || 'idle' : 'idle';
      q('.label', m).textContent = text;
      if (other) m.dataset.jump = idOf(other);   // a step gets its id here at the latest: a reader need not be read itself
      if (state === 'busy') m.classList.add('is-busy');
      if (state === 'done') m.classList.add('is-done');
      if (state === 'failed') m.classList.add('tone-red', 'is-done');
      return m;
    };
    // nearest to the port: the last sources above a reader, the first readers below a source
    var shown = side === 'in' ? others.slice(-FAN_MAX) : others.slice(0, FAN_MAX), more = others.length - shown.length;
    box.textContent = '';
    if (more && side === 'in') box.appendChild(mini('+' + more));
    shown.forEach(function (other) { box.appendChild(mini(nameAt(other, list.indexOf(other)), other)); });
    if (more && side === 'out') box.appendChild(mini('+' + more));
    return Math.round(box.lastElementChild.getBoundingClientRect().bottom - box.firstElementChild.getBoundingClientRect().top);
  }
  // a mini step is a way to the step it stands for
  document.addEventListener('click', function (e) {
    var m = e.target.closest && e.target.closest('.lab-chain .fan-ins > .vocab, .lab-chain .fan-outs > .vocab');
    if (!m || !m.dataset.jump) return;
    var to = steps().filter(function (s) { return s.dataset.id === m.dataset.jump; })[0];
    if (!to) return;
    to.scrollIntoView({ block: 'center', behavior: 'smooth' });
    // the step that is meant shows its drawn state `target` for a moment, so the eye finds it
    // (lit while the chain scrolls, and motion.vocab.target longer once it has arrived)
    var box = q('.lab-canvas'), off = function () { to.classList.remove('is-target'); };
    var arrived = function () {
      box.removeEventListener('scrollend', arrived); box.removeEventListener('scroll', moving);
      clearTimeout(to.labFlash); to.labFlash = setTimeout(off, flashMs());
    };
    // the chain moves: wait for the end of the scroll (or 1.5 s, where no scrollend comes)
    var moving = function () {
      box.removeEventListener('scroll', moving);
      clearTimeout(to.labFlash); to.labFlash = setTimeout(arrived, 1500);
    };
    clearTimeout(to.labFlash);
    to.classList.add('is-target');
    box.addEventListener('scrollend', arrived);
    box.addEventListener('scroll', moving);
    to.labFlash = setTimeout(arrived, 100);   // no scroll began: the step is where it was, count from here
  });
  // every source field of the step, each with the parameter its row stands for
  function showSource(el, list, index) {
    var op = OPS[el.dataset.op], all = takers(op), roots = qa('.input-source', el), seen = {};
    roots.forEach(function (root, n) {
      var part = root.closest('[data-param]'), named = part && el.contains(part) ? all.filter(function (p) { return p.name === part.dataset.param; })[0] : null;
      var param = named || (!n && !q('[data-param] .input-source', el) ? all[0] : null);
      if (!param || seen[param.name]) return;   // a row for no parameter of the op, or a second one for the same: left as drawn
      seen[param.name] = true;
      showOneSource(el, list, index, root, param);
    });
  }
  function showOneSource(el, list, index, root, param) {
    var is = sourceOf(el, list, index, param, index ? outAt(list[index - 1]) : null), mine = is.mine, menu = q(':scope > .menu', root);
    var entry = function (source, label) {
      var b = TPL.chip.cloneNode(true);
      b.dataset.source = source; b.textContent = label; b.setAttribute('aria-pressed', 'false'); b.classList.remove('is-hover');
      return b;
    };
    root.dataset.param = param.name;
    if (!root.classList.contains('is-open')) {
      menu.textContent = '';
      if (is.prev) menu.appendChild(entry('previous', 'previous'));
      menu.appendChild(entry('custom', 'custom'));
      candidates(list, index, param).forEach(function (src) { menu.appendChild(entry(idOf(src), nameAt(src, list.indexOf(src)))); });
    }
    var from = is.from, source = is.source;
    var label = from ? nameAt(from, list.indexOf(from)) : source, chip = q(':scope > .body > .select-chip-step', root);
    var field = q('.input-source-field', root), writable = lab.dataset.run !== 'on';
    // only what differs is set: a field that is written in keeps its cursor
    if (root.dataset.source !== source || chip.textContent !== label || (source === 'custom' && field.textContent !== (mine.text || ''))) {
      window.inputSourceSet(root, source, label, mine.text || '');
    }
    root._typed = mine.text || '';
    if (!writable) field.setAttribute('contenteditable', 'false');
    else if (source !== mine.from) field.setAttribute('contenteditable', 'plaintext-only');
  }
  function syncSources() {
    var list = steps(), readers = list.map(function () { return []; }), sources = [];
    list.forEach(function (el, index) {
      var op = OPS[el.dataset.op], map = sourcesOf(el), named = [], changed = false;
      takers(op).forEach(function (param) {
        var mine = map[param.name];
        if (!mine || !mine.from) return;
        var src = candidates(list, index, param).filter(function (s) { return s.dataset.id === mine.from; })[0];
        if (!src) { delete mine.from; changed = true; }
        else if (named.indexOf(src) < 0) named.push(src);
      });
      if (changed) setSources(el, map);
      named.sort(function (a, b) { return list.indexOf(a) - list.indexOf(b); });
      sources.push(named);
      named.forEach(function (src) { readers[list.indexOf(src)].push(el); });
      if (isLarge(el)) showSource(el, list, index);
    });
    // the ports and their lists, then the room they need in the joint
    var hangs = list.map(function (el, index) {
      if (OPS[el.dataset.op].gate) return [0, 0];
      setFanIn(el, !!sources[index].length);
      setFanOut(el, !!readers[index].length);
      return [fillFan(el, 'in', sources[index], list), fillFan(el, 'out', readers[index], list)];
    });
    list.forEach(function (el, index) {
      var up = hangs[index][0], down = index ? hangs[index - 1][1] : 0, room = up + down + (up && down ? FAN_GAP : 0);
      el.classList.toggle('lab-fan', !!room);
      if (room) el.style.setProperty('--lab-fan', room + 'px'); else el.style.removeProperty('--lab-fan');
    });
  }
  // the chip chose: remember it on the step, then the port and the joints follow
  document.addEventListener('source-change', function (e) {
    var root = e.target, el = root.closest && root.closest(STEP);
    if (!el || !root.dataset.param) return;
    var map = sourcesOf(el), mine = map[root.dataset.param] || {}, source = e.detail.source;
    if (source === 'previous') delete mine.text;      // chosen, or the field was emptied (base.js): nothing typed is left
    if (source === 'custom') mine.text = q('.input-source-field', root).textContent;   // the event comes before the lab hears the typing
    if (source === 'previous' || source === 'custom') delete mine.from; else mine.from = source;
    // "previous" has to be said for a parameter that is not the op's first taker (sourceOf)
    var param = paramOf(el, root.dataset.param);
    if (source === 'previous' && param && !isFirstTaker(OPS[el.dataset.op], param)) mine.prev = true; else delete mine.prev;
    map[root.dataset.param] = mine;
    setSources(el, map);
    settle();
  });
  // what is typed is the parameter's own value
  document.addEventListener('input', function (e) {
    var field = e.target, root = field.closest && field.closest('.lab-chain .input-source');
    if (!root || !field.classList.contains('input-source-field') || !root.dataset.param) return;
    if (root.dataset.source !== 'custom') return;   // emptied and back on "previous" (base.js): already heard as source-change
    var el = root.closest(STEP), map = sourcesOf(el), mine = map[root.dataset.param] || {};
    if (field.textContent) mine.text = field.textContent; else delete mine.text;
    delete mine.from;
    map[root.dataset.param] = mine;
    setSources(el, map);
  });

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
    drag.landed = true;   // in the chain again, or gone: what read it is told now (settle)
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
  function toneOf(op, el) { return op.gate ? 'blue' : (el ? runsOn(el, op) : op.runs_on) === 'cloud' ? 'pink' : 'green'; }
  function setLook(el, state) {
    var op = OPS[el.dataset.op], dot = q('.static-dot', el), rest = dot ? dot.dataset.rest || (dot.dataset.rest = dot.className) : '';
    el.classList.remove('is-busy', 'is-done', 'tone-green', 'tone-pink', 'tone-red');
    el.dataset.state = state;
    if (state === 'idle') delete el.dataset.stamp;
    if (state === 'busy') el.classList.add('is-busy');
    if (state === 'done') el.classList.add('is-done');
    if (state === 'done' && !op.gate) el.classList.add('tone-' + toneOf(op, el));
    if (state === 'failed') el.classList.add('is-done', 'tone-red');
    if (dot) {
      dot.className = state === 'busy' ? 'static-dot static-dot--' + toneOf(op, el) + ' is-pulse'
        : state === 'done' ? 'static-dot static-dot--' + toneOf(op, el) + ' is-active'
        : state === 'failed' ? 'static-dot static-dot--red is-active' : rest;
    }
    return el;
  }
  function setState(el, state, why) {
    if ((el.dataset.state || 'idle') === state) return el;
    // why it failed ({param, text}) is the step's own while it is failed
    if (state === 'failed' && why) el.dataset.error = JSON.stringify(why); else delete el.dataset.error;
    if (!isLarge(el)) { setLook(el, state); syncSources(); return el; }   // its readers show the new state in their lists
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
      // a step that reads the step above and gets a type it does not take: the engine refuses that wire
      var above = i ? outAt(steps()[i - 1]) : null;
      if (i && relation(above, portIn(OPS[el.dataset.op])) === 'miss' && readsAbove(el, steps(), i, above)) {
        var taker = takers(OPS[el.dataset.op])[0];
        setState(el, 'failed', { param: taker && taker.name, text: 'Takes ' + portIn(OPS[el.dataset.op]) + ', the step above gives ' + above + '.' });
        return;
      }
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
        if (i + 1 === failAt) { setState(steps()[i], 'failed', { text: 'The step failed (set to fail in the lab).' }); return; }
        setState(steps()[i], 'done');
        next(i + 1);
      }, STEP_MS);
    })(0);
  }
  function setMode(mode) {
    lab.dataset.run = mode === 'runner' ? 'on' : 'off';
    qa(LARGE).forEach(function (el) { titleField(el).readOnly = mode === 'runner'; fillGate(el); });
    syncSources();   // the fields of the open steps: written in the Builder, read in the Runner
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
    if (e.target.closest('.fan-ins > .vocab, .fan-outs > .vocab')) return;   // a mini step is clicked, not carried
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
    else if (drag.fromChain && opens(OPS[drag.src.dataset.op])) swapFace(drag.src, true);   // a press that went nowhere is a click: open the step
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

  /* What the chain holds, for a test or the console: [{id, op, label (its own name or null), in, out, open, matching, shyIn, shyOut, state, sources, fanIn}, …] (shy: that port has
     drawn back; state: idle, busy, done or failed; sources: per parameter {from: <id of a step above>} and/or {text: what was typed},
     as the engine reads {"from": "<id>"} - a parameter that is not named reads the step above where that fits, else it is typed; fanIn: the step shows the fan-in port; fans: the mini steps in its list, top to bottom, "<name>" or "<name> <state>";
     fanOut and readers: the same at the output port, for the steps that read this one;
     reads: the step reads the step above it). A gate also says gate (its instruction, the
     engine's {"gate": "…"}) and stamp (when it was decided, or null); waiting it is busy, declined failed. */
  window.vocabLab = {
    chain: function () {
      var minis = function (el, side) {
        return qa(':scope > .static-port-' + side + '--fan-' + side + ' > .fan-' + side + 's > .vocab', el).map(function (m) {
          return q('.label', m).textContent + (m.classList.contains('is-busy') ? ' busy' : m.classList.contains('tone-red') ? ' failed' : m.classList.contains('is-done') ? ' done' : ''); });
      };
      return steps().map(function (el) {
        var op = OPS[el.dataset.op];
        var shy = function (side) { var p = port(el, side); return !!p && p.classList.contains('lab-shy'); };
        var all = steps(), at = all.indexOf(el);
        var item = { id: idOf(el), sources: sourcesOf(el), fanIn: isFanIn(el),
          fans: minis(el, 'in'), readers: minis(el, 'out'), fanOut: isFanOut(el), reads: at > 0 && readsAbove(el, all, at, outAt(all[at - 1])), op: op.name, label: el.dataset.label || null, in: portIn(op), out: op.gate ? outAt(el) : portOut(op), open: isLarge(el),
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
    fillSidebar(res[1].ops, res[1].live, res[1].groups);
    measureMin();
    wireResize();
    lab.dataset.ready = 'true';
  }).catch(function (err) {
    sidebarBox.textContent = 'The lab could not start: ' + err.message;
  });
})();
