/* pixel-player.js - plays the pixel animations of pixel/<name>.json on the page.
 *
 * An animation is painted in the pixel lab (pixel-lab.html) and kept as data: a grid,
 * the pictures (frames) and how the pixels travel between them. The maths is the
 * motor's (js/pixel-motion.js, fetched when the first animation is needed); this file
 * only puts animations on elements and draws what the motor returns - the same that
 * the lab's stage draws, so what is painted there is what runs here.
 *
 * Where an animation runs:
 *   <span data-pix="loader"></span>      the element names it
 *   an icon of the same name             <svg class="ico"><use href="icons/icons.svg#loader"/></svg>
 *                                        is played by the animation `loader`: the name is
 *                                        the identity. This is how the drawing says which
 *                                        animation stands where - the icon is placed (and
 *                                        swapped for another) in Penpot like any icon, its
 *                                        drawing is the picture at rest, and the compiler
 *                                        needs to know nothing about animations
 *   pixel/index.json "use"               a selector names it, for a part the compiler
 *                                        writes without knowing animations yet
 *                                        ({".static-loader": "loader"}): a stand-in
 *                                        until the drawing can say which one stands where.
 *                                        The entry may say more than the name:
 *                                          {"name": "logo",
 *                                           "place": {".ico-logo-large": "large", ".ico-logo-small": "small"},
 *                                           "when": {"closest": ".sidebar", "class": "sidebar--collapsed",
 *                                                    "on": "small", "off": "large"}}
 *                                        place  the animation stands where a child of the element
 *                                               stood: the named frame's pixels lie on the child that
 *                                               shows when the page loads (a selector alone: the
 *                                               whole grid lies on it)
 *                                        when   it shows frame `on` while the named ancestor
 *                                               carries the class and `off` while it does not,
 *                                               and travels when that changes
 * The element gives the room (its box) and the ink (its colour): the picture is as large
 * as fits in whole pixels and stands in the middle; an animation with inks of its own
 * (a port: two colours a pixel) uses those. Anything the element held is hidden while
 * the animation is on it (class has-pix) and comes back when it is taken off.
 *
 * The data (pixel/<name>.json):
 *   {"name", "grid": {"W", "H"},
 *    "frames": [{"name", "rows": ["..#..", ...]}],   '.' nothing, '#' a pixel in the ink,
 *                                                    0-9a-z a pixel in inks[that place]
 *                                                    a frame may add its own times in ms, else the motion's hold:
 *                                                    "duration" the way to it (a state: and back out), "hold" how
 *                                                    long it stands (in a film; a state stands as long as it lasts),
 *                                                    "ease" "inout" | "linear": the way to it starts and stops softly or not,
 *                                                    "style": how the pixels travel to it (STYLES in pixel-motion.js)
 *                                                    "glow", "glowSize": how this picture glows, else the motion's; it
 *                                                    belongs to the picture, not to the way, so the one at rest has it too
 *                                                    "loop": true on a state: it keeps moving while it lasts (below)
 *                                                    "ink" "--color-...": the whole frame in this colour, whatever the
 *                                                    place gives; the pixels blend from one frame's colour to the next
 *    "inks":   ["--ink-primary", ...],               custom properties or colours, optional;
 *                                                    currentColor: the colour of the place
 *    "motion": {...},                                the motor's parameters (pixel-motion.js DEFAULTS, plus glow, glowSize and
 *                                                    glowColor); a colour in there may be a custom property too.
 *                                                    "clip": true  a pixel is seen inside the grid only, its glow
 *                                                    beyond it as well; without it pixels may fly out of the picture
 *    "cell":   4, "fit": "cell",                     a pixel is exactly `cell` px, whatever the room (a logo
 *                                                    drawn on a 4 px grid); without `fit` the room decides
 *    "play":   "loop" | "once" | "random" | "still"}
 *        loop    frame 1 -> 2 -> ... -> 1, for ever      once   to the last frame, then rest
 *        random  the frames in a shuffled order, seeded  still  at rest; a state or go() moves it
 *
 * States: a frame may be called like a state of the part the icon stands in, and a `still`
 * animation shows it while that state is there (they are named in the pixel studio):
 *   rest   nothing going on; without a frame of that name, the first that is no state
 *   hover  the mouse is on the nearest control around the icon; over after a click until it
 *          comes back, as the sheet's hover is (base.js, is-settled). `active`, `open` go first
 *   active the control is held down
 *   open   the nearest control around the icon says aria-expanded="true" (expander, pulldown)
 *          or aria-current (the menu's entry of the page one is on): chosen, as long as it lasts.
 *          Such an icon draws its own open picture, so the sheet's turn of the icon is off
 *   matching, not-matching, joined, not-joined, fan   a port's: the page says them with go()
 * A state travels to its picture and stands there. With `loop` and two or more frames of the
 * state's name it goes on through these, round and round, until it is over; the picture at
 * rest takes no part in it. A frame's `hold` is how long it stands on the way round.
 *
 * window.pixelPlayer
 *   mount(el, name)     put the animation on the element (again: replaces what ran)
 *   unmount(el)         take it off
 *   go(el, frame)       travel from the picture that shows to another one, by name or index
 *                       (a port joins, a logo folds); resolves when it has arrived
 *   show(el, frame)     the same without the travel
 *   load(name)          the data, fetched once
 *   scan(root)          mount what is named under root (done on load and when nodes come)
 * Who has asked the system for less motion sees every animation at rest; states change without the travel.
 */
