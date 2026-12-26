/* The form of a vocabulary: what it shows and what a click in it sets.
 *
 * A form is drawn in Penpot (`vocab.default.large (<vocabulary>)`, a command's faces) and
 * compiled into the gallery; what stands in it - labels' tooltips, choices, starts, ranges,
 * which rows count - is the vocabulary's (GET /sr/pipeline/ops). This file puts the two
 * together, for every page that shows a form: the lab (vocab-lab.js) and the chat
 * (screen-chat.js). It was part of vocab-lab.js until 2026-12-16.
 *
 * The page says where its forms are and which vocabulary one stands for:
 *
 *   var form = window.vocabForm.setup({
 *     step:   '<selector of a form\'s root, for closest()>',
 *     opOf:   function (el) { return the vocabulary (an op of /sr/pipeline/ops) or undefined },
 *     isForm: function (el) { return whether el is a drawn form (not a plain face) },
 *     forms:  function () { return the forms on the page now (asked again when choices arrive) },
 *     idOf:   function (el) { return a name for el that is its own (radio groups) },
 *     onFill: function (el) {},           // optional: the page's own rows
 *     owns:   function (el, part) {},     // optional: true = this part's field is the page's own (a list
 *                                         //   of the run's files); the form shows the row and leaves the rest
 *     afterFill: function (el) {},        // optional: after the fields are filled, before the rows are tidied
 *     onSet:  function (el, param) {}     // optional: after a value was set
 *     families: function () {},           // optional: the vocabulary's families ({key: {label, ops}})
 *     opNamed: function (name) {},        // with families: the op of this name
 *     onMode: function (el, next, was) {} // with families: the mode chose op `next` - the page makes el that op
 *   });
 *   form.fill(el)   form.setValue(target, value)   form.valuesOf(el) ...
 *
 * What is set is the form's own (data-values, {parameter: value}). One page, one setup.
 */
