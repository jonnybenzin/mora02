/* pixel-poet.js - a language model writes a short poem and directs how its pixels move.
 *
 * One file for both who ask it: the Pixel Studio (the button beside the text field) and
 * scripts/pixel-series.js (a new issue of a series every hour, under Node). It holds
 *   STEPS     what may be set, in steps with a name: what the model is told about each and
 *             what each means for the motor. The one source - the instructions, the check
 *             of the answer and the numbers are all made from it, so they cannot disagree.
 *   ask()     the two parts of the system prompt (the series' voice, which its owner
 *             changes now and then, and the directions made here) and the question
 *   read()    the answer, checked: what is wrong with it, in words the model can act on
 *   motion()  steps to the numbers of a pixel record; the seed picks within a step, so two
 *             calm poems do not move alike, and the same seed gives the same film again
 *   write()   asks, checks, asks again with what was wrong; `call(system, prompt)` is the
 *             caller's way to its model
 *   record()  the lines as QR codes or words, one frame each: a record like those in pixel/
 * No model is named here, and nothing leaves the machine through this file. */
(function (root, make) {
  if (typeof module === 'object' && module.exports) module.exports = make();
  else root.PixelPoet = make();
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  // name of the step: [what the model reads, {key of the motor: value, [from, to] or {any: [...]}}]
  var STEPS = {
    tempo: { is: 'how fast the picture changes and how long it stands', steps: {
      still: ['almost nothing moves, very long pauses: night, waiting, patience', { duration: [2200, 3000], hold: [6500, 8000] }],
      calm: ['slow, easy breathing: rest, tenderness', { duration: [1400, 2000], hold: [5000, 6500] }],
      steady: ['an even working pace: counting, duty, routine', { duration: [800, 1200], hold: [4000, 5000] }],
      quick: ['brisk: wit, curiosity, a sudden thought', { duration: [420, 650], hold: [3200, 4000] }],
      frantic: ['flashes past: alarm, overload, panic', { duration: [160, 300], hold: [2600, 3200] }] } },
    order: { is: 'whether the pixels move as one or each for itself', steps: {
      together: ['all at the same moment: decisions, commands, certainty', { stagger: [0, 0.1] }],
      loose: ['one after the other, like a murmur', { stagger: [0.35, 0.55] }],
      scattered: ['each at its own time: dust, forgetting, noise', { stagger: [0.75, 0.9] }] } },
    depth: { is: 'how far the pixels leave the picture into the room', steps: {
      flat: ['they stay on the surface: paper, lists, dryness', { zDepth: 0, depthFade: 0, focal: 24 }],
      shallow: ['they lift off a little', { zDepth: [1, 2], depthFade: [0.3, 0.5], focal: [24, 40] }],
      deep: ['they come from far away: memory, distance', { zDepth: [4, 6], depthFade: [0.5, 0.75], focal: [16, 24] }],
      abyss: ['they fall out of a black hole: fear, being switched off, awe', { zDepth: [9, 12], depthFade: [0.8, 1], focal: [10, 14] }] } },
    unrest: { is: 'turning, flickering and trails on the way', steps: {
      none: ['a clean, quiet way', { turn: 0, alphaVar: 0, blur: 0 }],
      some: ['a little life', { turn: [0.2, 0.5], alphaVar: [0.2, 0.5], blur: { any: [0, 1] } }],
      wild: ['turning, flickering, long trails: storm, fault, excitement', { turn: [0.8, 1], alphaVar: [0.7, 1], blur: { any: [3, 4, 5] } }] } },
    travel: { is: 'how one line becomes the next', steps: {
      morph: ['every pixel finds a new place: change, thinking', { style: 'morph' }],
      slide: ['the line is pushed away by the next: a queue, passing time, traffic', { style: { any: ['slide-left', 'slide-right', 'slide-up', 'slide-down'] } }],
      zoom: ['the picture comes closer or goes away: attention, leaving', { style: { any: ['zoom-in', 'zoom-out'] } }] } },
    glow: { is: 'light around the pixels', steps: {
      off: ['none', { glow: 0, glowSize: 0.5 }],
      faint: ['a standby light', { glow: [0.2, 0.35], glowSize: [0.4, 0.6] }],
      strong: ['overheated, radiant', { glow: [0.65, 0.9], glowSize: [0.6, 0.9] }] } },
    mix: { is: 'a second colour that some pixels take on their way', steps: {
      none: ['no colour: sober', { palette: [], colorVar: 0 }],
      blue: ['cold, night, water', { palette: ['--color-blue-90'], colorVar: [0.25, 0.5] }],
      green: ['working, growing, all is well', { palette: ['--color-green-90'], colorVar: [0.25, 0.5] }],
      orange: ['warmth, dusk, a warning', { palette: ['--color-orange-90'], colorVar: [0.25, 0.5] }],
      red: ['heat, error, anger', { palette: ['--color-red-90'], colorVar: [0.25, 0.5] }],
      pink: ['play, joy, being cheeky', { palette: ['--color-pink-90'], colorVar: [0.25, 0.5] }],
      purple: ['dusk, strangeness, memory', { palette: ['--color-purple-90'], colorVar: [0.25, 0.5] }] } },
  };
  var NAMES = Object.keys(STEPS);
  var ROUND = { duration: 10, hold: 50, stagger: 0.05, zDepth: 0.5, depthFade: 0.05, focal: 1, turn: 0.05, alphaVar: 0.05, glow: 0.05, glowSize: 0.05, colorVar: 0.05 };   // the sliders' own steps
  var STAND = { qr: 2500, word: 700 };   // ms a line stands at least: a code has to be found by a camera, a word to be read
  var WORD_HOLD = 0.3;                   // a word is read faster than a code is scanned

  function length(text) { return typeof TextEncoder === 'undefined' ? text.length : new TextEncoder().encode(text).length; }   // bytes, as a QR code counts
  function norm(line) { return String(line).toLowerCase().replace(/[^\p{L}\p{N}]+/gu, ' ').trim(); }
  function describe(m) { return NAMES.map(function (n) { return n + ' ' + m[n]; }).join(', '); }

  /* What is on offer this time. The steps of the last poems are taken off the list and the
   * rest is shuffled. Showing a small model its last poems and asking for something else does
   * the opposite: it copied them, and 16 of 16 poems moved alike; a list of used up words
   * made it use exactly those (both measured 2026-12-23). So nothing old is in the prompt:
   * the angle brings the new, and read() turns down a line that was there before. */
  function offer(o) {
    var dice = o.P.rng(o.P.seedOf('offer ' + o.seed)), out = {};
    NAMES.forEach(function (n) {
      var all = Object.keys(STEPS[n].steps), gone = [];
      (o.recent || []).forEach(function (p) { var s = p.steps && p.steps[n]; if (s && gone.indexOf(s) < 0 && gone.length < Math.floor(all.length / 2)) gone.push(s); });
      out[n] = dice.shuffle(all.filter(function (s) { return gone.indexOf(s) < 0; }));
    });
    return out;
  }
  function directions(series, room, on) {
    var said = ['You also direct how the poem moves. It is shown line by line as a picture made of square pixels; between two lines the pixels travel. Choose one word for each setting so that the movement says the same as the poem:'];
    NAMES.forEach(function (n) {
      said.push('', '"' + n + '" - ' + STEPS[n].is + ':');
      on[n].forEach(function (s) { said.push('  ' + s + ': ' + STEPS[n].steps[s][0]); });
    });
    said.push('', 'Be bold: a frantic poem may be frantic, a still one still. Do not settle in the middle.', '',
      'The poem has ' + series.lines[0] + ' to ' + series.lines[1] + ' lines. Every line has at most ' + room + ' characters, spaces included: that is about ' + Math.max(2, Math.floor(room / 5.5)) + ' short words. Only plain letters and simple punctuation.',
      '', 'Answer with this JSON and nothing else. First the poem, then in "why" one short sentence about its mood, then the settings that follow from it:',
      '{"lines": ["...", "..."], "why": "...", "motion": {' + NAMES.map(function (n) { return '"' + n + '": "..."'; }).join(', ') + '}}');
    return said.join('\n');
  }
  // o: {voice, series, room, seed, P, recent: [{lines, steps}] the newest first, angle}
  function ask(o) {
    return {
      system: o.voice.trim() + '\n\n' + directions(o.series, o.room, offer(o)),
      prompt: o.angle ? 'Write a poem about this, and stay with it: ' + o.angle + '.' : 'Write a new poem.',
    };
  }

  /* A line that is too long is broken between two words, into parts of about the same length:
   * a model cannot count letters (half of all poems failed on it), and a poem may break its
   * lines. null: a single word is longer than a line. */
  function broken(line, room) {
    if (length(line) <= room) return [line];
    var words = line.split(' '), limit, parts, best = null;
    if (words.some(function (w) { return length(w) > room; })) return null;
    for (limit = room; limit > 3; limit--) {
      parts = ['']; words.forEach(function (w) { var last = parts.length - 1, longer = (parts[last] + ' ' + w).trim(); if (length(longer) <= limit) parts[last] = longer; else parts.push(w); });
      if (best && parts.length > best.length || words.some(function (w) { return length(w) > limit; })) break;
      best = parts;
    }
    return best;
  }

  // {poem} or {wrong: [...]}. A setting that was not on offer is the series' own; lines have to be right.
  function read(answer, o) {
    var from = answer.indexOf('{'), to = answer.lastIndexOf('}'), d;
    try { d = JSON.parse(answer.slice(from, to + 1)); } catch (e) { return { wrong: ['the answer was not valid JSON'] }; }
    if (!d || !Array.isArray(d.lines)) return { wrong: ['"lines" was missing'] };
    var lines = d.lines.map(function (l) { return String(l).normalize('NFC').replace(/[\u2018\u2019]/g, "'").replace(/[\u201c\u201d]/g, '"').replace(/[\u2013\u2014]/g, '-').replace(/\u2026/g, '...').replace(/\s+/g, ' ').trim(); }).filter(Boolean);
    var wrong = [], least = o.series.lines[0], most = o.series.lines[1], known = {}, seen = {};
    (o.recent || []).forEach(function (p) { (p.said || p.lines).forEach(function (l) { known[norm(l)] = true; }); });
    lines.forEach(function (l) {
      if (known[norm(l)]) wrong.push('"' + l + '" was in one of your last poems');
      if (seen[norm(l)]) wrong.push('"' + l + '" is there twice');
      seen[norm(l)] = true;
    });
    var said = lines;
    lines = [].concat.apply([], lines.map(function (l) {
      var parts = broken(l, o.room);
      if (!parts) wrong.push('"' + l + '" has a word of more than ' + o.room + ' characters');
      return parts || [];
    }));
    if (lines.length < least) wrong.push('it had only ' + lines.length + ' lines, it needs ' + least);
    if (lines.length > most) wrong.push('it was too long, write at most ' + most + ' lines of three or four short words');
    if (wrong.length) return { wrong: wrong };
    var steps = {}, on = offer(o), given = d.motion && typeof d.motion === 'object' ? d.motion : {};
    NAMES.forEach(function (n) { var s = String(given[n] || '').toLowerCase().trim(); steps[n] = on[n].indexOf(s) >= 0 ? s : on[n].indexOf(o.series.motion[n]) >= 0 ? o.series.motion[n] : on[n][0]; });
    return { poem: { lines: lines, said: said, why: String(d.why || '').replace(/\s+/g, ' ').trim().slice(0, 200), steps: steps } };
  }

  // P: PixelMotion, for its random numbers
  function motion(steps, seed, form, P) {
    var dice = P.rng(P.seedOf(seed)), out = { appearFade: 1, snap: false, seed: seed };
    NAMES.forEach(function (n) {
      var set = STEPS[n].steps[steps[n]][1];
      Object.keys(set).forEach(function (k) {
        var v = set[k];
        if (v && v.any) v = dice.pick(v.any);
        else if (Array.isArray(v) && typeof v[0] === 'number') { var by = ROUND[k] || 0.01; v = Number((Math.round(dice.range(v[0], v[1]) / by) * by).toFixed(4)); }
        out[k] = Array.isArray(v) ? v.slice() : v;
      });
    });
    if (form === 'word') out.hold = Math.round(out.hold * WORD_HOLD / 50) * 50;
    out.hold = Math.max(out.hold, STAND[form] || 0);
    return out;
  }

  // o: as in ask(), and tries; call(system, prompt) -> the model's answer
  async function write(o, call) {
    var q = ask(o), more = '', wrong = [];
    for (var n = 1; n <= (o.tries || 8); n++) {
      var got = read(await call(q.system, q.prompt + more), o);
      if (got.poem) return Object.assign(got.poem, { angle: o.angle || '', tries: n });
      wrong = got.wrong;
      more = '\n\nYour last answer could not be used: ' + wrong.join('; ') + '. Write another one.';
    }
    throw new Error('no usable poem after ' + (o.tries || 8) + ' answers: ' + wrong.join('; '));
  }

  // the room of a line: what the codes of this series hold, or a word's width
  function room(series, Q, stamp) { return series.form === 'word' ? 12 : Q.room(series.size, series.logo ? stamp : undefined); }

  // o: {name, series, poem, seed, P, Q, stamp}
  function record(o) {
    var s = o.series, sheets = [];
    if (s.form === 'word') {
      sheets = o.poem.lines.map(function (l) { return o.P.sheetFromText(l); });
      var w = Math.max.apply(null, sheets.map(function (h) { return h.w; })), h = Math.max.apply(null, sheets.map(function (x) { return x.h; }));
      sheets = sheets.map(function (sh) {
        var rows = Array.from({ length: h }, function () { return new Array(w).fill('.'); }), dx = Math.floor((w - sh.w) / 2), dy = Math.floor((h - sh.h) / 2);
        sh.cells.forEach(function (c) { rows[c.y + dy][c.x + dx] = '#'; });
        return rows.map(function (r) { return r.join(''); });
      });
    } else sheets = o.poem.lines.map(function (l) { return o.Q.rows(l, s.size, undefined, s.logo ? o.stamp : undefined, s.minPixels); });
    return { name: o.name, grid: { W: sheets[0][0].length, H: sheets[0].length }, cell: 8,
      frames: o.poem.lines.map(function (l, i) { return { name: l.slice(0, 16), rows: sheets[i] }; }),
      motion: motion(o.poem.steps, o.seed, s.form, o.P), play: s.play || 'loop' };
  }

  return { STEPS: STEPS, ask: ask, read: read, motion: motion, write: write, room: room, record: record, describe: describe };
});