(function () {
  'use strict';
  if (window.pixelPlayer) return;
  var NS = 'http://www.w3.org/2000/svg';
  var here = (document.currentScript && document.currentScript.src) || '';
  var UI = here ? here.replace(/js\/pixel-player\.js.*$/, '') : '';   // the ui folder, whatever page this runs on
  var motor = null, index = null, files = {}, live = new Map(), uid = 0;
  var CONTROL = '[aria-expanded], button, a, summary, [role="button"]';   // the nearest of these is what the icon belongs to
  var calm = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)');

  function getMotor() {
    if (window.PixelMotion) return Promise.resolve(window.PixelMotion);
    motor = motor || new Promise(function (ok, no) {
      var s = document.createElement('script');
      s.src = UI + 'js/pixel-motion.js';
      s.onload = function () { ok(window.PixelMotion); };
      s.onerror = function () { no(new Error('pixel-motion.js did not load')); };
      document.head.appendChild(s);
    });
    return motor;
  }
  function getIndex() {
    index = index || fetch(UI + 'pixel/index.json', { cache: 'no-store' })
      .then(function (r) { return r.ok ? r.json() : {}; }).catch(function () { return {}; });
    return index;
  }
  function load(name) {
    if (typeof name === 'object' && name) return Promise.resolve(name);   // the data itself (the lab plays what is not saved yet)
    files[name] = files[name] || fetch(UI + 'pixel/' + encodeURIComponent(name) + '.json', { cache: 'no-store' })
      .then(function (r) { if (!r.ok) throw new Error('pixel/' + name + '.json: HTTP ' + r.status); return r.json(); });
    return files[name];
  }

  // a frame's rows as the motor's sheet: every pixel with the place of its ink
  function sheetOf(P, data, frame, own) {   // own: the place of the frame's own ink, for all its pixels
    var cells = [];
    (frame.rows || []).forEach(function (row, y) {
      for (var x = 0; x < row.length; x++) {
        var ch = row[x];
        if (ch === '.' || ch === ' ') continue;
        cells.push([x, y, own || (ch === '#' ? 0 : parseInt(ch, 36) || 0)]);
      }
    });
    return P.sheetFromCells(data.grid.W, data.grid.H, cells, frame.name || 'frame');
  }
  function colour(c) { return c && c.indexOf('--') === 0 ? 'var(' + c + ')' : c; }   // a custom property or a colour as it is
  function timeOf(f) { return { duration: f.duration, hold: f.hold, ease: f.ease, style: f.style, glow: f.glow, glowSize: f.glowSize }; }   // what a frame says for itself, for the motor
  function frameAt(data, which) {
    if (typeof which === 'number') return Math.max(0, Math.min(data.frames.length - 1, which));
    for (var i = 0; i < data.frames.length; i++) if (data.frames[i].name === which) return i;
    return -1;
  }

  /* One animation on one element. */
  function Run(el, data, P, how) {
    var self = this;
    this.el = el; this.data = data; this.P = P; this.how = how || {};
    // every colour a pixel can have: the record's inks, or the colour of the place, then the frames' own
    var table = this.table = data.inks && data.inks.length ? data.inks.map(colour) : ['currentColor'];
    this.sheets = data.frames.map(function (f) { return sheetOf(P, data, f, f.ink ? table.push(colour(f.ink)) - 1 : 0); });
    this.inks = table.length;   // what comes after these is made on the way (midway)
    this.motion = Object.assign({}, data.motion || {}, { gridW: data.grid.W, gridH: data.grid.H });
    this.shown = 0; this.seq = null; this.raf = 0; this.t0 = 0; this.rects = []; this.done = null;
    this.svg = document.createElementNS(NS, 'svg');
    this.svg.setAttribute('class', 'pix');
    this.svg.setAttribute('aria-hidden', 'true');
    this.svg.setAttribute('viewBox', '0 0 ' + data.grid.W + ' ' + data.grid.H);
    this.svg.style.cssText = 'display:block;flex:none;overflow:visible;margin:auto';
    this.group = document.createElementNS(NS, 'g');
    // every picture may glow in its own way; the filter has the room of the largest and gets its numbers from glowAs()
    this.glows = data.frames.map(function (f) { return P.glowOf(f, self.motion); });
    var most = function (k) { return Math.max.apply(null, self.glows.map(function (g) { return g[k]; })); };
    if (most(0)) {
      var id = 'pix-glow-' + (++uid), defs = document.createElementNS(NS, 'defs');
      defs.innerHTML = P.glowFilter(id, 1, most(0), most(1), [data.grid.W, data.grid.H], colour(this.motion.glowColor), null, P.flight([data.grid.W, data.grid.H], this.motion));
      this.svg.appendChild(defs);
      this.halo = { on: this.group, url: 'url(#' + id + ')', grow: defs.querySelector('feMorphology'), blur: defs.querySelector('feGaussianBlur'), gain: defs.querySelector('feFuncA') };
    }
    this.svg.appendChild(this.group);
    if (this.motion.clip) {   // cut at the grid, inside the glow: the pixels end there, their halo does not
      var cut = 'pix-clip-' + (++uid), inner = document.createElementNS(NS, 'g'), room = document.createElementNS(NS, 'defs');
      room.innerHTML = '<clipPath id="' + cut + '"><rect width="' + data.grid.W + '" height="' + data.grid.H + '"/></clipPath>';
      this.svg.insertBefore(room, this.group);
      inner.setAttribute('clip-path', 'url(#' + cut + ')');
      this.group.appendChild(inner); this.group = inner;
    }
    // where a child stood: measured while it still shows, the first that has a size
    var spot = null;
    if (this.how.place) {
      var home = el.getBoundingClientRect(), places = typeof this.how.place === 'string' ? {} : this.how.place, me = this;
      if (typeof this.how.place === 'string') places[this.how.place] = null;
      var px = Number(data.cell) || 4;
      Object.keys(places).some(function (sel) {
        return Array.prototype.some.call(el.querySelectorAll(sel), function (c) {
          var b = c.getBoundingClientRect();
          if (!b.width) return false;
          // the frame's own corner inside the grid: its pixels, not the grid, lie on the child
          var sh = me.sheets[Math.max(0, frameAt(data, places[sel]))], fx = 0, fy = 0;
          if (places[sel] != null && sh && sh.cells.length) {
            fx = Math.min.apply(null, sh.cells.map(function (k) { return k.x; }));
            fy = Math.min.apply(null, sh.cells.map(function (k) { return k.y; }));
          }
          // whole pixels of the screen: a picture on half a pixel is a blurred picture
          spot = { x: Math.round(b.left - home.left - el.clientLeft - fx * px), y: Math.round(b.top - home.top - el.clientTop - fy * px) };
          return true;
        });
      });
    }
    // The ink is the one of what stood here: an icon is coloured by a rule of its own
    // (`.x > .ico-m { color }`), not by its place, and the place alone may say another
    // colour - the animations came out black on a dark page (user 2026-12-21). The custom
    // property stays a property where the rule names one, so a theme still reaches it.
    if (!data.inks || !data.inks.length || data.inks.indexOf('currentColor') >= 0) {
      var was = el.querySelector('svg.ico, .ico');
      if (was) this.svg.style.color = getComputedStyle(was).color;
    }
    el.classList.add('has-pix');
    el.appendChild(this.svg);
    if (spot) {
      if (getComputedStyle(el).position === 'static') el.style.position = 'relative';
      var ink = this.svg.style.color;
      this.svg.style.cssText = 'display:block;overflow:visible;position:absolute;left:' + spot.x + 'px;top:' + spot.y + 'px;margin:0';
      if (ink) this.svg.style.color = ink;
    }
    // the room may change (a panel opens, a window is dragged): the picture follows in whole pixels
    this.sizes = 'ResizeObserver' in window ? new ResizeObserver(function () { self.fit(); }) : null;
    if (this.sizes) this.sizes.observe(el);
    // out of sight nothing is drawn: a loader in a folded step costs nothing
    this.sight = 'IntersectionObserver' in window ? new IntersectionObserver(function (seen) {
      self.seen = seen[seen.length - 1].isIntersecting;
      if (self.seen && self.seq && !self.raf) self.tick();
    }) : null;
    this.seen = true;
    if (this.sight) this.sight.observe(el);
    this.fit();
    // a state of the page decides which picture shows: the class of an ancestor
    var when = this.how.when, host = when && el.closest(when.closest);
    if (host) {
      var frameNow = function () { return host.classList.contains(when['class']) ? when.on : when.off; };
      this.rest(Math.max(0, frameAt(data, frameNow())));
      this.states = new MutationObserver(function () { self.go(frameNow(), false); });
      this.states.observe(host, { attributes: true, attributeFilter: ['class'] });
    } else {
      this.begin();
      this.follow();
    }
  }
  // the states of the control the icon stands in; the record's frames say which ones it knows
  Run.prototype.follow = function () {
    var open = frameAt(this.data, 'open'), hover = frameAt(this.data, 'hover'), active = frameAt(this.data, 'active');
    if ((this.data.play || 'loop') !== 'still' || (open < 0 && hover < 0 && active < 0)) return;
    if (open >= 0) this.el.style.transform = 'none';
    var control = this.el.closest(CONTROL), self = this, hot = false, held = false;
    if (!control) return;
    var now = function () {
      if (open >= 0 && (control.getAttribute('aria-expanded') === 'true' || chosen(control))) return open;
      var on = !control.disabled && control.getAttribute('aria-disabled') !== 'true';
      if (active >= 0 && held && on) return active;
      return hover >= 0 && hot && on ? hover : self.home();
    };
    var name = function (i) { return self.data.frames[i].name; };
    var update = function () {
      var to = now();
      if (to === self.shown || (to === hover && name(self.shown) === 'hover')) return;   // on its round, whichever picture of it shows
      self.go(to === hover ? self.first(hover) : to, false);
    };
    this.rest(now()); this.swing(this.shown);
    this.ears = new AbortController();
    var on = function (what, fn) { control.addEventListener(what, fn, { signal: self.ears.signal }); };
    if (active >= 0) {
      on('pointerdown', function (e) { if (e.button > 0) return; held = true; update(); });
      ['pointerup', 'pointercancel', 'pointerleave'].forEach(function (what) { on(what, function () { if (held) { held = false; setTimeout(function () { if (self.el.classList.contains('has-pix')) update(); }, 0); } }); });
    }
    if (hover >= 0) {
      on('pointerenter', function (e) { hot = e.pointerType !== 'touch'; update(); });
      on('pointerleave', function () { hot = false; update(); });
      // looked at after the click is done: whether it opened something is known only then
      on('click', function () { hot = false; setTimeout(function () { if (self.el.classList.contains('has-pix')) update(); }, 0); });
    }
    this.states = new MutationObserver(update);
    this.states.observe(control, { attributes: true, attributeFilter: ['aria-expanded', 'aria-current'] });
  };
  // at rest: the frame of that name, else the first that is no state - as in Penpot and the sprite (pixel_icon.py)
  Run.prototype.home = function () {
    var rest = frameAt(this.data, 'rest'), i = 0, frames = this.data.frames;
    if (rest >= 0) return rest;
    while (i < frames.length && this.P.STATES.indexOf(frames[i].name) > 0) i++;
    return i < frames.length ? i : 0;
  };
  // Where a round that is entered goes first. Its first picture is often the one at rest, painted
  // again so that the round comes back to it: the way there and its hold showed nothing for up
  // to 1.3 s (user 2026-12-28). The first picture that looks different is where it starts.
  Run.prototype.first = function (i) {
    var frames = this.data.frames, rest = frames[this.home()];
    if (calm && calm.matches || !frames[i].loop) return i;
    var looks = function (f) { return (f.ink || '') + f.rows.join('/'); };
    for (var k = i; k < frames.length; k++) if (frames[k].name === frames[i].name && looks(frames[k]) !== looks(rest)) return k;
    return i;
  };
  Run.prototype.fit = function () {
    var box = this.el.getBoundingClientRect(), W = this.data.grid.W, H = this.data.grid.H;
    var cs = getComputedStyle(this.el);
    var w = box.width - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight);
    var h = box.height - parseFloat(cs.paddingTop) - parseFloat(cs.paddingBottom);
    if (this.svg.parentNode === this.el && this.svg.offsetHeight && !h) h = 0;
    // a room without a height of its own (an inline span) takes the picture's: the width decides
    // the browser's zoom makes a room of 76 px measure 75.99: a hair short still counts as the whole pixel
    var cell = Math.floor(Math.min(w / W, h > 1 ? h / H : w / W) + 0.02);
    if (this.data.fit === 'cell' || !(cell >= 1)) cell = Number(this.data.cell) || 4;   // a fixed pixel, or no room yet: the size it was painted for
    this.svg.setAttribute('width', W * cell);
    this.svg.setAttribute('height', H * cell);
  };
  Run.prototype.pool = function (n) {
    while (this.rects.length < n) { var r = document.createElementNS(NS, 'rect'); this.group.appendChild(r); this.rects.push(r); }
    for (var i = n; i < this.rects.length; i++) this.rects[i].setAttribute('opacity', 0);
  };
  Run.prototype.ink = function (c) { return this.table[c] || this.table[0]; };
  Run.prototype.fill = function (r) {   // on its way from one ink to another a pixel is a blend of both
    if (r.c0 === r.c1 || !(r.p > 0) || !(r.p < 1)) return this.ink(r.c);
    return 'color-mix(in srgb, ' + this.ink(r.c1) + ' ' + (r.p * 100).toFixed(1) + '%, ' + this.ink(r.c0) + ')';
  };
  Run.prototype.draw = function (f) {
    var i = 0, self = this;
    this.svg.removeAttribute('shape-rendering');   // a pixel on its way may stand between two of the screen's
    this.glowAs(f.glow);
    this.pool(f.ghosts.reduce(function (s, g) { return s + g.length; }, 0) + f.rects.length);
    f.ghosts.concat([f.rects]).forEach(function (layer) {
      layer.forEach(function (r) {
        var el = self.rects[i++]; if (!el) return;
        if (!(r.a > 0) || !(r.s > 0)) { el.setAttribute('opacity', 0); return; }
        el.setAttribute('x', r.x); el.setAttribute('y', r.y);
        el.setAttribute('width', r.s); el.setAttribute('height', r.s);
        el.setAttribute('opacity', r.a);
        el.setAttribute('fill', colour(r.color) || self.fill(r));
        if (r.r) el.setAttribute('transform', 'rotate(' + r.r + ' ' + (r.x + r.s / 2) + ' ' + (r.y + r.s / 2) + ')');
        else el.removeAttribute('transform');
      });
    });
  };
  Run.prototype.glowAs = function (g) {   // [strength, size]; without light there is no filter, the pixels stay sharp
    this.glowing = g;
    var h = this.halo, key = g.join(); if (!h || h.is === key) return;
    h.is = key;
    if (!(g[0] > 0)) { h.on.removeAttribute('filter'); return; }
    var n = this.P.glowNumbers(1, g[0], g[1]);
    h.grow.setAttribute('radius', n.grow); h.blur.setAttribute('stdDeviation', n.radius); h.gain.setAttribute('slope', n.gain);
    h.on.setAttribute('filter', h.url);
  };
  // one picture at rest: its pixels as they are, no motor needed
  Run.prototype.rest = function (i) {
    var sh = this.sheets[i] || this.sheets[0], self = this;
    this.stop(); this.shown = i; this.glowAs(this.glows[i] || this.glows[0]);
    this.svg.setAttribute('shape-rendering', 'crispEdges');   // standing side by side they show no seam, also where the browser zooms
    this.pool(sh.cells.length);
    sh.cells.forEach(function (c, k) {
      var el = self.rects[k];
      el.setAttribute('x', c.x); el.setAttribute('y', c.y); el.setAttribute('width', 1); el.setAttribute('height', 1);
      el.setAttribute('opacity', 1); el.setAttribute('fill', self.ink(c.c || 0)); el.removeAttribute('transform');
    });
  };
  Run.prototype.stop = function () { cancelAnimationFrame(this.raf); this.raf = 0; this.seq = null; this.swings = false; };
  // arrived in a state that loops: round and round until go() leads out of it
  Run.prototype.swing = function (i) {
    var frames = this.data.frames, name = frames[i].name, self = this, round = [];
    if (calm && calm.matches) return;
    for (var k = 0; k < frames.length; k++) { var j = (i + k) % frames.length; if (frames[j].name === name) round.push(j); }
    if (!round.some(function (j) { return frames[j].loop; })) return;
    if (round.length < 2) return;   // one picture has nowhere to go: it stands
    var times = round.map(function (j) { return timeOf(frames[j]); });
    var seq = this.P.sequence(round.map(function (j) { return self.sheets[j]; }), Object.assign({}, this.motion, { times: times }), true);
    this.run(seq, i);
    this.swings = true;
    this.t0 -= seq.total - seq.plans[seq.plans.length - 1].opts.hold;   // it has just arrived: this picture's hold comes first
  };
  Run.prototype.tick = function () {
    var self = this;
    var step = function (now) {
      self.raf = 0;
      if (!self.seq) return;
      var ms = self.back ? self.t0 - now : now - self.t0;
      self.draw(self.P.at(self.seq, Math.max(0, ms)));
      if (!self.seq.loop && (self.back ? ms <= 0 : ms >= self.seq.total)) {   // arrived: the last picture, exactly
        var end = self.endAt, done = self.done;
        self.done = null;
        self.rest(end); self.swing(end);
        if (done) done();
        return;
      }
      if (self.seen && self.el.isConnected) self.raf = requestAnimationFrame(step);
    };
    this.raf = requestAnimationFrame(step);
  };
  Run.prototype.run = function (seq, endAt) {
    this.stop(); this.seq = seq; this.endAt = endAt; this.from = -1; this.back = false; this.t0 = performance.now(); this.tick();
  };
  Run.prototype.begin = function () {
    var play = this.data.play || 'loop', n = this.sheets.length;
    if (n < 2 || play === 'still' || (calm && calm.matches)) { this.rest(this.home()); return; }
    var film = Object.assign({}, this.motion, { times: this.data.frames.map(timeOf) });
    if (play === 'random') this.run(this.P.randomLoop(this.sheets, film, Math.max(4, n)), 0);
    else this.run(this.P.sequence(this.sheets, film, play !== 'once'), n - 1);
  };
  Run.prototype.go = function (which, still) {
    var to = frameAt(this.data, which), self = this;
    if (to < 0) return Promise.reject(new Error('no frame ' + which + ' in ' + this.data.name));
    if (!still && to === this.shown && this.swings) return Promise.resolve();   // it is there, and moving
    if (still || to === this.shown || (calm && calm.matches)) { this.rest(to); return Promise.resolve(); }
    return new Promise(function (ok) {
      if (self.done) self.done();   // a travel that is cut short has ended for whoever waited
      self.done = ok;
      var from = self.shown, moving = self.seq && (!self.seq.loop || self.swings);
      self.shown = to;
      if (moving && to === self.from) {   // back to where it came from: the same way, from where it is
        var now = performance.now(), way = Math.max(0, Math.min(self.back ? self.t0 - now : now - self.t0, self.seq.opts.duration));
        self.back = !self.back; self.t0 = self.back ? now + way : now - way;
        self.from = from; self.endAt = to;
        return;
      }
      var ms = self.P.travelMs(self.data.frames[from], self.data.frames[to], self.motion.duration);
      var ease = self.P.travelEase(self.data.frames[from], self.data.frames[to], self.motion.ease || 'inout');
      var style = self.P.travelStyle(self.data.frames[from], self.data.frames[to], self.motion.style);
      // the glow goes from what shows now to the picture's; the rest is said for the whole way above
      var light = function (g) { return { glow: g[0], glowSize: g[1] }; }, times = [light(moving && self.glowing || self.glows[from]), light(self.glows[to])];
      self.run(self.P.sequence([moving ? self.midway() : self.sheets[from], self.sheets[to]], Object.assign({}, self.motion, { duration: ms, ease: ease, style: style, times: times }), false), to);
      self.from = moving ? -1 : from;
    });
  };
  // cut short on the way to a third picture: the pixels where they are now, on the grid
  Run.prototype.midway = function () {
    var now = performance.now(), taken = {}, W = this.data.grid.W, H = this.data.grid.H, cells = [];
    var f = this.P.at(this.seq, Math.max(0, this.back ? this.t0 - now : now - this.t0)), self = this, seen = [], first = this.inks;
    var ghosts = f.ghosts.reduce(function (n, g) { return n + g.length; }, 0);
    // a blended colour is kept as it shows, so nothing jumps when the way changes
    var held = function (r, i) {
      if (r.c < first && (r.c0 === r.c1 || !(r.p > 0) || !(r.p < 1))) return r.c;
      var el = self.rects[ghosts + i], c = el ? getComputedStyle(el).fill : self.ink(r.c);
      if (seen.indexOf(c) < 0) seen.push(c);
      return first + seen.indexOf(c);
    };
    f.rects.forEach(function (r, i) {
      var x = Math.round(r.x + r.s / 2 - 0.5), y = Math.round(r.y + r.s / 2 - 0.5);
      if (!(r.a > 0.5) || x < 0 || y < 0 || x >= W || y >= H || taken[x + ',' + y]) return;
      taken[x + ',' + y] = true; cells.push([x, y, held(r, i)]);
    });
    this.table = this.table.slice(0, first).concat(seen);
    return cells.length ? this.P.sheetFromCells(W, H, cells, 'midway') : this.sheets[this.shown];
  };
  Run.prototype.end = function () {
    this.stop();
    if (this.sizes) this.sizes.disconnect();
    if (this.sight) this.sight.disconnect();
    if (this.states) this.states.disconnect();
    if (this.ears) this.ears.abort();
    this.el.style.transform = '';
    if (this.svg.parentNode) this.svg.parentNode.removeChild(this.svg);
    this.el.classList.remove('has-pix');
  };

  function mount(el, name, how) {
    return Promise.all([getMotor(), load(name)]).then(function (got) {
      unmount(el);
      var data = got[1];
      if (!data || !data.grid || !data.frames || !data.frames.length) throw new Error('pixel/' + name + ': no frames');
      dropEarly(el);
      var run = new Run(el, data, got[0], how);
      live.set(el, run);
      if (how && how.when && el.closest('.sidebar')) {
        var looks = {}, fresh = {};
        ['on', 'off'].forEach(function (k) { var i = Math.max(0, frameAt(data, how.when[k])); (i === run.shown ? looks : fresh)[data.name + '+' + k] = i; });
        keepEarly(run, looks, fresh);
      }
      el.dataset.pixOn = data.name || String(name);
      return run;
    }).catch(function (err) { console.warn('pixel:', err.message); return null; });
  }
  function unmount(el) {
    var run = live.get(el);
    if (run) { run.end(); live.delete(el); delete el.dataset.pixOn; }
  }
  function withRun(el, fn) {
    var run = live.get(el);
    if (run) return fn(run);
    return el.dataset.pix ? mount(el, el.dataset.pix).then(function (r) { return r ? fn(r) : null; }) : Promise.resolve(null);
  }

  /* An icon that has an animation of its name: a span takes the icon's place, with the
   * icon's own classes, so every rule that sizes and colours the icon (`.x > .ico-loader`)
   * holds for the animation as well; the icon itself is kept, out of sight. */
  function iconName(svg) {
    var use = svg.querySelector('use');
    var href = use && (use.getAttribute('href') || use.getAttribute('xlink:href')) || '';
    return href.indexOf('#') >= 0 ? href.slice(href.indexOf('#') + 1) : '';
  }
  function takeIcon(svg, name) {
    if (svg.dataset.pixTaken || svg.classList.contains('pix')) return;
    svg.dataset.pixTaken = name;
    // the icon stands until its picture can be drawn: taken away before, its place was empty for a frame
    Promise.all([getMotor(), load(name)]).then(function () { if (svg.parentNode) swapIcon(svg, name); })
      .catch(function (err) { console.warn('pixel:', err.message); });
  }
  /* The next page shows the pictures of the frame around it (menu, logo, icons at the right)
   * from its first paint on, not the icon and then the picture: what was drawn is kept in the
   * browser, base.js puts it there. A picture that has a second look on another page - the
   * menu's entry chosen, the logo folded - is drawn in both, or the first visit there flickers. */
  var EARLY = 'pix-early';
  function chosen(control) { var c = control && control.getAttribute('aria-current'); return !!c && c !== 'false'; }
  function keepEarly(run, looks, fresh) {   // {key: frame}; fresh: only where nothing is kept yet, its place is not the one measured here
    try {
      var all = JSON.parse(localStorage.getItem(EARLY) || '{}'), was = run.shown;
      Object.keys(fresh || {}).forEach(function (key) { if (!all[key]) looks[key] = fresh[key]; });
      Object.keys(looks).forEach(function (key) {
        run.rest(looks[key]);
        all[key] = run.svg.outerHTML.replace(/pix-(glow|clip)-\d+/g, 'pix-early-$1-' + key.replace(/\W/g, '_'));
      });
      run.rest(was); run.swing(was);
      localStorage.setItem(EARLY, JSON.stringify(all));
    } catch (e) { /* no room or no storage: the icon shows first, as on a first visit */ }
  }
  function dropEarly(place) {   // what base.js put there, and the drawn icon back: it is measured
    var early = place.querySelector(':scope > .' + EARLY); if (!early) return;
    early.remove(); Array.prototype.forEach.call(place.children, function (c) { if (c.style.display === 'none') c.style.display = ''; });
  }
  function swapIcon(svg, name) {
    var early = svg.previousElementSibling;
    if (early && early.classList.contains(EARLY)) { early.remove(); svg.style.display = ''; }
    var box = svg.getBoundingClientRect(), span = document.createElement('span');
    span.setAttribute('class', svg.getAttribute('class') || '');
    span.classList.add('pix-icon');
    span.setAttribute('aria-hidden', 'true');
    // what the icon says about itself in the markup goes along: its style, and a size given as attributes
    if (svg.getAttribute('style')) span.setAttribute('style', svg.getAttribute('style'));
    if (svg.hasAttribute('width') && box.width) { span.style.width = box.width + 'px'; span.style.height = box.height + 'px'; }
    span.dataset.pix = name;
    svg.style.display = 'none';
    svg.parentNode.insertBefore(span, svg);
    mount(span, name).then(function (run) {
      if (!run || run.data.play !== 'still' || !svg.closest('.sidebar, .iconsright')) return;
      var looks = {}, open = frameAt(run.data, 'open');
      looks[name] = run.home();
      if (open >= 0) looks[name + '+chosen'] = open;
      keepEarly(run, looks);
    });
  }

  // what is named on the page: by the element itself, by an icon's name, or by a selector of the index
  function scan(root) {
    root = root && root.querySelectorAll ? root : document;
    var named = Array.prototype.slice.call(root.querySelectorAll('[data-pix]'));
    if (root.matches && root.matches('[data-pix]')) named.push(root);
    named.forEach(function (el) { if (!live.has(el) && el.dataset.pix !== el.dataset.pixOn) mount(el, el.dataset.pix); });
    return getIndex().then(function (ix) {
      var names = ix.animations || [], use = ix.use || {};
      // The entry is a stand-in: where the drawing puts an icon that has an animation of its own
      // (another loader swapped in, in Penpot), that one plays, in the same room
      var drawn = function (el, entry) { var svg = !entry.place && el.querySelector('svg.ico'), n = svg ? iconName(svg) : ''; return names.indexOf(n) >= 0 ? n : ''; };
      var rooms = Object.keys(use).filter(function (sel) { return typeof use[sel] === 'string'; }).join(',');
      if (names.length) {
        var icons = Array.prototype.slice.call(root.querySelectorAll('svg.ico'));
        if (root.matches && root.matches('svg.ico')) icons.push(root);
        icons.forEach(function (svg) { var n = iconName(svg); if (n && names.indexOf(n) >= 0 && !(rooms && svg.closest(rooms))) takeIcon(svg, n); });
      }
      Object.keys(use).forEach(function (sel) {
        var hits = Array.prototype.slice.call(root.querySelectorAll(sel));
        if (root.matches && root.matches(sel)) hits.push(root);
        var entry = typeof use[sel] === 'string' ? { name: use[sel] } : use[sel];
        hits.forEach(function (el) { if (!el.dataset.pix && !live.has(el)) { var name = drawn(el, entry) || entry.name; el.dataset.pix = name; mount(el, name, entry); } });
      });
    });
  }

  window.pixelPlayer = {
    mount: mount, unmount: unmount, load: load, scan: scan, index: getIndex,
    go: function (el, frame) { return withRun(el, function (r) { return r.go(frame, false); }); },
    show: function (el, frame) { return withRun(el, function (r) { return r.go(frame, true); }); },
    forget: function (name) { if (name) delete files[name]; else { files = {}; index = null; } }   // the lab saved something: read it anew
  };

  // What an element held gives way while an animation is on it. Said here, with the
  // script that puts it there, so a page needs no sheet of its own for it.
  var css = document.createElement('style');
  css.textContent = '.has-pix > :not(.pix) { display: none !important; } .has-pix { display: inline-flex; align-items: center; justify-content: center; } .pix-icon { box-sizing: border-box; align-content: center; }';
  document.head.appendChild(css);

  function start() {
    getMotor().catch(function () { /* said where it is needed */ });   // beside the index and the records, not after them
    scan(document);
    // an icon at the right may be called NAME-pix in the header of the panel it opens: there before the first click
    getIndex().then(function (ix) {
      Array.prototype.forEach.call(document.querySelectorAll('.iconsright .trigger[aria-label]'), function (t) {
        var name = t.getAttribute('aria-label') + '-pix';
        if ((ix.animations || []).indexOf(name) >= 0) load(name).catch(function () { /* said when it is shown */ });
      });
    });
    // parts come later too: a step that starts to run, a card the chat adds
    new MutationObserver(function (list) {
      list.forEach(function (m) {
        Array.prototype.forEach.call(m.addedNodes, function (n) { if (n.nodeType === 1 && !n.classList.contains('pix')) scan(n); });
      });
    }).observe(document.body, { childList: true, subtree: true });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
})();
