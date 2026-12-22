/* pixel-qr.js - text to a QR code as a pixel picture. The pixel lab paints with it.
 *
 * The grid decides, not the text: sizeFor(cells) is the largest code that fits a grid,
 * room(size) how many bytes it holds (a plain letter is one, an umlaut two), and
 * rows(text, size) the code as rows of '#' (a dark module) and '.', like a frame of a
 * pixel record. Error correction is the lowest level (L), which leaves the most room for
 * text. Sizes 21 to 57 in steps of 4 (versions 1 to 10), text as UTF-8 bytes.
 *
 * With a stamp ({w, h, cells: [{x, y}]}, a logo) the picture stands in the middle with one
 * cell of air around it, over modules that are then wrong. The code is written at the
 * highest level (H), which holds less text and mends itself; the pattern is the one of the
 * eight the stamp hurts least, and rows() refuses when more is broken than can be mended.
 * wounds(text, size, stamp) says how much that is, 1 = all the code can mend.
 *
 * With `quiet` the room the text does not use stays empty: what stands behind the end of the
 * text is ignored by a reader, so those bytes are chosen to come out as no pixel (under the
 * stamp: as the stamp, which then breaks nothing there). The check bytes stay as they fall.
 * A short text leaves the middle empty: a stamp that breaks nothing there needs no level H,
 * and the code is written at level L, with fewer pixels.
 */
