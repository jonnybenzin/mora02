/* poetry.js - plays poems as QR codes, word after word, for ever. It is all there is on the page.
 *
 * How it looks is not written here but painted in the pixel studio: animations with these names
 * are templates, small films. A frame that is a QR code stands for the word, whatever the sample
 * says; any other frame is a picture and shown as it is. Every frame counts with its own way,
 * times, glow and colour, and the grid of poetry-default is the size of the codes. A sample painted
 * with the logo in its middle gives every word the logo (a word too long for that comes without).
 *   poetry-title     opens the poem: what is before its code, the title word by word, what is after it.
 *                    One word a code there too: a phone's camera shows the first few words only
 *   poetry-default   the words, one frame after the other, round and round
 *   poetry-sentence-out  after the last word of a sentence
 *   poetry-sentence-in   the first word of the sentence after it
 *   poetry-break-out     after a stanza, instead of poetry-sentence-out
 *   poetry-break-in      the first word of the stanza after it
 *   poetry-end           after the last word of the poem, instead of the outs
 * The outs and the end begin with the word that stands there already, so their first frame, if it
 * is a code and not the only one, is not played again; nor is the first picture of an in, if it
 * is the one that stands there. A missing out is left out, for a missing in the default speaks.
 *
 * The page says where things lie, on its body: data-poems and data-templates, folders with a slash.
 * Poems: index.json, a list of names, the newest first, and <name>.json:
 *   {"title": "...", "stanzas": [["a line", "..."], ...], "by": "the model, for the text out of sight"}
 *
 * It is a broadcast: plan.json beside the poems says when which poem starts, and everybody sees the
 * same word at the same moment. Whoever comes in between, comes in between. scripts/poetry-plan.js
 * writes the plan (`schedule` below); it carries the looks with it, for they decide how long a
 * poem takes. When a plan runs out before the next one is there, it goes round.
 *
 * To look at the templates: ?words shows the word and the template's name under the code, and
 * ?poem=<name> starts with that poem. ?sample plays a few words round and round in which every
 * template has its turn. All three play from the title, with the templates as they are saved
 * now, and so does a page that finds no plan. */