(function () {
  'use strict';
  var q = function (s, el) { return (el || document).querySelector(s); };
  var qa = function (s, el) { return Array.prototype.slice.call((el || document).querySelectorAll(s)); };
  var ids = 0;
  // until a page has said where its forms are, nothing on it is one
  var cfg = { step: '.vocab-form-of-no-page', opOf: function () { return undefined; }, isForm: function () { return false; },
              forms: function () { return []; }, idOf: function (el) { return el.dataset.formId || (el.dataset.formId = 'f' + (++ids)); } };
  function opOf(el) { return withMode(cfg.opOf(el)); }

  /* A family (vocabulary: families, Op.family): several ops that do one job - the ways to
     edit a picture. Its form is drawn once for all of them, and its first row, Mode, says
     which op the step or command is. The mode is a parameter of no op: the form shows it
     as one (the drawn row `(mode)`), its choices are the family's ops by their labels, its
     start the op it is. Choosing another is the page's business (onMode: the lab builds the
     step anew, the chat changes the run's op); the values the new op has no field for are
     parked on the form (data-parked) and come back where they fit, never sent. In the form
     the rows of the family's other ops are not there. */
  var MODE = 'mode', MODED = {};
  function familyOf(op) {
    var all = cfg.families ? cfg.families() || {} : {}, f = op && op.family && all[op.family];
    return f && f.ops && f.ops.length ? f : null;
  }
  function labelOf(name) { var op = cfg.opNamed && cfg.opNamed(name); return (op && op.label) || name; }
  function withMode(op) {
    var fam = familyOf(op);
    if (!fam) return op;
    var key = op.name + '|' + fam.ops.join(',');
    if (MODED[key]) return MODED[key];
    var mode = { name: MODE, type: 'enum', kind: 'few', label: 'Mode', required: false, advanced: false,
                 choices: fam.ops.map(labelOf), default: labelOf(op.name),
                 desc: 'what is done: each mode is a vocabulary of its own (' + fam.ops.join(', ') + ')' };
    var moded = Object.create(op);
    moded.params = [mode].concat(op.params || []);
    return (MODED[key] = moded);
  }
  function familyRows(el) {
    var op = cfg.opOf(el), fam = familyOf(op);
    if (!fam) return;
    var mine = {}, theirs = {};
    (op.params || []).forEach(function (p) { mine[p.name] = true; });
    fam.ops.forEach(function (n) { ((cfg.opNamed && cfg.opNamed(n) || {}).params || []).forEach(function (p) { theirs[p.name] = true; }); });
    qa('[data-param]', el).forEach(function (part) {
      var name = part.dataset.param;
      if (theirs[name] && !mine[name]) reach(part, false);   // another mode's row: not there
    });
  }
  function parkedOf(el) { try { return JSON.parse(el.dataset.parked || '{}'); } catch (e) { return {}; } }
  function switchMode(el, chosen) {
    var op = cfg.opOf(el), fam = familyOf(op);
    var next = fam.ops.filter(function (n) { return labelOf(n) === chosen; })[0];
    if (!next || next === op.name || !cfg.onMode) return;
    var has = {}; ((cfg.opNamed(next) || {}).params || []).forEach(function (p) { has[p.name] = true; });
    var parked = parkedOf(el), pv = parked.values || {}, values = valuesOf(el), now = {}, left = {};
    Object.keys(values).forEach(function (k) { pv[k] = values[k]; });
    Object.keys(pv).forEach(function (k) { (has[k] ? now : left)[k] = pv[k]; });
    if (Object.keys(now).length) el.dataset.values = JSON.stringify(now); else delete el.dataset.values;
    parked.values = left;
    el.dataset.parked = JSON.stringify(parked);
    cfg.onMode(el, next, op.name);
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
  function paramOf(el, name) { return ((opOf(el) || {}).params || []).filter(function (p) { return p.name === name; })[0]; }
  /* Where a parameter stands while nobody set it: the vocabulary's default, else what the
     backend starts on (vocabulary: shown - rows of [when, value], the first whose `when`
     holds; a video flow is built with 101 frames, the start+end one with 81). A shown
     start is in the field and not in data-values: the step sends nothing and runs on it. */
  function startOf(el, param, values) {
    if (!param) return undefined;
    if (param.default != null) return param.default;
    var rows = param.shown || [];
    values = values || valuesOf(el);
    for (var i = 0; i < rows.length; i++) {
      var when = rows[i][0] || {};
      var holds = Object.keys(when).every(function (name) { return name !== param.name && when[name].indexOf(String(held(el, name, values))) >= 0; });
      if (holds) return rows[i][1];
    }
    return undefined;
  }
  // what a parameter holds now: what is set, else where it starts
  function held(el, name, values) {
    values = values || valuesOf(el);
    return values[name] != null ? values[name] : startOf(el, paramOf(el, name), values);
  }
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
    if (dep) { arg = held(el, dep); if (arg == null) arg = ''; }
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
        .then(function () { cfg.forms().forEach(function (step) { if (opOf(step) === opOf(el)) fillForm(step); }); });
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
      var now = held(el, param.follows[i], values);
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
      return when[name].indexOf(String(held(el, name, values))) >= 0;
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
      // the line a column starts with parts it from the column before: it stays while that one shows
      if (i === 0) for (var c = col.previousElementSibling; c; c = c.previousElementSibling) above = above || (c.classList.contains('col') && !c.classList.contains('is-hidden'));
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
      var only = when[name][String(held(el, name, values))] || [];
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
    var op = opOf(el), values = valuesOf(el), ratio = '';
    // exact pixels win over a named ratio, as in the handler: the parameter without
    // names (a size, WxH) is asked first, whatever the order of declaration
    var deciding = ((op && op.params) || []).filter(function (p) { return p.shapes; });
    deciding.sort(function (a, b) { return Object.keys(a.shapes).length - Object.keys(b.shapes).length; });
    deciding.forEach(function (param) {
      if (!param.shapes || ratio) return;
      var now = held(el, param.name, values), size;
      if (now == null) return;
      now = String(now).trim().toLowerCase();
      if (param.shapes[now]) ratio = param.shapes[now];
      else if ((size = /^(\d+)\s*[x×*]\s*(\d+)$/.exec(now)) && +size[1] && +size[2]) ratio = size[1] + ' / ' + size[2];
    });
    if (ratio) el.style.setProperty('--media-ratio', ratio); else el.style.removeProperty('--media-ratio');
    return el;
  }
  function fillForm(el) {
    shapeForm(el);
    if (cfg.onFill) cfg.onFill(el);   // the page's own rows (the lab: why a step failed)
    // a slider that comes into the page after it was loaded has not been put yet (base.js sweeps once)
    qa('[role="slider"]', el).forEach(function (r) { if (q(':scope > .track', r)) window.inputSliderSet(r); });
    if (!cfg.isForm(el)) return el;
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
      if (cfg.owns && cfg.owns(el, part)) return;   // what stands in it is the page's
      var now = held(el, param.name, values);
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
        var last = sample, group = 'param-' + cfg.idOf(el) + '-' + param.name, boxes = [];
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
    if (cfg.afterFill) cfg.afterFill(el);
    familyRows(el);
    oneSetter(el);
    tidy(el);
    return el;
  }
  /* A parameter may be named by more than one part: a form drawn for several vocabularies
     (a family) holds seed and steps in a row of two AND in a row of three with cfg
     (user 2026-12-22). One part sets it: the one whose row is whole - every field of it
     counts - and, of those, the row with the most fields; where no row is whole, the
     one with the most fields that count. The other parts go, and with them a row that
     has nothing left. */
  function rowOf(part) { return isCell(part) ? part.parentNode : part; }
  function oneSetter(el) {
    var by = {};
    qa('[data-param]', el).forEach(function (part) {
      var name = part.dataset.param;
      if (part.parentNode.closest('[data-param="' + name + '"]')) return;   // the field inside its own row (input-source): one setter, not two
      (by[name] = by[name] || []).push(part);
    });
    Object.keys(by).forEach(function (name) {
      var parts = by[name];
      if (parts.length < 2 || !paramOf(el, name)) return;
      var score = function (part) {
        var row = rowOf(part), fields = row === part ? [part] : qa(':scope > [data-param]', row);
        var on = fields.filter(function (f) { return paramOf(el, f.dataset.param) && !out(f); }).length;
        return (on === fields.length ? 1000 : 0) + on;
      };
      var best = parts.reduce(function (a, b) { return score(b) > score(a) ? b : a; });
      parts.forEach(function (part) { if (part !== best) reach(part, false); });
    });
  }
  // what is set in a form is the step's own (data-values); an emptied text falls back to the vocabulary's default
  function setValue(target, value) {
    var part = target.closest ? target.closest('[data-param]') : null, el = part && part.closest(cfg.step);
    var param = el && paramOf(el, part.dataset.param);
    if (!param || (cfg.owns && cfg.owns(el, part))) return;
    if (param.name === MODE && familyOf(cfg.opOf(el))) { switchMode(el, value); return; }   // another op, not a value
    var values = valuesOf(el);
    if (value === '' && (!(param.choices || []).length || param.kind === 'multi')) delete values[param.name]; else values[param.name] = value;
    // parameters that hang together (vocabulary: sets, follows): a size preset turns the
    // ratio to the form it is named for, and a value typed into a field made from this
    // parameter gives way - the last click decides
    var all = opOf(el).params || [], linked = false;
    Object.keys(param.sets || {}).forEach(function (name) { if (paramOf(el, name)) { values[name] = param.sets[name]; linked = true; } });
    var moved = [param.name].concat(Object.keys(param.sets || {}));
    all.forEach(function (p) {
      if (p !== param && (p.follows || []).some(function (name) { return moved.indexOf(name) >= 0; })) { delete values[p.name]; linked = true; }
    });
    // a row that counts only for some values of this parameter (only_when) is looked at again
    if (all.some(function (p) { return p.only_when && p.only_when[param.name]; })) linked = true;
    // a start that hangs on this parameter (shown) is looked at again: another mode, another length
    if (all.some(function (p) { return (p.shown || []).some(function (row) { return row[0] && row[0][param.name]; }); })) linked = true;
    // a choice that this parameter narrows (choices_when): a value it no longer offers is no value
    all.forEach(function (p) {
      if (!p.choices_when || !p.choices_when[param.name]) return;
      linked = true;
      if (values[p.name] != null && offered(el, p, p.choices || [], values).indexOf(String(values[p.name])) < 0) delete values[p.name];
    });
    if (Object.keys(values).length) el.dataset.values = JSON.stringify(values); else delete el.dataset.values;
    shapeForm(el);
    if (cfg.onSet) cfg.onSet(el, param);   // what the page shows beside the form (the lab: where the step runs)
    if (linked) fillForm(el);
    // a choice that hangs on this parameter (the fields of the chosen table) is asked for again
    var hangs = (opOf(el).params || []).filter(function (p) { return p.choices_from && p.choices_from.split(':')[1] === param.name; });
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
    var el = part.closest(cfg.step), param = el && paramOf(el, part.dataset.param);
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
    var el = part.closest(cfg.step), param = el && paramOf(el, part.dataset.param), pair = pairOf(part, param);
    if (pair && pair.indexOf(e.target) >= 0) {
      // digits only, and a value only when both halves are there: "1024x" is no size
      e.target.value = e.target.value.replace(/\D/g, '');
      setValue(e.target, pair[0].value && pair[1].value ? pair[0].value + param.pair + pair[1].value : '');
    }
  });
  document.addEventListener('click', function (e) {
    var chip = e.target.closest ? e.target.closest('[data-param] .select-chip') : null;
    if (!chip || chip.disabled) return;
    var part = chip.closest('[data-param]'), el = part.closest(cfg.step), param = el && paramOf(el, part.dataset.param);
    if (!chipsOf(part, param)) return;
    // after base.js has flipped the chip, whichever of the two listeners ran first
    setTimeout(function () {
      var said = chipsOf(part, param).filter(function (c) { return c.getAttribute('aria-pressed') === 'true'; }).map(function (c) { return c.dataset.value; });
      setValue(chip, said.join(','));
      if (!said.length) fillForm(el);   // nothing pressed is no value: the default shows again
    }, 0);
  });

  window.vocabForm = {
    setup: function (page) {
      Object.keys(page).forEach(function (k) { cfg[k] = page[k]; });
      return window.vocabForm;
    },
    fill: fillForm, setValue: setValue, valuesOf: valuesOf, paramOf: paramOf, counts: counts, offered: offered,
    familyOf: familyOf, parkedOf: parkedOf, MODE: MODE,
    word: word, tidy: tidy, lines: lines, out: out, gone: gone, shape: shapeForm, madeFrom: madeFrom, startOf: startOf, held: held
  };
})();
