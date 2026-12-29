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
  /* On a screen (the builder view of flows, js/screen-flows.js) the lab is a guest: the
     screen's body is the lab, its scrolling content the canvas. There the chain holds a
     real flow and shows real runs (HOST: what the screen does when a mode is chosen or a
     gate is decided); nothing is played, and the lab page's own switches are not there. */
  var hosted = lab.classList.contains('lab--hosted'), HOST = {};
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
      // the dots drawn for a step that runs (busy) and for a gate that asks (waiting), as 'green is-busy'; the others pulse
      TPL.dots = qa('.static-dot.is-busy, .static-dot.is-waiting', doc).map(function (e) { return (/static-dot--(\w+)/.exec(e.className) || [])[1] + (e.classList.contains('is-busy') ? ' is-busy' : ' is-waiting'); });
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
      // The stage of a step, one drawing per kind of result (stage.default is the picture's,
      // stage.default.video / .audio / .text / .any the others'): what a step made is put
      // on the stage drawn for it. A gallery compiled before the family has none: the stage
      // the step carries is used as it is.
      TPL.stage = {};
      qa('article.stage', doc).forEach(function (st) {
        var kind = (/(?:^|\s)stage--([a-z]+)/.exec(st.className) || [])[1] || 'image';
        TPL.stage[kind] = st;
      });
      // the open step is as wide as it is drawn: a fix root takes its width from its
      // container, so the gallery's card track is where the drawn width stands
      var drawn = function (t) { var g = t && t.closest('.comp-grid'); return (/grid-template-columns:[^;]*?(\d+)px/.exec((g && g.getAttribute('style')) || '') || [])[1]; };
      var wide = { vocab: drawn(TPL.large), gate: drawn(q('.gate.gate--large', doc)) };
      Object.keys(wide).forEach(function (k) { if (wide[k]) document.documentElement.style.setProperty('--lab-' + k + '-w', wide[k] + 'px'); });
      TPL.switch = q('.select-switch', doc);   // the Builder / Runner switch of a screen's header (hosted)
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
    }).then(function (d) { FAMILIES = d.families || {}; return { ops: d.ops || [], groups: d.groups || [], live: true }; })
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
  var ASKS = 'Please check this result.';   // what a gate without an instruction asks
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

  /* A family (vocabulary: families, Op.family): several ops that do one job - the ways
     to edit a picture. The sidebar holds ONE pill for it, which puts in the family's
     first op; the open step's form is the family's (drawn once, named after the family)
     and its first row, Mode, chooses the op. The flow names the op as always. */
  var FAMILIES = {};
  function familyOf(op) { var f = op && op.family && FAMILIES[op.family]; return f && f.ops && f.ops.length ? f : null; }
  function leads(op) { var f = familyOf(op); return !f || f.ops[0] === op.name; }
  function makePill(op) {
    var el = tpl(op).small.cloneNode(true), fam = familyOf(op);
    q('.name', el).textContent = fam ? fam.label : shown(op);
    el.dataset.op = op.name;
    // the op's name and what it does, in plain words: the page's tooltip (base.js) shows it
    var tip = fam ? fam.label + ': ' + fam.ops.map(function (n) { return shown(OPS[n]) || n; }).join(', ')
                  : (op.label ? [op.name] : []).concat(op.plain ? [op.plain] : []).join(': ');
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
     of the vocabulary's label. No tooltip in the canvas: it said the name once more and
     stood over the ports while a step was carried (user 2026-12-27). The open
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
    q('.name', step).textContent = label || word;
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
    var op = OPS[source.dataset.op], values = {}, sources = sourcesOf(source);
    try { values = JSON.parse(source.dataset.values || '{}'); } catch (e) { values = {}; }
    add(null, source.dataset.label || shown(op));
    // what the step holds: a value that was set, a text that was typed, the step a field reads, else the default
    (op.params || []).forEach(function (p) {
      var mine = sources[p.name] || {}, now = values[p.name] != null ? values[p.name] : mine.from ? '\u2190 ' + mine.from : mine.start && ASKED[mine.start] != null ? ASKED[mine.start] : mine.text != null ? mine.text : p.default;
      add(p.label || p.name, now == null || now === '' ? '\u2013' : String(now));
    });
    list.appendChild(table);
  }
  /* What a step made in a real run (data-made: {url, type} or {text}) stands on the stage of
     its large face, in the place of the drawn sample; the settings beside it are its own. */
  /* What a step made stands on the stage drawn for that kind of result. The kinds are the
     ports' (image, video, audio, text) and `any` for what is none of them: a file to open.
     The step's face carries the picture's stage; another kind swaps it for its own drawing
     (TPL.stage). Not drawn, so the browser's: the controls of a sound and a film. */
  var PICTURE = /\.(png|jpe?g|gif|webp|avif|svg|bmp)(\?|#|$)/i;
  function kindOf(made) {
    if (!made) return '';
    if (!made.url) return made.text != null ? 'text' : '';
    if (made.type === 'audio') return 'audio';
    if (made.type === 'video') return /\.gif(\?|$)/i.test(made.url) ? 'image' : 'video';
    if (made.type === 'image' || PICTURE.test(made.url)) return 'image';
    return 'any';
  }
  // the step's stage as the one drawn for this kind; returns its media
  function stageOf(el, kind) {
    var stage = q('.stage', el);
    if (!stage) return null;
    var has = stage.dataset.kind || 'image', tpl = TPL.stage && TPL.stage[kind];
    if (kind && kind !== has && tpl) {
      var next = document.createElement('div');
      next.className = tpl.className;
      next.innerHTML = tpl.innerHTML;
      next.dataset.kind = kind;
      next.labWas = stage.labWas || stage;   // the stage the face was drawn with, for the way back
      stage.parentNode.replaceChild(next, stage);
      stage = next;
    }
    return q(':scope > .media, :scope > .body > .media', stage);
  }
  function fillMade(el) {
    if (!hosted) return el;
    var gate = el.classList.contains('gate');
    if (!gate && q('.setting-expander .setting-values', el)) fillSettings(el, el);
    var made = null, said = null;
    try { made = JSON.parse(el.dataset.made || 'null'); } catch (e) { made = null; }
    var kind = kindOf(made), media = null;
    if (made) media = stageOf(el, kind);
    else {
      // nothing made (any more): the stage is the one the face was drawn with again
      var now = q('.stage', el);
      if (now && now.labWas) { now.parentNode.replaceChild(now.labWas, now); now = now.labWas; }
      else if (now && now.dataset.kind) qa('.text, .link', now).forEach(function (n) { n.textContent = ''; });   // a copy of a swapped stage: its words at least go
      media = now && q(':scope > .media, :scope > .body > .media', now);
    }
    if (!media) return el;
    if (el.dataset.state !== 'busy') delete el.dataset.fix;   // decided: the run says what it went on with
    if (gate && el.dataset.fix != null && document.activeElement && media.contains(document.activeElement)) return el;   // a person is writing in it
    // a step that failed says why on the stage drawn for that
    var why = q('.stage .errormessage', el);
    if (why) {
      try { said = JSON.parse(el.dataset.error || 'null'); } catch (e) { said = null; }
      why.textContent = (said && said.text) || '';
    }
    if (!made) {
      // Back in the Builder a step is at rest: what the last run made, or asked a person to
      // approve, is that run's (user 2026-12-21: the old text stood in the open gate).
      qa(':scope > .lab-made', media).forEach(function (n) { n.remove(); });
      media.classList.remove('lab-many');
      media.style.removeProperty('--media-ratio');
      var hint = q(':scope > .hint', media);
      if (hint) hint.classList.remove('lab-out');
      if (el.dataset.state === 'done' || gate) media.style.backgroundImage = 'none';   // the drawn sample is nobody's result
      return el;
    }
    // the drawn sample (a picture set on the element itself, a line of text) is nobody's result
    media.style.backgroundImage = 'none';
    qa(':scope > .lab-made', media).forEach(function (n) { n.remove(); });
    media.classList.remove('lab-many');
    var wait = q(':scope > .hint', media);
    if (wait) wait.classList.add('lab-out');   // a stop's "please wait" gives way to what is to be approved
    if (kind === 'text') {
      var text = q(':scope > .text', media);
      if (!text) { text = document.createElement('span'); text.className = 'text typo-body lab-made'; media.appendChild(text); }   // a stage without a place for text (a stop): the text's own
      text.textContent = gate && el.dataset.fix != null ? el.dataset.fix : made.text;
      if (gate && el.dataset.state === 'busy' && made.editable) {   // yes, but like this: the text is corrected where it is approved
        text.setAttribute('contenteditable', 'plaintext-only');
        text.title = 'Click to correct the text. The steps after this one go on with what stands here.';
        text.oninput = function () { el.dataset.fix = text.textContent; };
      }
    } else if (kind === 'audio') {
      var audio = document.createElement('audio');
      audio.src = made.url; audio.controls = true; audio.className = 'lab-made';
      media.appendChild(audio);
    } else if (kind === 'video') {
      var video = document.createElement('video');
      video.src = made.url; video.controls = true; video.loop = true; video.playsInline = true; video.className = 'lab-made';
      video.style.cssText = 'display:block;width:100%;height:100%;object-fit:contain';
      video.addEventListener('loadedmetadata', function () { if (video.videoWidth) media.style.setProperty('--media-ratio', video.videoWidth + ' / ' + video.videoHeight); });
      media.appendChild(video);
    } else if (kind === 'any') {
      var link = q(':scope > .link', media);
      if (link) {
        var a = document.createElement('a');
        a.className = link.className; a.href = made.url; a.target = '_blank'; a.rel = 'noopener';
        a.textContent = decodeURIComponent(made.url.split(/[?#]/)[0].split('/').pop() || made.url);
        link.parentNode.replaceChild(a, link);
      }
    } else if (made.urls) {   // several pictures (a stock search): side by side, each opens large
      media.classList.add('lab-many');
      made.urls.forEach(function (url) {
        var one = document.createElement('div');
        one.className = 'picture lab-made';
        one.style.backgroundImage = 'url("' + url.replace(/"/g, '%22') + '")';
        media.appendChild(one);
      });
    } else {
      media.style.backgroundImage = 'url("' + made.url.replace(/"/g, '%22') + '")';
      var probe = new Image();
      probe.onload = function () { if (probe.naturalWidth) media.style.setProperty('--media-ratio', probe.naturalWidth + ' / ' + probe.naturalHeight); };
      probe.src = made.url;
    }
    return el;
  }
  // what a step carries besides its look: all of it goes along through every change of face
  var CARRIED = ['id', 'sources', 'values', 'instruction', 'kind', 'spec', 'wired', 'modelled', 'made', 'parked', 'asks', 'fix'];
  function keep(from, to) {
    // what the step is and where its fields read from goes along through every change of face
    CARRIED.forEach(function (k) { if (from.dataset[k]) to.dataset[k] = from.dataset[k]; });
    if (from.dataset.error && to.dataset.state === 'failed') to.dataset.error = from.dataset.error;
    if (from.dataset.stamp && to.dataset.state !== 'idle') to.dataset.stamp = from.dataset.stamp;   // a resting gate is undecided
    // the dot of a resting step follows the values it now carries (a paid model: pink)
    if ((!to.dataset.state || to.dataset.state === 'idle') && OPS[to.dataset.op] && !OPS[to.dataset.op].gate) restDot(to, OPS[to.dataset.op]);
    return fillMade(fillGate(fillForm(to)));
  }
  /* What a form shows for a vocabulary and what a click in it sets is vocab-form.js, for
     every page that shows a form; the lab says where its steps are. */
  var FORM = window.vocabForm.setup({
    step: STEP,
    opOf: function (el) { return OPS[el.dataset.op]; },
    families: function () { return FAMILIES; },
    opNamed: function (name) { return OPS[name]; },
    onMode: function (el, next) { switchMode(el, next); },
    isForm: function (el) { return !!el.dataset.form; },
    forms: function () { return qa(LARGE); },
    idOf: function (el) { return idOf(el); },
    onFill: function (el) { errorRow(el); },
    // the list of a collecting step's inputs is the lab's (showInputs): its rows are steps of the chain
    owns: function (el, part) { return collects(OPS[el.dataset.op]) && !!q('.list.list--source', part); },
    onSet: function (el, param) { if (param.runs_on) restDot(el, OPS[el.dataset.op]); }
  });
  /* A family's step: its mode is the form's (vocab-form.js), choosing another op builds
     the step anew for it. What the new op has no field for is parked on the step, the
     values by the form, the sources (a prompt chosen or typed) here; the flow's own
     record of the step (data-spec) keeps only what the new op knows. The family's form
     without a drawn mode row gets the pattern's pulldown row on top (modeRow). */
  var MODE = 'mode', IN = 'in';
  function modeRow(form) {
    if (q('[data-param="' + MODE + '"]', form)) return;
    var sample = TPL.forms.pattern && q('.row-pulldown-half', TPL.forms.pattern), col = q('.cols > .col', form);
    if (!sample || !col) return;
    var row = sample.cloneNode(true);
    row.dataset.param = MODE;
    col.insertBefore(row, col.firstChild);
  }
  function switchMode(el, next) {
    var has = {}; (OPS[next].params || []).forEach(function (p) { has[p.name] = true; });
    var parked = FORM.parkedOf(el), ps = parked.sources || {}, sources = sourcesOf(el), now = {}, left = {};
    Object.keys(sources).forEach(function (k) { ps[k] = sources[k]; });
    Object.keys(ps).forEach(function (k) { (has[k] ? now : left)[k] = ps[k]; });
    setSources(el, now);
    parked.sources = left;
    el.dataset.parked = JSON.stringify(parked);
    var base = null; try { base = JSON.parse(el.dataset.spec || 'null'); } catch (e) { base = null; }
    if (base && typeof base === 'object') {
      var kept = {}; Object.keys(base).forEach(function (k) { if (has[k] || k === 'id' || k === 'in') kept[k] = base[k]; });
      el.dataset.spec = JSON.stringify(kept);
    }
    var modelled = []; try { modelled = JSON.parse(el.dataset.modelled || '[]'); } catch (e) { modelled = []; }
    if (modelled.length) el.dataset.modelled = JSON.stringify(modelled.filter(function (k) { return has[k]; }));
    el.dataset.op = next;
    swapFace(el, true);
  }
  var fillForm = FORM.fill, paramOf = FORM.paramOf, counts = FORM.counts, offered = FORM.offered, word = FORM.word,
      tidy = FORM.tidy, lines = FORM.lines, out = FORM.out, gone = FORM.gone;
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
    // drawn once for the family - as long as it has a row for each of this op's
    // parameters; until it has, the op's own form (with the mode on top) stands in
    var whole = familyOf(op) && TPL.forms[op.family];
    if (whole && (op.params || []).every(function (p) { return p.advanced || q('[data-param="' + p.name + '"]', whole); })) return whole;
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
    if (form) { withForm(el, form); if (familyOf(op)) modeRow(el); }
    dress(el, op, label);
    var n = ++serial;
    qa('input[name]', el).forEach(function (i) { i.name = i.name + '-' + n; });
    qa('[id]', el).forEach(function (i) {
      qa('[for="' + i.id + '"]', el).forEach(function (l) { l.setAttribute('for', i.id + '-' + n); });
      i.id = i.id + '-' + n;
    });
    return el;
  }

  /* Open or close a step in its place. Only the box between the ports grows or shrinks, so the
     ports stay whole at its two edges and the line of the chain never tears (they were cut off
     with the step before, user 2026-12-27). Closing is opening backwards: the open face folds
     to the size of the closed one and gives way to it then. The width takes a moment as well,
     at the narrow end of the way, or the pill would flash up as a wide card. The title stands
     at another place in each face (the open one is a field with room for its caption above):
     it travels between the two, or it would jump at the change of face (user 2026-12-28).
     How the real change should look is not drawn yet. */
  var PACE = { height: 300, width: 140 };   // ms: the height's way (motion.base); the width's share of it
  /* How long and how a step moves: a motion token of the vocabulary where there is one
     (--motion-vocab-open-height, --curve-vocab-open-height; the motion studio sets them on
     its canvas), else the value that stands here. */
  function token(name) { return getComputedStyle(document.documentElement).getPropertyValue('--' + name).trim(); }
  // of: 'gate' has values of its own where they are set, else it moves as a vocab does
  function pace(name, ms, of) { var v = parseFloat((of && token('motion-' + of + '-' + name)) || token('motion-vocab-' + name)); return isNaN(v) ? ms : v; }
  function curve(name, of) { return (of && token('curve-' + of + '-' + name)) || token('curve-vocab-' + name) || 'ease'; }
  function swapFace(step, large) {
    var from = faceOf(boxOf(step)), next = changeFace(step, large), box = boxOf(next);
    resize(box, from, faceOf(box), 'open');
    return next;
  }
  // the size of a face, and where the line of its title stands in it (x: null without a title)
  function faceOf(box) {
    var b = box.getBoundingClientRect(), t = q(':scope > .header .input-title-field, :scope > .header .name, :scope > .name', box);
    if (!t) return { w: b.width, h: b.height, x: null, y: null };
    var r = t.getBoundingClientRect(), c = getComputedStyle(t);
    var top = r.top + parseFloat(c.paddingTop), bottom = r.bottom - parseFloat(c.paddingBottom);
    return { w: b.width, h: b.height, x: r.left + parseFloat(c.paddingLeft) - b.left, y: (top + bottom) / 2 - b.top };
  }
  function boxOf(step) { return q(':scope > .panel, :scope > .body', step); }
  function changeFace(step, large) {
    // the step keeps its state through the change of face, also in the middle of a run
    var op = OPS[step.dataset.op], state = step.dataset.state || 'idle';
    var label = step.dataset.label;       // its own name goes along
    var next = keep(step, setLook(large ? makeLarge(op, state, label) : makeStep(op, label), state));
    next.style.transition = 'none';   // it stands where the old one stood at once, it does not slide to its distance
    chain.replaceChild(next, step);
    evenWidth(next);
    settle();
    void next.offsetHeight;
    next.style.transition = '';
    return next;
  }
  function resize(box, from, to, way, then) {   // way: 'open' or 'close'
    var of = box.closest('.gate') ? 'gate' : '', high = pace(way + '-height', PACE.height, of), wide = pace(way + '-width', PACE.width, of);
    var wait = way === 'close' ? Math.max(0, high - wide) : 0;   // ms before the width moves: closing is opening backwards
    var last = wait + wide > high && Math.abs(to.w - from.w) > 0.5 ? 'width' : 'height';   // what arrives last ends it
    var over = false, timer, inside = Array.prototype.slice.call(box.children);
    var title = from.x == null || to.x == null ? null : q(':scope > .header .input-title, :scope > .header .name, :scope > .name', box), own = title && faceOf(box);
    var at = function (face) { return 'translate(' + (face.x - own.x) + 'px, ' + (face.y - own.y) + 'px)'; };
    var set = function (el, what) { Object.keys(what).forEach(function (k) { el.style[k] = what[k]; }); };
    var done = function (e) {
      if (over || (e && (e.target !== box || e.propertyName !== last))) return;   // something inside the box ended, or only the shorter way
      over = true; clearTimeout(timer); box.removeEventListener('transitionend', done);
      set(box, { width: '', height: '', overflow: '', transition: '', alignSelf: '', flex: '' });
      inside.forEach(function (el) { set(el, { width: '', alignSelf: '', flexShrink: '' }); });
      if (title) set(title, { transform: '', transition: '' });
      if (then) then();
    };
    // a form keeps the width it has when open, the box only uncovers it: no line breaks anew on the way
    if (box.classList.contains('panel')) {
      inside.map(function (el) { return getComputedStyle(el).width; }).forEach(function (w, i) { if (parseFloat(w)) set(inside[i], { width: w, alignSelf: 'flex-start', flexShrink: '0' }); });
    }
    set(box, { width: from.w + 'px', height: from.h + 'px', overflow: 'hidden', alignSelf: 'center', flex: 'none' });
    if (title) set(title, { transition: 'none', transform: at(from) });
    void box.offsetHeight;
    box.style.transition = 'height ' + high + 'ms ' + curve(way + '-height', of) + ', width ' + wide + 'ms ' + curve(way + '-width', of) + ' ' + wait + 'ms';
    set(box, { width: to.w + 'px', height: to.h + 'px' });
    if (title) set(title, { transition: 'transform ' + high + 'ms ' + curve(way + '-height', of), transform: at(to) });
    box.addEventListener('transitionend', done);
    timer = setTimeout(done, high || wide ? Math.max(high, wait + wide) + 300 : 0);   // nothing moves: nothing to wait for
  }
  // the size the step has when it is closed: measured on one that nobody sees
  function closedSize(step) {
    var aside = document.createElement('div'), face = makeStep(OPS[step.dataset.op], step.dataset.label), size;
    aside.className = 'lab-chain'; aside.style.cssText = 'position:absolute;visibility:hidden';
    aside.appendChild(face); chain.parentNode.appendChild(aside);
    size = faceOf(boxOf(evenWidth(face)));
    aside.remove();
    return size;
  }
  function foldUp(step) {
    if (step.dataset.folding) return;
    var box = boxOf(step);
    step.dataset.folding = '1';
    resize(box, faceOf(box), closedSize(step), 'close', function () {
      delete step.dataset.folding;
      if (step.parentNode === chain) changeFace(step, false);   // a run may have put another face in its place meanwhile
    });
  }

  /* ── the sidebar: one section per group, the ops as pills ──────────────── */

  /* The search is a filter: every letter typed leaves the pills whose label or name (or
     whose section's name) contains the text, and the sections that still hold one. */
  function filterPills(text) {
    var term = text.trim().toLowerCase(), any = false;
    qa('.view-expander', sidebar).forEach(function (sec) {
      var group = q('.label', sec).textContent.toLowerCase(), left = 0;
      qa('.content-inner > .vocab', sec).forEach(function (pill) {
        var fam = familyOf(OPS[pill.dataset.op]);
        var words = (fam ? fam.label + ' ' + fam.ops.map(function (n) { return n + ' ' + shown(OPS[n]); }).join(' ') : pill.dataset.op + ' ' + shown(OPS[pill.dataset.op])) + ' ' + group;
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
      // a family stands once, where its first op stands, under its own name
      var pillName = function (op) { var f = familyOf(op); return f ? f.label : shown(op); };
      byGroup[group].filter(leads).sort(function (a, b) { return pillName(a).localeCompare(pillName(b)); })
        .forEach(function (op) { inner.appendChild(makePill(op)); });
      list.appendChild(sec);
    });
    sidebarBox.insertBefore(sidebar, sidebarBox.firstChild);
    // The drawing knows the folded sidebar as a variant; the lab's switch is data-vocabs
    // (buttons, the grip, a test), so the variant follows it from one place.
    var follow = function () {
      var shut = lab.dataset.vocabs === 'closed', head = q(':scope > .header', sidebar);
      sidebar.classList.toggle(SIDEBAR + '--closed', shut);
      if (head) head.setAttribute('aria-expanded', String(!shut));   // open: its pixel icon draws its open picture
    };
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
    // the page's scrollbar is always there (stable gutter); the header, the foot and the
    // sidebar stop left of it, as the float icons of the real screens do
    lab.style.setProperty('--lab-scrollbar-w', (canvas.offsetWidth - canvas.clientWidth) + 'px');
    var slot = q('[data-lab=buttons]');
    if (!slot) return;   // on a screen: no panel of switches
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
    var said = q('[data-lab=min-out]'); if (said) said.textContent = minWidth;
  }
  function setWidth(w) {
    lab.style.setProperty('--lab-vocabs-w', Math.round(w) + 'px');
    var said = q('[data-lab=width-out]'); if (said) said.textContent = Math.round(w);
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
    // on a phone the page is all chain: only the place that says so removes a step (js/phone.js)
    if (touching()) return !window.phone.over(x, y);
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
    setTimeout(function () { s.remove(); }, pace('drop', parseFloat(token('motion-base')) || 300) + 300);   // a transition that never runs must not leave the slot behind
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

  /* Whether a step that cannot do without an input from the chain gets none: neither the step
     above is read as its input nor one it names. A picture's message coming from above is no
     input. A step whose value may be typed as well (consumes_optional) is never meant. */
  function lacksInput(el, row, i, reads) {
    var op = OPS[el.dataset.op], wired = wiredOf(el);
    if (op.gate || op.consumes_optional || !portIn(op)) return false;
    return !reads && !(wired && row.slice(0, i).some(function (s) { return wired.ids.indexOf(s.dataset.id) >= 0; }));
  }

  /* Every joint of the chain, the carried step counted in where its slot is open. */
  function settle() {
    var row = [];
    qa(':scope > *', chain).forEach(function (el) {
      if (drag && drag.slot && el === drag.slot) row.push(drag.el);
      else if (isStep(el)) row.push(el);
    });
    var joints = [], shy = [], outs = [], gets = [], lacks = [], made = [];   // made: the step whose work arrives here (a gate hands it on)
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
      var reads = rel === 'fit' && readsAbove(row[i], row, i, outs[i - 1]);
      // connected through a field: a text for the message of a step that takes a picture
      var field = !!rel && fieldReads(row[i], row, i, outs[i - 1]);
      gets.push(getsOf(row[i], row, reads || field ? outs[i - 1] : null));
      lacks.push(lacksInput(row[i], row, i, reads));
      if (i) joints.push({ up: row[i - 1], down: row[i], rel: rel, reads: reads, field: field });
      if (!rel || reads || field) continue;
      shy.push(isFanOut(row[i - 1]) ? null : port(row[i - 1], 'out'), isFanIn(row[i]) ? null : port(row[i], 'in'));
    }
    qa('.lab-shy').forEach(function (port) { if (shy.indexOf(port) < 0) port.classList.remove('lab-shy'); });
    shy.forEach(function (port) { if (port) port.classList.add('lab-shy'); });
    // while a step is carried it is out of the chain: what reads it keeps its source until it lands
    if (!drag || !drag.started || drag.landed) syncSources();
    // how the ports meet, for whoever draws them (js/pixel-ports.js)
    var carried = drag && drag.started && !drag.landed ? drag.el : null, all = carried && row.indexOf(carried) < 0 ? row.concat(carried) : row;
    document.dispatchEvent(new CustomEvent('lab-settled', { detail: { carried: carried, joints: joints,
      steps: all.map(function (el, k) { var op = OPS[el.dataset.op]; return { el: el, in: portIn(op), gets: gets[k] || [], missing: el !== carried && !!lacks[k], out: k < outs.length ? outs[k] : portOut(op) }; }) } }));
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
  function idOf(el) {
    if (el.dataset.id) return el.dataset.id;
    var op = OPS[el.dataset.op];
    if (!hosted || !op || op.gate) return (el.dataset.id = 's' + (++ids));
    // a flow names a step after its vocabulary (`image.generate` -> image), as the engine
    // does where no id is written; a second one of the kind gets a number
    var stem = op.default_id || op.name.split('.')[0], taken = {}, id = stem, n = 1;
    qa('.lab-chain [data-id], .lab-carried[data-id]').forEach(function (other) { if (other !== el) taken[other.dataset.id] = true; });
    while (taken[id]) id = stem + (++n);
    return (el.dataset.id = id);
  }
  /* A flow may wire a step's input by name (`in`: a step's id, a list of ids for a step
     that collects several, or "none" for a step that takes nothing from above). The lab
     has no field for that; it keeps what the flow says (data-wired), shows the named
     steps at the fan-in port like the sources of a field, and drops a name whose step is
     gone or lies below. */
  function wiredOf(el) {
    var said = null;
    try { said = JSON.parse(el.dataset.wired || 'null'); } catch (e) { said = null; }
    return said == null ? null : { none: said === 'none', ids: said === 'none' ? [] : [].concat(said) };
  }
  function sourcesOf(el) { try { return JSON.parse(el.dataset.sources || '{}'); } catch (e) { return {}; } }
  function setSources(el, map) {
    Object.keys(map).forEach(function (k) { if (!map[k] || (!map[k].from && map[k].text == null && !map[k].prev && !map[k].start)) delete map[k]; });
    if (Object.keys(map).length) el.dataset.sources = JSON.stringify(map); else delete el.dataset.sources;
  }
  /* What a run is asked for when it starts ("at start" at a field; the flow writes {"arg": name}).
     The step keeps the name and the suggestion; what is typed for a run stands here, by name,
     and never becomes the flow's. */
  var ASKED = {};
  function newAsk(param) {
    var taken = {}, name = param, n = 1;
    steps().forEach(function (el) { var map = sourcesOf(el); Object.keys(map).forEach(function (k) { if (map[k].start) taken[map[k].start] = true; }); });
    while (taken[name]) name = param + (++n);
    return name;
  }
  // the start's values: {args, missing: [the steps that still lack one]}
  function askedArgs() {
    var args = {}, missing = [];
    steps().forEach(function (el) {
      var map = sourcesOf(el);
      Object.keys(map).forEach(function (k) {
        var name = map[k].start; if (!name) return;
        var value = ASKED[name] != null ? ASKED[name] : map[k].text || '';
        if (value.trim()) args[name] = value; else if (missing.indexOf(el) < 0) missing.push(el);
      });
    });
    return { args: args, missing: missing };
  }
  // the steps with a question for the start stand open, so that it is seen; the cursor in the first empty one
  function openAsks(only) {
    var first = null;
    steps().forEach(function (el) {
      var map = sourcesOf(el), asks = Object.keys(map).some(function (k) { return map[k].start; });
      if (!asks || (only && only.indexOf(el) < 0)) return;
      if (!isLarge(el)) el = swapFace(el, true) || el;
      first = first || el;
    });
    if (!first) return;
    settle();
    first = steps().filter(function (el) { return el.dataset.id === first.dataset.id; })[0] || first;
    first.scrollIntoView({ block: 'center', behavior: 'smooth' });
    var field = qa('.input-source[data-source="start"] .input-source-field', first).filter(function (f) { return !f.textContent; })[0];
    if (field) field.focus({ preventScroll: true });
  }
  function takers(op) { return (op.params || []).filter(function (p) { return p.takes; }); }
  /* Whether a parameter reads the step above without a word: the first one that takes a value,
     and only where the engine puts what comes from above into it (consumes_optional). A step
     with an input of its own (Send Image to Phone: a picture) gets that there; its message
     reads the step above only when it is told to, and then the flow says so by name (flowOf).
     It used to say "previous" by itself, and the saved flow knew nothing of it. */
  function isFirstTaker(op, param) { var first = takers(op)[0]; return !!op.consumes_optional && !!first && first.name === param.name; }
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
    return { mine: mine, from: from || null, prev: prev, source: mine.start ? 'start' : from ? mine.from : (mine.text != null || !prev || !asked) ? 'custom' : 'previous' };
  }
  function readsAbove(el, list, index, above) {
    var op = OPS[el.dataset.op], all = takers(op), wired = wiredOf(el);
    // wired by name: it reads the step above only where that is the one it names
    if (wired) return !wired.none && index > 0 && wired.ids.indexOf(list[index - 1].dataset.id) >= 0;
    if (op.gate || !all.length || !op.consumes_optional) return true;
    return all.some(function (param) { return sourceOf(el, list, index, param, above).source === 'previous'; });
  }
  // whether a field of the step reads the step right above it, chosen as "previous" or by its name
  function fieldReads(el, list, index, above) {
    var op = OPS[el.dataset.op];
    return !op.gate && index > 0 && takers(op).some(function (param) {
      var is = sourceOf(el, list, index, param, above);
      return is.source === 'previous' || is.from === list[index - 1];
    });
  }
  // the types that really reach a step: from the one above (`above`, null: nothing) and from the named ones
  function getsOf(el, list, above) {
    var map = sourcesOf(el), wired = wiredOf(el), got = above ? [above] : [];
    var ids = Object.keys(map).map(function (k) { return map[k].from; }).concat(wired ? wired.ids : []);
    list.forEach(function (s) { if (ids.indexOf(s.dataset.id) >= 0) got.push(outAt(s)); });
    return got.filter(function (t, i) { return got.indexOf(t) === i; });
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
    var op = OPS[el.dataset.op], all = takers(op), roots = qa('.input-source:not(.lab-adder)', el), seen = {};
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
      menu.appendChild(entry('start', 'at start')).title = 'Every run asks for this text when it starts. What you write here is its suggestion.';
      candidates(list, index, param).forEach(function (src) { menu.appendChild(entry(idOf(src), nameAt(src, list.indexOf(src)))); });
    }
    var from = is.from, source = is.source;
    var label = source === 'start' ? 'at start' : from ? nameAt(from, list.indexOf(from)) : source, chip = q(':scope > .body > .select-chip-step', root);
    var field = q('.input-source-field', root), writable = lab.dataset.run !== 'on';
    // only what differs is set: a field that is written in keeps its cursor
    var typed = source === 'start' && !writable && ASKED[mine.start] != null ? ASKED[mine.start] : mine.text || '';
    if (root.dataset.source !== source || chip.textContent !== label || ((source === 'custom' || source === 'start') && field.textContent !== typed)) {
      window.inputSourceSet(root, source, label, typed);
    }
    root._typed = typed;
    if (source === 'start') { field.setAttribute('contenteditable', 'plaintext-only'); field.dataset.placeholder = writable ? 'Suggestion for the start, or empty' : 'Needed for the start'; }
    else if (!writable) field.setAttribute('contenteditable', 'false');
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
        else if (named.indexOf(src) < 0 && src !== list[index - 1]) named.push(src);   // the step right above is no fan, the joint shows it
      });
      if (changed) setSources(el, map);
      var wired = wiredOf(el);
      if (wired && !wired.none) {
        var above = list.slice(0, index), found = wired.ids.map(function (id) { return above.filter(function (s) { return s.dataset.id === id; })[0]; });
        if (collects(op) && found.some(function (src) { return !src; })) {
          // a list of inputs loses the one that is gone (and its seconds), not all of them
          var secs = secondsOf(el, wired.ids.length);
          keepInputs(el, wired.ids.filter(function (id, i) { return found[i]; }), secs.filter(function (x, i) { return found[i]; }));
          found = found.filter(Boolean);
        }
        if (found.some(function (src) { return !src; })) delete el.dataset.wired;   // a named step is gone or below: the step reads the one above again
        else found.forEach(function (src) { if (named.indexOf(src) < 0 && src !== list[index - 1]) named.push(src); });
      }
      named.sort(function (a, b) { return list.indexOf(a) - list.indexOf(b); });
      sources.push(named);
      named.forEach(function (src) { readers[list.indexOf(src)].push(el); });
      if (isLarge(el)) { showSource(el, list, index); showInputs(el, list, index); showIn(el, list, index); }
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
  /* The inputs of a step that collects several (consumes: many - the pictures of a GIF,
     the parts of a clip). Its form draws them as a list (list.default.source in a
     row-list): one row per input in the order they are played - grip, picture, the step's
     name, its seconds, copy, close - below a trigger that adds one. What the list says is
     the step's wiring (data-wired, the flow's `in`) and the parameter `durations`, one
     number per row. A step that names no input reads the step above: that one is the row.
       add      the trigger above the list opens the menu of a source field (a hidden
                input-source, so the drawn menu and base.js's keys are used as they are)
                with the steps above whose result fits
       grip     carries the row to another place: the order of the frames
       copy     the same input once more, right below
       close    takes the row out */
  function collects(op) { return !!op && !op.gate && op.consumes === 'many'; }
  function inputList(el) { return q('[data-param] .list.list--source', el); }
  function writable() { return lab.dataset.run !== 'on'; }
  function fitting(list, index, op) {
    return list.slice(0, index).filter(function (s) { var o = OPS[s.dataset.op]; return !o.gate && fits(portOut(o), op.input_type); });
  }
  // the ids the step reads, top to bottom: as wired, or the step above where nothing is said
  function inputsOf(el, list, index) {
    var op = OPS[el.dataset.op], wired = wiredOf(el), can = fitting(list, index, op);
    if (wired) return wired.ids.filter(function (id) { return can.some(function (s) { return s.dataset.id === id; }); });
    return can.length && index > 0 ? [idOf(can[can.length - 1])].filter(function () {
      // "the step above" is the nearest one that makes something: a gate hands it on
      var above = list.slice(0, index).reverse().filter(function (s) { return !OPS[s.dataset.op].gate; })[0];
      return above === can[can.length - 1];
    }) : [];
  }
  // one number per input: the parameter's list, its last number for every input past its end
  function secondsOf(el, n) {
    var param = paramOf(el, 'durations'), said = FORM.valuesOf(el).durations;
    if (said == null || said === '') said = param && param.default != null ? param.default : '1';
    var given = String(said).split(',').map(parseFloat).filter(function (x) { return !isNaN(x); }), all = [];
    if (!given.length) given = [1];
    for (var i = 0; i < n; i++) all.push(i < given.length ? given[i] : given[given.length - 1]);
    return all;
  }
  function keepInputs(el, ids, secs) {
    if (ids.length) el.dataset.wired = JSON.stringify(ids); else delete el.dataset.wired;
    var values = FORM.valuesOf(el), same = secs.every(function (x) { return x === secs[0]; });
    if (secs.length) values.durations = same ? String(secs[0]) : secs.join(','); else delete values.durations;
    if (Object.keys(values).length) el.dataset.values = JSON.stringify(values); else delete el.dataset.values;
  }
  function setInputs(el, ids, secs) { keepInputs(el, ids, secs); settle(); }
  function showInputs(el, list, index) {
    var op = OPS[el.dataset.op], box = collects(op) && inputList(el);
    if (!box) return;
    // the drawn rows are the sample: one row and the line between two are kept, the rest goes
    if (!box.labRow) { box.labRow = q(':scope > .list-row', box); box.labLine = q(':scope > .static-divider', box); }
    if (!box.labRow) return;
    var ids = inputsOf(el, list, index), secs = secondsOf(el, ids.length), free = writable();
    box.textContent = '';
    var line = function () { if (box.labLine) box.appendChild(box.labLine.cloneNode(true)); };
    if (ids.length) line();
    ids.forEach(function (id, i) {
      var src = list.filter(function (s) { return s.dataset.id === id; })[0], row = box.labRow.cloneNode(true);
      var made = null; try { made = JSON.parse(src.dataset.made || 'null'); } catch (e) { made = null; }
      var title = q(':scope > .title', row), thumb = q(':scope > .static-thumb', row), value = q(':scope > .input-value', row);
      row.dataset.at = i;
      if (title) title.textContent = nameAt(src, list.indexOf(src));
      if (thumb) thumb.style.backgroundImage = kindOf(made) === 'image' ? 'url("' + made.url + '")' : 'none';   // the sample's picture is nobody's
      if (value) { window.inputValueSet(value, secs[i]); qa('input', value).forEach(function (f) { f.readOnly = !free; }); }
      qa('.trigger', row).forEach(function (t) { t.disabled = !free; });
      box.appendChild(row); line();
    });
    // the trigger that adds: the first one of the row above the list's row
    var part = box.closest('[data-param]'), above = part && part.previousElementSibling;
    var add = above && /(^|\s)row-trigger/.test(above.className) ? q('.trigger:not(.is-hidden)', above) : null;
    if (!add) return;
    add.classList.add('lab-add');
    add.disabled = !free || !fitting(list, index, op).length;
    if (!q('.lab-adder', add.parentNode) && TPL.chip) {
      var adder = TPL.chip.closest('.input-source').cloneNode(true);
      adder.classList.add('lab-adder'); adder.classList.remove('is-open', 'is-step', 'is-media', 'is-long');
      adder.setAttribute('data-no-custom', ''); adder.removeAttribute('data-param'); adder.dataset.source = '';
      add.parentNode.appendChild(adder);
    }
  }
  function inputsAt(target) {   // the open step and its list as they stand, for a click in a row
    var el = target.closest(LARGE), list = steps(), index = list.indexOf(el);
    if (!el || index < 0 || !collects(OPS[el.dataset.op]) || !writable()) return null;
    var ids = inputsOf(el, list, index);
    return { el: el, list: list, index: index, ids: ids, secs: secondsOf(el, ids.length) };
  }
  document.addEventListener('click', function (e) {
    var add = e.target.closest && e.target.closest('.lab-chain .trigger.lab-add');
    if (add && !add.disabled) {
      var now = inputsAt(add), adder = now && q('.lab-adder', add.parentNode); if (!adder) return;
      var menu = q(':scope > .menu', adder); menu.textContent = '';
      fitting(now.list, now.index, OPS[now.el.dataset.op]).forEach(function (src) {
        var b = TPL.chip.cloneNode(true);
        b.dataset.source = idOf(src); b.textContent = nameAt(src, now.list.indexOf(src)); b.setAttribute('aria-pressed', 'false'); b.classList.remove('is-hover');
        menu.appendChild(b);
      });
      adder.dataset.source = '';
      adder.style.left = add.offsetLeft + 'px';   // below the trigger, wherever the row puts it
      q(':scope > .body > .select-chip-step', adder).click();   // base.js opens the menu of a source field on its chip
      return;
    }
    var act = e.target.closest && e.target.closest('.lab-chain .list-row--source > .board > .trigger');
    if (!act || act.disabled) return;
    var here = inputsAt(act), at = here ? Number(act.closest('.list-row').dataset.at) : -1;
    if (at < 0 || at >= here.ids.length) return;
    var copy = !!q('use[href$="#copy"]', act);
    if (copy) { here.ids.splice(at + 1, 0, here.ids[at]); here.secs.splice(at + 1, 0, here.secs[at]); }
    else { here.ids.splice(at, 1); here.secs.splice(at, 1); }
    setInputs(here.el, here.ids, here.secs);
  });
  // the menu chose: one more input, at the end
  document.addEventListener('source-change', function (e) {
    var adder = e.target.closest && e.target.closest('.lab-chain .lab-adder');
    if (!adder) return;
    var now = inputsAt(adder), id = e.detail.source;
    adder.dataset.source = '';
    if (!now || !id) return;
    setInputs(now.el, now.ids.concat(id), now.secs.concat(now.secs.length ? now.secs[now.secs.length - 1] : secondsOf(now.el, 1)[0]));
  });
  // a row's seconds: written down, the list stays as it is (the field keeps its cursor)
  document.addEventListener('value-change', function (e) {
    var row = e.target.closest && e.target.closest('.lab-chain .list-row--source');
    if (!row) return;
    var now = inputsAt(row), at = Number(row.dataset.at);
    if (!now || !(at < now.ids.length) || isNaN(e.detail.value)) return;
    now.secs[at] = e.detail.value;
    keepInputs(now.el, now.ids, now.secs);
  });
  // the grip carries a row: it follows the pointer, and where it is let go is its place
  var lifted = null;
  document.addEventListener('pointerdown', function (e) {
    var grip = e.target.closest && e.target.closest('.lab-chain .list-row--source > .ico-drag');
    if (!grip || e.button !== 0 || lifted || !inputsAt(grip)) return;
    e.preventDefault();
    var row = grip.closest('.list-row');
    lifted = { row: row, y0: e.clientY, from: Number(row.dataset.at), to: Number(row.dataset.at) };
    row.classList.add('lab-lifted');
  });
  document.addEventListener('pointermove', function (e) {
    if (!lifted) return;
    lifted.row.style.transform = 'translateY(' + (e.clientY - lifted.y0) + 'px)';
    // its place: as many rows as lie with their middle above the pointer
    lifted.to = qa(':scope > .list-row', lifted.row.parentNode).filter(function (r) {
      if (r === lifted.row) return false;
      var box = r.getBoundingClientRect(); return box.top + box.height / 2 < e.clientY;
    }).length;
  });
  var dropRow = function () {
    if (!lifted) return;
    var was = lifted, now = inputsAt(was.row);
    lifted = null;
    was.row.classList.remove('lab-lifted'); was.row.style.transform = '';
    if (!now || was.to === was.from) return;
    now.ids.splice(was.to, 0, now.ids.splice(was.from, 1)[0]);
    now.secs.splice(was.to, 0, now.secs.splice(was.from, 1)[0]);
    setInputs(now.el, now.ids, now.secs);
  };
  document.addEventListener('pointerup', dropRow);
  document.addEventListener('pointercancel', dropRow);
  /* Where a step's one input comes from: the drawn row `(in)` - a source field that is
     not typed into. It offers "previous" (the step above, as the chain reads) and the
     steps above whose result fits; a step chosen there is the flow's `in`. A step that
     takes nothing, or several (its list, showInputs), has no such row. */
  function showIn(el, list, index) {
    var op = OPS[el.dataset.op], row = q('[data-param="' + IN + '"]', el), root = row && q('.input-source', row);
    if (!root) return;
    var takes = !op.gate && op.consumes === 'one';
    row.classList.toggle('is-hidden', !takes);
    if (!takes) return;
    root.setAttribute('data-no-custom', '');
    var can = fitting(list, index, op), wired = wiredOf(el), menu = q(':scope > .menu', root);
    var from = wired && !wired.none && wired.ids.length === 1 ? can.filter(function (s) { return s.dataset.id === wired.ids[0]; })[0] : null;
    if (!root.classList.contains('is-open')) {
      menu.textContent = '';
      var entry = function (source, label) {
        var b = TPL.chip.cloneNode(true);
        b.dataset.source = source; b.textContent = label; b.setAttribute('aria-pressed', 'false'); b.classList.remove('is-hover');
        menu.appendChild(b);
      };
      if (index > 0) entry('previous', 'previous');
      can.forEach(function (src) { entry(idOf(src), nameAt(src, list.indexOf(src))); });
    }
    var source = from ? idOf(from) : 'previous', label = from ? nameAt(from, list.indexOf(from)) : 'previous';
    if (root.dataset.source !== source) window.inputSourceSet(root, source, label, '');
    var field = q('.input-source-field', root);
    if (field) field.setAttribute('contenteditable', 'false');
  }
  document.addEventListener('source-change', function (e) {
    var root = e.target, row = root.closest && root.closest('.lab-chain [data-param="' + IN + '"]'), el = row && row.closest(STEP);
    if (!el || lab.dataset.run === 'on') return;
    var source = e.detail.source;
    if (source === 'previous') delete el.dataset.wired; else el.dataset.wired = JSON.stringify(source);
    settle();
  });
  // the chip chose: remember it on the step, then the port and the joints follow
  document.addEventListener('source-change', function (e) {
    var root = e.target, el = root.closest && root.closest(STEP);
    if (!el || !root.dataset.param) return;
    var map = sourcesOf(el), mine = map[root.dataset.param] || {}, source = e.detail.source;
    if (source === 'previous') delete mine.text;      // chosen, or the field was emptied (base.js): nothing typed is left
    if (source === 'custom' || source === 'start') mine.text = q('.input-source-field', root).textContent;   // the event comes before the lab hears the typing
    if (source === 'previous' || source === 'custom' || source === 'start') delete mine.from; else mine.from = source;
    if (source === 'start') mine.start = mine.start || newAsk(root.dataset.param); else delete mine.start;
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
    if (root.dataset.source === 'start' && lab.dataset.run === 'on') { ASKED[(sourcesOf(root.closest(STEP))[root.dataset.param] || {}).start] = field.textContent; return; }   // for this run, not for the flow
    if (root.dataset.source !== 'custom' && root.dataset.source !== 'start') return;   // emptied and back on "previous" (base.js): already heard as source-change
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
    var el = drag.el, slot = drag.slot, glide = pace('drop', parseFloat(token('motion-base')) || 300);
    cancelAnimationFrame(drag.raf);
    document.body.classList.remove('lab-dragging');
    qa('.lab-chain > .is-matching').forEach(function (m) { m.classList.remove('is-matching'); });
    drag.landed = true;   // in the chain again, or gone: what read it is told now (settle)
    if (!slot) {
      drag.slot = null; settle();
      el.style.transition = 'opacity ' + glide + 'ms ' + curve('drop');
      el.style.opacity = '0';
      setTimeout(function () { el.remove(); }, glide + 100);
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
    el.style.transition = 'translate ' + glide + 'ms ' + curve('drop');
    el.style.translate = '0px 0px';
    var done = function () { el.style.transition = ''; el.style.translate = ''; };
    el.addEventListener('transitionend', done, { once: true });
    setTimeout(done, glide + 300);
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
  function blinks(tone, how) { return tone + (TPL.dots.indexOf(tone + how) >= 0 ? how : ' is-pulse'); }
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
      dot.className = state === 'busy' ? 'static-dot static-dot--' + blinks(toneOf(op, el), op.gate ? ' is-waiting' : ' is-busy')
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
    var mine = ++run, failAt = parseInt((q('[data-lab=fail]') || {}).value, 10) || 0;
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
    // on a screen nothing is played: the Runner shows the run the screen holds (HOST.mode)
    if (hosted) { if (mode !== 'runner') stopRun(); if (HOST.mode) HOST.mode(mode); return; }
    if (mode !== 'runner') { stopRun(); return; }
    startRun();
  }
  document.addEventListener('switch-change', function (e) {
    if (e.target.closest('.lab-head, .lab-switch')) setMode(e.detail.value);
  });

  /* On a phone (js/phone.js) a finger that moves scrolls. In the list of steps a tap adds
     the step at the end of the chain; in the chain a tap opens a step, and a finger that
     rests on one for a moment takes it, to put it elsewhere or on the place that removes it. */
  var HOLD = 380;
  function touching() { return !!(window.phone && window.phone.on()); }
  function addStep(pill) {
    var el = makeStep(OPS[pill.dataset.op]);
    if (OPS[pill.dataset.op].gate && !steps().length) return;   // a gate checks what the step above made
    chain.appendChild(el);
    evenWidth(el);
    settle();
    window.phone.step(el);
  }
  // once a step is carried the page must not scroll under it; the browser asks here, not at the pointer
  document.addEventListener('touchmove', function (e) { if (drag && drag.started && e.cancelable) e.preventDefault(); }, { passive: false });
  // a tap that opened or added a step is spent: the click the browser sends after it would
  // land on what stands there now (the open step's name) and bring up the keyboard. Heard on
  // the pressed part itself: it may have left the page by then, and the document hears nothing.
  var spent = false;
  function spend(target) {
    target.addEventListener('touchend', function (e) { if (spent && e.cancelable) e.preventDefault(); spent = false; }, { passive: false, once: true });
  }
  document.addEventListener('contextmenu', function (e) { if (touching() && e.target.closest('.lab-chain > .vocab--medium, .lab-chain > .gate--medium, .lab-vocabs')) e.preventDefault(); });

  document.addEventListener('pointerdown', function (e) {
    if (e.button !== 0 || drag) return;
    // an open step is a form: its controls keep their pointer, it is not carried
    var pill = e.target.closest('.lab-vocabs .content-inner > .vocab, .lab-vocabs .sections > .gate'), step = e.target.closest(MEDIUM);
    if (e.target.closest('.fan-ins > .vocab, .fan-outs > .vocab')) return;   // a mini step is clicked, not carried
    if (!pill && !step) return;
    if (touching()) { spent = false; spend(e.target); } else e.preventDefault();
    drag = { src: pill || step, fromChain: !!step, x0: e.clientX, y0: e.clientY, started: false, slot: null };
    if (touching() && step && lab.dataset.run !== 'on') drag.hold = setTimeout(function () {
      if (!drag || drag.started) return;
      if (navigator.vibrate) navigator.vibrate(15);
      window.phone.carrying(true);
      start(e); move(e);
    }, HOLD);
  });
  document.addEventListener('pointermove', function (e) {
    if (!drag) return;
    if (!drag.started) {
      if (lab.dataset.run === 'on') return;   // the Runner shows the chain, it does not rebuild it: a press stays a click
      if (Math.abs(e.clientX - drag.x0) + Math.abs(e.clientY - drag.y0) < (touching() ? 10 : START)) return;
      if (touching()) { clearTimeout(drag.hold); drag = null; return; }   // the finger scrolls
      start(e);
    }
    move(e);
  });
  function end(e) {
    if (!drag) return;
    clearTimeout(drag.hold);
    spent = touching() && !!e && e.type === 'pointerup';
    if (drag.started) { drop(); if (window.phone) window.phone.carrying(false); }
    else if (touching() && e && e.type === 'pointercancel') { /* the browser took the finger to scroll */ }
    else if (touching() && !drag.fromChain) addStep(drag.src);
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
    foldUp(head.parentNode.parentNode);
  });

  // the waiting gate's two actions decide the run
  document.addEventListener('click', function (e) {
    var act = e.target.closest('.lab-chain > .gate--large.is-busy .actions > .trigger');
    if (act && waiting) waiting(act.classList.contains('tone-blue'));
    // a real run waits at this gate: the screen passes the decision on
    else if (act && hosted && HOST.decide) HOST.decide(act.classList.contains('tone-blue'), act.closest('.gate').dataset.fix);
  });

  /* ── a real flow in the chain (hosted) ─────────────────────────────────────
     A flow is a list of steps, each {"<vocabulary>": {parameters}} or a stop for a person
     ({"gate": "question"} / {"review": …}). Loading puts one step per entry into the chain:

       id           data-id (the engine's name for the step). An id the flow wrote is also
                    the step's own name, so three steps of one vocabulary can be told apart.
       a literal    of a parameter that takes a value from a step (a prompt): the field's
                    typed text (data-sources {text}); of any other parameter: data-values.
       {"from": id} of such a parameter: the field reads that step (data-sources {from}).
       in           data-wired (wiredOf).
       the rest     a run input ({"arg": …}), a parameter the vocabulary does not list, a
                    gate's answer form: not shown, kept as written (data-spec).

     Writing the chain back (flowOf) starts from what was read and puts in what the chain
     says now, so a flow that was only looked at comes back as it was. */
  function unknownOp(name) {
    return { name: name, label: name, unknown: true, consumes: 'one', input_type: 'any', output_type: 'any', params: [],
             plain: 'This step is not in the vocabulary (any more).' };
  }
  function loadFlow(flow) {
    run++; waiting = null; ASKED = {};
    chain.textContent = '';
    var above = {};   // the ids of the vocabulary steps read so far: what a field can read from
    ((flow && flow.steps) || []).forEach(function (entry) {
      var key = Object.keys(entry || {})[0], body = entry[key], el;
      if (!key) return;
      if (key === 'gate' || key === 'review') {
        el = makeStep(GATE);
        el.dataset.kind = key;
        el.dataset.spec = JSON.stringify(body == null ? '' : body);
        var asked = typeof body === 'string' ? body : (body && body.prompt) || '';
        if (asked && asked !== ASKS) el.dataset.instruction = asked;   // the stand-in is not the user's words
        if (body && typeof body === 'object' && body.id) el.dataset.id = body.id;
      } else {
        var op = OPS[key] || (OPS[key] = unknownOp(key)), given = body && typeof body === 'object' ? body : {};
        var byName = {}, values = {}, sources = {}, asks = {}, modelled = [];
        (op.params || []).forEach(function (p) { byName[p.name] = p; });
        Object.keys(given).forEach(function (k) {
          var v = given[k], param = byName[k];
          if (k === 'id' || k === 'in' || !param) return;
          if (v && typeof v === 'object' && typeof v.arg === 'string' && v.arg) {   // asked for when a run starts
            if (param.takes) sources[k] = { start: v.arg, text: v.default == null ? '' : String(v.default) };
            else { asks[k] = v.arg; if (v.default != null) values[k] = v.default; }
            modelled.push(k);
            return;
          }
          if (v && typeof v === 'object' && !Array.isArray(v)) {
            // a field that reads a step above; one that reads something else (the answer a person
            // gave at a stop, `<stop>.<field>`) is not the lab's to show and stays as written
            if (param.takes && typeof v.from === 'string' && Object.keys(v).length === 1 && above[v.from]) { sources[k] = { from: v.from }; modelled.push(k); }
            return;
          }
          if (param.takes) { if (typeof v === 'string') { sources[k] = { text: v }; modelled.push(k); } return; }
          values[k] = v; modelled.push(k);
        });
        // an id that only repeats the vocabulary's stem (image) says less than the vocabulary's label
        var stem = op.default_id || key.split('.')[0], id = typeof given.id === 'string' && given.id ? given.id : stem;
        el = makeStep(op, id !== stem ? id : '');
        el.dataset.spec = JSON.stringify(given);
        el.dataset.id = id;
        above[id] = true;
        if (given.in != null) el.dataset.wired = JSON.stringify(given.in);
        if (modelled.length) el.dataset.modelled = JSON.stringify(modelled);
        if (Object.keys(values).length) el.dataset.values = JSON.stringify(values);
        if (Object.keys(sources).length) el.dataset.sources = JSON.stringify(sources);
        if (Object.keys(asks).length) el.dataset.asks = JSON.stringify(asks);
        restDot(el, op);   // the dot follows the values (a paid model)
      }
      evenWidth(chain.appendChild(el));
    });
    settle();
  }
  function flowOf() {
    var list = steps();
    return list.map(function (el, index) {
      var op = OPS[el.dataset.op], base = null, out = {}, entry = {};
      try { base = JSON.parse(el.dataset.spec || 'null'); } catch (e) { base = null; }
      if (op.gate) {
        // an approval nobody wrote an instruction for still asks something: the engine
        // takes no gate without a prompt, and the flow would not start (user 2026-12-21)
        var asked = el.dataset.instruction || ASKS;
        if (base && typeof base === 'object') { Object.keys(base).forEach(function (k) { out[k] = base[k]; }); out.prompt = asked; entry[el.dataset.kind || 'gate'] = out; }
        else entry[el.dataset.kind || 'gate'] = asked;
        return entry;
      }
      var isNew = base == null, modelled = [], values = {}, asks = {}, sources = sourcesOf(el), now = {};
      base = base && typeof base === 'object' ? base : {};
      try { modelled = JSON.parse(el.dataset.modelled || '[]'); } catch (e) { modelled = []; }
      try { values = JSON.parse(el.dataset.values || '{}'); } catch (e) { values = {}; }
      Object.keys(values).forEach(function (k) { now[k] = values[k]; });
      // a choice or a number the flow asks for at its start: what is set here is its suggestion
      try { asks = JSON.parse(el.dataset.asks || '{}'); } catch (e) { asks = {}; }
      Object.keys(asks).forEach(function (k) { now[k] = { arg: asks[k] }; if (values[k] != null) now[k].default = values[k]; });
      Object.keys(sources).forEach(function (k) {
        var mine = sources[k], above = index ? list.slice(0, index).reverse().filter(function (s) { return !OPS[s.dataset.op].gate; })[0] : null;
        if (mine.start) { now[k] = { arg: mine.start }; if (mine.text) now[k].default = mine.text; }
        else if (mine.from) now[k] = { from: mine.from };
        else if (mine.text != null && mine.text !== '') now[k] = mine.text;
        else if (mine.prev && above) now[k] = { from: idOf(above) };   // "previous", said for a field that is not the first to read: by name
      });
      if (isNew) out.id = idOf(el);   // a step put in here says its name; one that was read keeps what the flow wrote
      Object.keys(base).forEach(function (k) {
        if (k === 'id') out.id = el.dataset.id || base.id;
        else if (k === 'in') { if (el.dataset.wired) out.in = JSON.parse(el.dataset.wired); }
        else if (k in now) out[k] = now[k];
        else if (modelled.indexOf(k) < 0) out[k] = base[k];   // not shown: as written; shown and emptied: gone
      });
      Object.keys(now).forEach(function (k) { if (!(k in out)) out[k] = now[k]; });
      if (!('in' in out) && el.dataset.wired) out.in = JSON.parse(el.dataset.wired);   // inputs chosen here (showInputs)
      entry[op.name] = out;
      return entry;
    });
  }
  /* A real run on the chain: the screen says what became of each step (`at`: one entry per
     step of the chain, {state: idle|busy|done|failed, made: {url, type} | {text}, error}).
     A gate shows what the step above it made. */
  function showRun(at) {
    run++; waiting = null;
    var made = null;
    (at || []).forEach(function (now, i) {
      var el = steps()[i];
      if (!el || !now) return;
      var op = OPS[el.dataset.op];
      if (!op.gate) made = now.made || null;
      if (op.gate && now.made) made = now.made;   // the text as it stands at the stop: whole, or corrected there
      var mine = op.gate ? made : now.made;
      if (mine) el.dataset.made = JSON.stringify(mine); else delete el.dataset.made;
      var state = now.state || 'idle', same = (el.dataset.state || 'idle') === state;
      if (same && isLarge(el)) { fillMade(el); return; }   // the same state with a result that came since
      el = setState(el, state, state === 'failed' && now.error ? { text: now.error } : null);
      // a stop that starts to wait opens by itself: it shows what is to be decided, and its two actions
      if (op.gate && state === 'busy' && !isLarge(el)) { swapFace(el, true); toGate(); }
    });
  }
  /* The stop that waits, in the middle of the canvas (user 2026-12-28); one that is higher
     than the canvas stands with its end in view, where its two actions are. The pictures of
     the steps above come later and push it down: it is followed until the chain keeps its
     size, and left alone as soon as a person scrolls. */
  var following = null;
  function toGate() {
    var gate = steps().filter(function (el) { return OPS[el.dataset.op].gate && el.dataset.state === 'busy'; })[0];
    if (following) following();
    if (!gate) return false;
    var hands = ['wheel', 'touchstart', 'pointerdown', 'keydown'], timer = 0;
    // the canvas keeps the room of the header and the footer clear itself (scroll-padding, screen.css)
    var bring = function () { gate.scrollIntoView({ block: gate.offsetHeight > canvas.clientHeight ? 'end' : 'center', behavior: 'smooth' }); };
    var sizes = new ResizeObserver(function () { bring(); clearTimeout(timer); timer = setTimeout(stop, 3000); });
    function stop() { clearTimeout(timer); sizes.disconnect(); hands.forEach(function (h) { document.removeEventListener(h, stop, true); }); following = null; }
    following = stop;
    hands.forEach(function (h) { document.addEventListener(h, stop, true); });
    sizes.observe(chain); sizes.observe(gate);   // says the size it has now, too: the first bring
    return true;
  }
  function chooseMode(mode) {
    var key = q('.lab-switch .select-switch-option[data-value="' + mode + '"], .lab-head .select-switch-option[data-value="' + mode + '"]');
    if (key && window.selectSwitchChoose) window.selectSwitchChoose(key);
    lab.dataset.run = mode === 'runner' ? 'on' : 'off';
    qa(LARGE).forEach(function (el) { titleField(el).readOnly = mode === 'runner'; fillGate(el); });
    syncSources();
    if (mode !== 'runner') stopRun();
  }
  /* The Builder / Runner switch of a screen: the drawn select-switch with two keys, in the
     screen's header (the lab page writes its own out by hand). */
  function hostSwitch() {
    var box = q('.lab-switch');
    if (!box || !TPL.switch || q('.select-switch', box)) return;
    var sw = TPL.switch.cloneNode(true), keys = qa(':scope > .select-switch-option', sw);
    keys.slice(2).forEach(function (k) { k.remove(); });
    [['builder', 'Builder'], ['runner', 'Runner']].forEach(function (pair, i) {
      var k = keys[i]; if (!k) return;
      k.dataset.value = pair[0]; k.disabled = false; k.classList.remove('is-in', 'is-disabled');
      k.setAttribute('aria-checked', String(!i)); k.setAttribute('tabindex', i ? '-1' : '0');
      (q('.label', k) || k).textContent = pair[1];
    });
    box.appendChild(sw);
  }

  /* What the chain holds, for a test or the console: [{id, op, label (its own name or null), in, out, open, matching, shyIn, shyOut, state, sources, fanIn}, …] (shy: that port has
     drawn back; state: idle, busy, done or failed; sources: per parameter {from: <id of a step above>} and/or {text: what was typed},
     as the engine reads {"from": "<id>"} - a parameter that is not named reads the step above where that fits, else it is typed; fanIn: the step shows the fan-in port; fans: the mini steps in its list, top to bottom, "<name>" or "<name> <state>";
     fanOut and readers: the same at the output port, for the steps that read this one;
     reads: the step reads the step above it). A gate also says gate (its instruction, the
     engine's {"gate": "…"}) and stamp (when it was decided, or null); waiting it is busy, declined failed. */
  window.vocabLab = {
    // hosted: a flow into the chain, the chain as a flow's steps, a run's states on it, the mode
    ops: function () { return OPS; },
    load: loadFlow, flow: flowOf, show: showRun, mode: chooseMode, toGate: toGate,
    asked: askedArgs, openAsks: openAsks, given: function (args) { ASKED = Object.assign({}, args); syncSources(); },
    host: function (hooks) { HOST = hooks || {}; },
    // the canvas has its size only once its view is shown: the scrollbar's width, the pills' even widths
    measure: function () {
      lab.style.setProperty('--lab-scrollbar-w', (canvas.offsetWidth - canvas.clientWidth) + 'px');
      steps().forEach(evenWidth); if (sidebar) measureMin(); settle();
    },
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
    // the joints once more, after the ports have changed their size (js/pixel-ports.js)
    settle: function () { setShy(); settle(); },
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
    if (hosted) hostSwitch();
    fillSidebar(res[1].ops, res[1].live, res[1].groups);
    measureMin();
    wireResize();
    lab.dataset.ready = 'true';
    document.dispatchEvent(new CustomEvent('lab-ready'));
  }).catch(function (err) {
    sidebarBox.textContent = 'The lab could not start: ' + err.message;
  });
})();