(function (root) {
  'use strict';
  var NS = 'http://www.w3.org/2000/svg', QUIET = 4;   // empty modules a reader wants around a code
  var KINDS = ['title', 'default', 'sentence-out', 'sentence-in', 'break-out', 'break-in', 'end'];

  // the words of a line; a dash that stands alone goes with the word before it
  function wordsOf(line) {
    return String(line).trim().split(/\s+/).filter(Boolean).reduce(function (all, w) {
      if (/^[^\p{L}\p{N}]+$/u.test(w) && all.length) all[all.length - 1] += ' ' + w; else all.push(w);
      return all;
    }, []);
  }
  // a poem as the steps to show: {kind, frame, word}; without a word the frame is its own picture
  function script(poem, looks) {
    var steps = [], turn = 0, words = looks['default'].frames;
    function film(kind, word, open) {
      var fr = looks[kind] ? looks[kind].frames : [];
      fr.forEach(function (f, i) { if (!(open && !i && f.code && fr.length > 1)) steps.push({ kind: kind, frame: i, word: f.code ? word : '' }); });
    }
    // the first word after an out
    function enter(kind, word) {
      var fr = looks[kind] ? looks[kind].frames : [], last = steps[steps.length - 1];
      if (!fr.some(function (f) { return f.code; })) { say(word); return; }
      fr.forEach(function (f, i) {
        var there = !i && f.cells && last && JSON.stringify(frameOf(last, looks).cells) === JSON.stringify(f.cells);
        if (!there) steps.push({ kind: kind, frame: i, word: f.code ? word : '' });
      });
    }
    function say(word) {
      do { var i = turn++ % words.length; steps.push({ kind: 'default', frame: i, word: words[i].code ? word : '' }); } while (!words[i].code);
    }
    var title = wordsOf(poem.title || ''), codes = [];
    if (looks.title) looks.title.frames.forEach(function (f, i) { if (f.code) codes.push(i); });
    if (codes.length) looks.title.frames.forEach(function (f, i) {
      if (!f.code) { if (i < codes[0] || i > codes[codes.length - 1]) steps.push({ kind: 'title', frame: i, word: '' }); }
      else if (i === codes[0]) title.forEach(function (w, n) { steps.push({ kind: 'title', frame: codes[n % codes.length], word: w }); });
    }); else title.forEach(say);
    var stanzas = poem.stanzas || [], after = '';
    stanzas.forEach(function (lines, n) {
      var all = [].concat.apply([], lines.map(wordsOf));
      all.forEach(function (w, i) {
        if (after) enter(after + '-in', w); else say(w);
        after = '';
        var kind = i < all.length - 1 ? (/[.!?\u2026]["'\u201d\u2019)]*$/.test(w) ? 'sentence' : '') : n < stanzas.length - 1 ? 'break' : 'end';
        if (kind === 'end') film('end', w, true);
        else if (kind) { film(kind === 'break' && !looks['break-out'] ? 'sentence-out' : kind + '-out', w, true); after = kind; turn = 0; }
      });
    });
    return steps;
  }
  // without a plan: the poem to play after `last`, one that came since `newest` first
  function next(names, last, newest) {
    if (last && names[0] > (newest || last)) return names[0];
    var older = names.filter(function (n) { return last && n < last; });
    return older[0] || names[0] || '';
  }
  // is this picture a code? then it has the three corners
  function isCode(rows) {
    var n = rows.length, eye = ['#######', '#.....#', '#.###.#', '#.###.#', '#.###.#', '#.....#', '#######'];
    var at = function (x, y) { return eye.every(function (line, dy) { return (rows[y + dy] || '').slice(x, x + 7).replace(/[^. ]/g, '#') === line; }); };
    return n >= 21 && at(0, 0) && at(n - 7, 0) && at(0, n - 7);
  }
  // does the mark stand in the middle of this code, with a cell of air around it, as pixel-qr.js puts it?
  function holds(rows, mark) {
    var n = rows.length, x0 = (n - mark.w) >> 1, y0 = (n - mark.h) >> 1;
    for (var y = -1; y <= mark.h; y++) for (var x = -1; x <= mark.w; x++) {
      var on = mark.cells.some(function (c) { return c.x === x && c.y === y; });
      if (on === /[. ]/.test((rows[y0 + y] || '')[x0 + x] || '.')) return false;
    }
    return true;
  }
  // a template as the page needs it: its frames with everything they say, without the sample codes
  function look(record) {
    var m = record.motion || {}, inks = record.inks || [];
    var inkOf = function (f, ch) { var c = f.ink || (ch !== '#' && inks[parseInt(ch, 36)]) || ''; return c === 'currentColor' ? '' : c; };
    var frames = (record.frames || []).map(function (f) {
      var o = {}, code = isCode(f.rows);
      ['duration', 'hold', 'ease', 'style', 'glow', 'glowSize'].forEach(function (k) { if (f[k] !== undefined) o[k] = f[k]; else if (m[k] !== undefined) o[k] = m[k]; });
      if (code) { o.code = true; o.rows = f.rows; o.ink = inkOf(f, f.rows[0][0]); return o; }
      o.cells = [];
      f.rows.forEach(function (r, y) { for (var x = 0; x < r.length; x++) if (r[x] !== '.' && r[x] !== ' ') o.cells.push([x, y, inkOf(f, r[x])]); });
      return o;
    });
    return { size: record.grid.W, motion: m, frames: frames };
  }
  var PLAIN = { size: 33, motion: { blur: 2 }, frames: [{ code: true, ink: '', duration: 1200, hold: 1800, glow: 0 }] };   // no templates at all
  function lookOf(records) {
    var out = {};
    KINDS.forEach(function (k) { if (records[k] && (records[k].frames || []).length) out[k] = look(records[k]); });
    // the logo is the picture the templates show between the codes; is it in the middle of this one too?
    var all = [].concat.apply([], KINDS.map(function (k) { return out[k] ? out[k].frames : []; }));
    var picture = all.filter(function (f) { return f.cells && f.cells.length; })[0], mark = null;
    if (picture) {
      var xs = picture.cells.map(function (c) { return c[0]; }), ys = picture.cells.map(function (c) { return c[1]; });
      var x0 = Math.min.apply(null, xs), y0 = Math.min.apply(null, ys);
      mark = { w: Math.max.apply(null, xs) - x0 + 1, h: Math.max.apply(null, ys) - y0 + 1, cells: picture.cells.map(function (c) { return { x: c[0] - x0, y: c[1] - y0 }; }) };
    }
    all.forEach(function (f) {
      if (f.code && mark && holds(f.rows, mark)) f.mark = mark;
      delete f.rows;
    });
    if (!out['default'] || !out['default'].frames.some(function (f) { return f.code; })) out['default'] = PLAIN;
    return out;
  }
  function frameOf(step, looks) { return looks[step.kind].frames[step.frame]; }
  function wayOf(f) { return Number(f.duration) > 0 ? Number(f.duration) : 900; }
  function stayOf(f) { return Number(f.hold) >= 0 ? Number(f.hold) : 1500; }
  function lengthOf(steps, looks) { return steps.reduce(function (ms, s) { var f = frameOf(s, looks); return ms + wayOf(f) + stayOf(f); }, 0); }

  /* The plan: {slots: [{name, at, ms, fresh}], loop, newest, cursor, looks}. `at` is when the slot
   * starts, in ms since 1970. After the last slot it goes round from slots[loop] on. */
  function locate(plan, now) {   // the slot on air: {i, start}
    var s = plan.slots, last = s[s.length - 1], end = last.at + last.ms, from = s[plan.loop].at, shift = 0, i = 0;
    if (now >= end) { shift = Math.floor((now - end) / (end - from) + 1) * (end - from); now -= shift; }
    while (i < s.length - 1 && now >= s[i].at + s[i].ms) i++;
    return { i: i, start: s[i].at + shift };
  }
  var LEAD = 20000;   // the first poem after silence starts a moment later: the upload comes first, then its title
  var AHEAD = 60000, MOST = 300;   // what starts within a minute stays: pages have it, and the upload needs a moment
  /* names: all poems, the newest first; lens: name -> ms; old: the plan before, or null.
   * What is on air ends in peace, then come the new poems, then the archive from where it was. */
  function schedule(names, lens, looks, old, now) {
    if (!names.length) return { slots: [], loop: 0, newest: '', cursor: '', looks: looks };
    var slots = [], cursor = '', newest = '', at = old && old.slots && !old.slots.length ? now + LEAD : now, a, b, i;
    if (old && old.slots && old.slots.length) {
      newest = old.newest; cursor = old.cursor || '';
      a = locate(old, now); b = locate(old, now + AHEAD);
      for (i = a.i, at = a.start; ; i = i + 1 < old.slots.length ? i + 1 : old.loop) {
        var slot = old.slots[i];
        if (names.indexOf(slot.name) < 0) { at = Math.max(now, slots.length ? at : now); break; }   // taken back: gone at once
        slots.push({ name: slot.name, at: at, ms: slot.ms, fresh: !!slot.fresh }); at += slot.ms;
        if (at > now + AHEAD) break;
      }
      for (var k = b.i; k >= 0; k--) if (!old.slots[k].fresh) { cursor = old.slots[k].name; break; }
      if (now < old.slots[0].at) { slots = []; at = now; }
    }
    var loop = slots.length;
    var fresh = names.filter(function (n) { return newest && n > newest; });
    var rest = names.filter(function (n) { return fresh.indexOf(n) < 0; });
    rest = rest.filter(function (n) { return !cursor || n < cursor; }).concat(rest.filter(function (n) { return cursor && n >= cursor; }));
    fresh.concat(rest).slice(0, MOST).forEach(function (n, j) {
      slots.push({ name: n, at: at, ms: lens[n], fresh: j < fresh.length }); at += lens[n];
    });
    return { slots: slots, loop: loop, newest: names[0], cursor: cursor, looks: looks };
  }
  var api = { KINDS: KINDS, wordsOf: wordsOf, script: script, next: next, isCode: isCode, lookOf: lookOf, lengthOf: lengthOf, locate: locate, schedule: schedule };
  if (typeof module !== 'undefined' && module.exports) { module.exports = api; return; }

  // ---------------------------------------------------------------- the page
  var P = root.PixelMotion, Q = root.PixelQr, body = document.body, ask = new URLSearchParams(location.search);
  var calm = root.matchMedia && matchMedia('(prefers-reduced-motion: reduce)');
  var svg = document.createElementNS(NS, 'svg'), defs = document.createElementNS(NS, 'defs'), ring = document.createElementNS(NS, 'g'), group = document.createElementNS(NS, 'g'), paths = [];   // the glow lies on the ring, a cut on the group in it
  svg.appendChild(defs); svg.appendChild(ring); ring.appendChild(group); body.appendChild(svg);
  var note = ask.has('words') || ask.has('sample') ? body.appendChild(document.createElement('p')) : null;

  function css(c) { return c.indexOf('--') === 0 ? getComputedStyle(document.documentElement).getPropertyValue(c).trim() : c; }
  function read(url) { return fetch(url, { cache: 'no-cache' }).then(function (r) { if (!r.ok) throw new Error(url + ': ' + r.status); return r.json(); }); }
  function wait(ms) { return new Promise(function (ok) { setTimeout(ok, ms); }); }

  var size = 0;
  function sized(n) {
    if (n === size) return;
    size = n; halo = {};
    svg.setAttribute('viewBox', [-QUIET, -QUIET, n + 2 * QUIET, n + 2 * QUIET].join(' '));
    defs.innerHTML = '<clipPath id="cut"><rect width="' + n + '" height="' + n + '"/></clipPath>';
  }
  // what a step shows, its colours as places in `inks`
  function sheet(step, looks, inks) {
    var f = step ? frameOf(step, looks) : { cells: [] }, cells = [], own = step ? looks[step.kind].size : size, by = Math.floor((size - own) / 2);
    var put = function (x, y, ink) { var c = ink ? css(ink) : home, i = inks.indexOf(c); cells.push([x, y, i < 0 ? inks.push(c) - 1 : i]); };
    if (f.code) Q.rows(step.word, size, undefined, f.mark && Q.length(step.word) <= Q.room(size, f.mark) ? f.mark : undefined).forEach(function (row, y) { for (var x = 0; x < size; x++) if (row[x] === '#') put(x, y, f.ink); });
    else f.cells.forEach(function (c) { put(c[0] + by, c[1] + by, c[2]); });
    return P.sheetFromCells(size, size, cells, step ? step.word : '');
  }
  /* Up to four thousand squares a picture with long trails: one element each is too much for a
   * phone. Squares of the same colour and nearly the same strength share one path. */
  function draw(f, inks) {
    var sorts = new Map();
    var add = function (r) {
      if (!(r.a > 0.02) || !(r.s > 0)) return;
      var way = r.p > 0 && r.p < 1 ? Math.round(r.p * 12) / 12 : r.p < 0.5 ? 0 : 1;
      var fill = r.color ? css(r.color) : r.c0 === r.c1 || inks[r.c0] === inks[r.c1] ? inks[r.c] : 'color-mix(in srgb, ' + inks[r.c1] + ' ' + Math.round(way * 100) + '%, ' + inks[r.c0] + ')';
      var key = Math.ceil(r.a * 16) / 16 + '|' + fill, d;
      var n = function (v) { return Math.round(v * 1000) / 1000; };
      if (r.r) {
        var t = r.r * Math.PI / 180, c = Math.cos(t) * r.s / 2, s = Math.sin(t) * r.s / 2, x = r.x + r.s / 2, y = r.y + r.s / 2;
        d = 'M' + n(x - c + s) + ' ' + n(y - s - c) + 'L' + n(x + c + s) + ' ' + n(y + s - c) + 'L' + n(x + c - s) + ' ' + n(y + s + c) + 'L' + n(x - c - s) + ' ' + n(y - s + c) + 'Z';
      } else d = 'M' + n(r.x) + ' ' + n(r.y) + 'h' + n(r.s) + 'v' + n(r.s) + 'h' + n(-r.s) + 'z';
      if (sorts.has(key)) sorts.get(key).push(d); else sorts.set(key, [d]);
    };
    f.ghosts.forEach(function (g) { g.forEach(add); }); f.rects.forEach(add);
    var i = 0;
    sorts.forEach(function (d, key) {
      var el = paths[i] || (paths[i] = group.appendChild(document.createElementNS(NS, 'path'))), at = key.indexOf('|'); i++;
      el.setAttribute('d', d.join('')); el.setAttribute('opacity', key.slice(0, at)); el.setAttribute('fill', key.slice(at + 1));
    });
    for (; i < paths.length; i++) paths[i].removeAttribute('d');
  }
  var halo = {};
  // [strength, size] and its colour; without one the pixels glow in their own
  function glow(g, colour) {
    if (!(g[0] > 0)) { ring.removeAttribute('filter'); return; }
    var id = colour ? 'glow-in' : 'glow-own', h = halo[id];
    if (!h) {
      var made = document.createElementNS(NS, 'g');
      made.innerHTML = P.glowFilter(id, 1, 1, 1, [size, size], colour, null, size);
      var el = defs.appendChild(made.firstChild), of = function (n) { return el.querySelector(n); };
      h = halo[id] = [of('feMorphology'), of('feGaussianBlur'), of('feFuncA'), of('feFlood')];
    }
    var n = P.glowNumbers(1, g[0], g[1]);
    h[0].setAttribute('radius', n.grow); h[1].setAttribute('stdDeviation', n.radius); h[2].setAttribute('slope', n.gain);
    if (h[3]) h[3].setAttribute('flood-color', colour);
    ring.setAttribute('filter', 'url(#' + id + ')');
  }
  function between(a, b, p) {   // two #rrggbb
    return !a || !b || a === b ? b || a : '#' + [1, 3, 5].map(function (i) {
      var x = parseInt(a.slice(i, i + 2), 16), y = parseInt(b.slice(i, i + 2), 16);
      return ('0' + Math.round(x + (y - x) * p).toString(16)).slice(-2);
    }).join('');
  }
  var home = getComputedStyle(body).color, plain = document.querySelector('.plain');
  // one step on the page, from `began` (by the clock now()) to its end; whoever comes late joins on the way
  function go(steps, i, looks, began, now) {
    var step = steps[i], was = steps[i - 1] || (ended ? steps[steps.length - 1] : null), f = frameOf(step, looks), m = looks[step.kind].motion, way = wayOf(f);
    var light = P.glowOf(f, m), dark = was ? P.glowOf(frameOf(was, looks), looks[was.kind].motion) : [0, light[1]];
    var lit = function (s, g) { var c = s && g[0] > 0 && looks[s.kind].motion.glowColor; return c ? css(c) : ''; };
    var ca = lit(was, dark), cb = lit(step, light), inks = [], still = calm && calm.matches;
    var a = sheet(was, looks, inks), b = sheet(step, looks, inks);
    var o = Object.assign({}, m, { duration: way, seed: i + 1, hold: 0, times: [{ glow: dark[0], glowSize: dark[1] }, { glow: light[0], glowSize: light[1] }] });
    if (f.style) o.style = f.style;
    if (f.ease) o.ease = f.ease;
    if (note) note.textContent = (step.word || '\u00b7') + '   poetry-' + step.kind + ' ' + (step.frame + 1);
    svg.dataset.word = ''; svg.dataset.kind = step.kind;
    if (m.clip) group.setAttribute('clip-path', 'url(#cut)'); else group.removeAttribute('clip-path');
    var seq = still || now() - began >= way ? null : P.sequence([a, b], o, false);
    return new Promise(function (ok) {
      (function tick() {
        var t = Math.max(0, now() - began);
        if (seq && t < way) { var pic = P.at(seq, t); glow(pic.glow, between(ca, cb, t / way)); draw(pic, inks); requestAnimationFrame(tick); return; }
        glow(light, cb); draw(P.at(P.sequence([b, b], { duration: 1 }, false), 0), inks);
        svg.dataset.word = step.word; svg.dataset.done = began;   // for whoever watches: this one stands
        ok();
      })();
    }).then(function () { return wait(Math.max(0, began + way + stayOf(f) - now())); });
  }
  var ended = false;   // a poem was here before: the first frame comes out of the last picture
  // a poem from `start` on: at every step the clock is asked, so a tab that slept is right again;
  // without a start every word gets its time, however late it is
  function show(name, poem, looks, start, now) {
    var steps = script(poem, looks);
    sized(looks['default'].size);
    svg.dataset.poem = name;
    if (plain) plain.textContent = [poem.title].concat((poem.stanzas || []).map(function (l) { return l.join('\n'); }), [poem.by ? 'poem written by: ' + poem.by : '', dateOf(name)].filter(Boolean).join('\n')).filter(Boolean).join('\n\n');
    return (function on(from) {
      var at = start, i = 0, t = now();
      if (!start) { i = from; at = t; }
      else while (i < steps.length && (i < from || t >= at + lengthOf([steps[i]], looks))) at += lengthOf([steps[i++]], looks);
      if (i >= steps.length) { ended = true; return Promise.resolve(); }
      return go(steps, i, looks, at, now).catch(function (e) { console.warn('poetry:', steps[i].word, e.message); return wait(1000); }).then(function () { return on(i + 1); });
    })(0);
  }
  var SAMPLE = { title: 'Sample', stanzas: [['It hums. All', 'night.'], ['Then', 'silence.']] };
  function dateOf(name) {   // a poem's name is the time it was published
    var m = /^(\d{4})(\d\d)(\d\d)-(\d\d)(\d\d)/.exec(name);
    return m ? Number(m[3]) + ' ' + ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'][m[2] - 1] + ' ' + m[1] + ', ' + m[4] + ':' + m[5] : '';
  }
  function poemOf(name) { return ask.has('sample') ? Promise.resolve(SAMPLE) : read(body.dataset.poems + encodeURIComponent(name) + '.json'); }

  // the broadcast; the server's clock counts, a visitor's may be wrong
  var off = 0, here = function () { return Date.now() + off; };
  function planned() {
    return fetch(body.dataset.poems + 'plan.json', { cache: 'no-cache' }).then(function (r) {
      if (!r.ok) throw new Error('plan.json: ' + r.status);
      var d = Date.parse(r.headers.get('date')) - Date.now();
      off = Math.abs(d) > 5000 ? d : 0;   // the header knows whole seconds only, and the way takes a moment
      return r.json();
    });
  }
  function broadcast(kept) {
    return planned().catch(function (e) { if (!kept) throw e; return kept; }).then(function (plan) {   // no net for a moment: the plan at hand goes on
      if (!plan.slots.length) {   // nothing on air yet: whoever waits sees the first poem without loading again
        if (plain) plain.textContent = '';
        return wait(5000).then(function () { return function () { return broadcast(plan); }; });
      }
      var on = locate(plan, here()), slot = plan.slots[on.i], end = on.start + slot.ms;
      return poemOf(slot.name).then(function (poem) { return show(slot.name, poem, plan.looks, on.start, here); }, function (e) { console.warn('poetry:', e.message); return wait(3000).then(function () { end = 0; }); })
        .then(function () { return wait(Math.max(0, end - here())); }).then(function () { return function () { return broadcast(plan); }; });
    });
  }

  // without a plan, and to look at the templates
  function templates() {
    var out = {};
    return Promise.all(KINDS.map(function (k) {
      return read(body.dataset.templates + 'poetry-' + k + '.json').then(function (r) { out[k] = r; }, function () { /* the default stands in */ });
    })).then(function () { return lookOf(out); });
  }
  function free(last, newest) {
    return Promise.all([read(body.dataset.poems + 'index.json'), templates()]).then(function (got) {
      var name = !last && ask.get('poem') || next(got[0], last, newest);
      if (!name) return wait(10000);
      return poemOf(name).then(function (poem) { return show(name, poem, got[1], 0, Date.now); })
        .catch(function (e) { console.warn('poetry:', e.message); return wait(3000); })
        .then(function () { last = name; newest = got[0][0]; });
    }, function (e) { console.warn('poetry:', e.message); return wait(10000); }).then(function () { return function () { return start(last, newest); }; });
  }
  function start(last, newest) {
    return note || ask.has('poem') ? free(last, newest) : broadcast(null).catch(function (e) { console.warn('poetry:', e.message); return free(last, newest); });
  }
  // round and round without one promise holding the next: the page runs for weeks
  (function on(turn) { turn().then(on); })(function () { return start('', ''); });
})(typeof self !== 'undefined' ? self : this);