(function (root) {
  'use strict';
  // versions 1 to 10, per level: its number in the format word, check bytes per block, data bytes of each block
  var L = { id: 1, check: [7, 10, 15, 20, 26, 18, 20, 24, 30, 18],
    blocks: [[19], [34], [55], [80], [108], [68, 68], [78, 78], [97, 97], [116, 116], [68, 68, 69, 69]] };
  var H = { id: 2, check: [17, 28, 22, 16, 22, 28, 26, 26, 24, 28],
    blocks: [[9], [16], [13, 13], [9, 9, 9, 9], [11, 11, 12, 12], [15, 15, 15, 15], [13, 13, 13, 13, 14],
      [14, 14, 14, 14, 15, 15], [12, 12, 12, 12, 13, 13, 13, 13], [15, 15, 15, 15, 15, 15, 16, 16]] };
  // centres of the small squares
  var MARKS = [[], [6, 18], [6, 22], [6, 26], [6, 30], [6, 34], [6, 22, 38], [6, 24, 42], [6, 26, 46], [6, 28, 50]];
  var MIN = 21, MAX = 57;
  var MASKS = [
    function (x, y) { return (x + y) % 2 === 0; }, function (x, y) { return y % 2 === 0; },
    function (x) { return x % 3 === 0; }, function (x, y) { return (x + y) % 3 === 0; },
    function (x, y) { return ((x / 3 | 0) + (y / 2 | 0)) % 2 === 0; }, function (x, y) { return x * y % 2 + x * y % 3 === 0; },
    function (x, y) { return (x * y % 2 + x * y % 3) % 2 === 0; }, function (x, y) { return ((x + y) % 2 + x * y % 3) % 2 === 0; }];

  function version(size) { return (size - 17) / 4; }
  function sizeFor(cells) { return cells < MIN ? 0 : Math.min(MAX, 17 + 4 * Math.floor((cells - 17) / 4)); }
  function bytes(text) { return Array.from(new TextEncoder().encode(text)); }
  function dataBytes(v, level) { return level.blocks[v - 1].reduce(function (a, b) { return a + b; }, 0); }
  function room(size, stamp) { var v = version(size); return dataBytes(v, stamp ? H : L) - (v < 10 ? 2 : 3); }

  // Reed-Solomon check bytes over GF(256)
  var EXP = [], LOG = [];
  for (var i = 0, n = 1; i < 255; i++) { EXP[i] = n; LOG[n] = i; n <<= 1; if (n > 255) n ^= 0x11d; }
  function mul(a, b) { return a && b ? EXP[(LOG[a] + LOG[b]) % 255] : 0; }
  function check(data, count) {
    var gen = [1], k;
    for (k = 0; k < count; k++) {
      var next = gen.concat(0);
      gen.forEach(function (g, j) { next[j + 1] ^= mul(g, EXP[k]); });
      gen = next;
    }
    var rest = data.concat(new Array(count).fill(0));
    for (k = 0; k < data.length; k++) {
      var lead = rest[k];
      gen.forEach(function (g, j) { rest[k + j] ^= mul(g, lead); });
    }
    return rest.slice(data.length);
  }

  // the bytes in the order they are written, each with the number of its block
  function codewords(text, v, level, fill) {
    var raw = bytes(text), total = dataBytes(v, level), bits = [];
    var put = function (value, count) { while (count--) bits.push(value >> count & 1); };
    put(4, 4); put(raw.length, v < 10 ? 8 : 16);
    raw.forEach(function (b) { put(b, 8); });
    put(0, Math.min(4, total * 8 - bits.length));
    while (bits.length % 8) bits.push(0);
    var data = [];
    for (var i = 0; i < bits.length; i += 8) data.push(parseInt(bits.slice(i, i + 8).join(''), 2));
    var used = data.length;
    for (var pad = 0; data.length < total; pad++) data.push(fill ? fill[data.length] : pad % 2 ? 0x11 : 0xec);
    var from = 0, starts = [], blocks = level.blocks[v - 1].map(function (len) { var b = data.slice(from, from + len); starts.push(from); from += len; return b; });
    var checks = blocks.map(function (b) { return check(b, level.check[v - 1]); }), out = [];
    [blocks, checks].forEach(function (set, part) {   // the blocks take turns
      var longest = Math.max.apply(null, set.map(function (b) { return b.length; }));
      for (var k = 0; k < longest; k++) set.forEach(function (b, i) { if (k < b.length) out.push({ byte: b[k], block: i, spare: !part && starts[i] + k >= used ? starts[i] + k : -1 }); });
    });
    return out;
  }

  // the remainder of the format and version words
  function remainder(value, poly, length) {
    var r = value << length;
    for (var k = 31 - Math.clz32(r); r && k >= length; k = 31 - Math.clz32(r)) r ^= poly << (k - length);
    return r;
  }

  // the modules, and for each the place of its byte (undefined: a fixed part)
  function matrix(text, v, mask, level, wish, fill) {
    var size = 17 + 4 * v, m = [], fixed = [], place = [], x, y, k;
    for (y = 0; y < size; y++) { m.push(new Array(size).fill(0)); fixed.push(new Array(size).fill(false)); place.push(new Array(size)); }
    var set = function (x, y, on) { if (x >= 0 && y >= 0 && x < size && y < size) { m[y][x] = on ? 1 : 0; fixed[y][x] = true; } };
    for (k = 0; k < size; k++) { set(k, 6, k % 2 === 0); set(6, k, k % 2 === 0); }
    [[3, 3], [size - 4, 3], [3, size - 4]].forEach(function (c) {
      for (var dy = -4; dy <= 4; dy++) for (var dx = -4; dx <= 4; dx++) {
        var ring = Math.max(Math.abs(dx), Math.abs(dy)); set(c[0] + dx, c[1] + dy, ring !== 2 && ring !== 4);
      }
    });
    var marks = MARKS[v - 1], last = marks.length - 1;
    marks.forEach(function (cx, a) {
      marks.forEach(function (cy, b) {
        if ((a === 0 && b === 0) || (a === 0 && b === last) || (a === last && b === 0)) return;
        for (var dy = -2; dy <= 2; dy++) for (var dx = -2; dx <= 2; dx++) set(cx + dx, cy + dy, Math.max(Math.abs(dx), Math.abs(dy)) !== 1);
      });
    });
    var word = level.id << 3 | mask;
    word = (word << 10 | remainder(word, 0x537, 10)) ^ 0x5412;
    var bit = function (w, k) { return w >> k & 1; };
    for (k = 0; k < 6; k++) set(8, k, bit(word, k));
    set(8, 7, bit(word, 6)); set(8, 8, bit(word, 7)); set(7, 8, bit(word, 8));
    for (k = 9; k < 15; k++) set(14 - k, 8, bit(word, k));
    for (k = 0; k < 8; k++) set(size - 1 - k, 8, bit(word, k));
    for (k = 8; k < 15; k++) set(8, size - 15 + k, bit(word, k));
    set(8, size - 8, 1);
    if (v > 6) {
      var info = v << 12 | remainder(v, 0x1f25, 12);
      for (k = 0; k < 18; k++) { var a = size - 11 + k % 3, b = k / 3 | 0; set(a, b, bit(info, k)); set(b, a, bit(info, k)); }
    }
    // the data runs in columns of two, from the right, up and down
    var words = codewords(text, v, level, fill), at = 0, chosen = [], up = true;
    for (var right = size - 1; right > 0; right -= 2) {
      if (right === 6) right = 5;
      for (k = 0; k < size; k++) for (var side = 0; side < 2; side++) {
        x = right - side; y = up ? size - 1 - k : k;
        if (fixed[y][x]) continue;
        var on = at < words.length * 8 ? words[at >> 3].byte >> (7 - (at & 7)) & 1 : 0;
        if (at < words.length * 8) {
          place[y][x] = at >> 3;
          var spare = words[at >> 3].spare;
          if (wish && spare >= 0) chosen[spare] |= ((MASKS[mask](x, y) ? 1 : 0) ^ wish(x, y, size)) << (7 - (at & 7));
        }
        at++; m[y][x] = on ^ (MASKS[mask](x, y) ? 1 : 0);
      }
      up = !up;
    }
    if (wish && !fill) return matrix(text, v, mask, level, wish, chosen);   // now it is known which module every spare bit is
    return { m: m, place: place, words: words };
  }

  // put the stamp in; returns the share of what can be mended that it uses up, in the worst block
  function press(code, stamp, check) {
    var size = code.m.length, x0 = (size - stamp.w) >> 1, y0 = (size - stamp.h) >> 1, broken = {}, hurt = {}, worst = 0;
    for (var y = y0 - 1; y <= y0 + stamp.h; y++) for (var x = x0 - 1; x <= x0 + stamp.w; x++) {
      var on = stamp.cells.some(function (c) { return c.x === x - x0 && c.y === y - y0; }) ? 1 : 0;
      if (code.m[y][x] !== on && code.place[y][x] !== undefined) broken[code.place[y][x]] = true;
      code.m[y][x] = on;
    }
    Object.keys(broken).forEach(function (at) {
      var b = code.words[at].block;
      hurt[b] = (hurt[b] || 0) + 1; worst = Math.max(worst, hurt[b] / (check >> 1));
    });
    return worst;
  }

  // how hard a pattern is to read: long runs, blocks, look-alikes of the corner squares, imbalance
  function penalty(m) {
    var size = m.length, score = 0, dark = 0, x, y;
    var turned = m.map(function (_, i) { return m.map(function (row) { return row[i]; }); });
    [m, turned].forEach(function (lines) {
      lines.forEach(function (line) {
        var s = line.join('');
        (s.match(/0{5,}|1{5,}/g) || []).forEach(function (run) { score += run.length - 2; });
        for (var i = 0; i + 11 <= size; i++) { var part = s.substr(i, 11); if (part === '10111010000' || part === '00001011101') score += 40; }
      });
    });
    for (y = 0; y < size; y++) for (x = 0; x < size; x++) {
      dark += m[y][x];
      if (x && y && m[y][x] === m[y - 1][x] && m[y][x] === m[y][x - 1] && m[y][x] === m[y - 1][x - 1]) score += 3;
    }
    return score + 10 * Math.floor(Math.abs(dark * 20 - size * size * 10) / (size * size));
  }

  function best(text, size, mask, stamp, quiet, level) {
    if (stamp && quiet && !level) {
      var light = best(text, size, mask, stamp, quiet, L);
      if (!light.wounds) return light;
    }
    var v = version(size);
    level = level || (stamp ? H : L);
    if (!L.blocks[v - 1]) throw new Error('no QR code of ' + size + ' x ' + size);
    if (bytes(text).length > room(size, stamp)) throw new Error('too long: ' + size + ' x ' + size + ' holds ' + room(size, stamp));
    var pick = null, wish = quiet && function (x, y) {
      return stamp && stamp.cells.some(function (c) { return c.x === x - ((size - stamp.w) >> 1) && c.y === y - ((size - stamp.h) >> 1); }) ? 1 : 0;
    };
    (mask === undefined ? [0, 1, 2, 3, 4, 5, 6, 7] : [mask]).forEach(function (k) {
      var code = matrix(text, v, k, level, wish), wounds = stamp ? press(code, stamp, level.check[v - 1]) : 0, p = penalty(code.m);
      if (!pick || wounds < pick.wounds || (wounds === pick.wounds && p < pick.p)) pick = { m: code.m, wounds: wounds, p: p };
    });
    return pick;
  }
  function wounds(text, size, stamp, quiet) { return best(text, size, undefined, stamp, quiet).wounds; }
  function rows(text, size, mask, stamp, quiet) {
    var pick = best(text, size, mask, stamp, quiet);
    if (pick.wounds > 1) throw new Error('the picture in the middle breaks more of a ' + size + ' x ' + size + ' code than it can mend');
    return pick.m.map(function (row) { return row.map(function (on) { return on ? '#' : '.'; }).join(''); });
  }

  var api = { MIN: MIN, MAX: MAX, sizeFor: sizeFor, room: room, length: function (t) { return bytes(t).length; }, rows: rows, wounds: wounds, plain: function (t, size, mask) { return matrix(t, version(size), mask, H).m; } };
  if (typeof module !== 'undefined' && module.exports) module.exports = api; else root.PixelQr = api;
})(typeof self !== 'undefined' ? self : this);
