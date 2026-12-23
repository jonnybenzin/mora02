#!/usr/bin/env node
/* A new issue of a pixel series: the local LLM writes a poem and directs its movement, it
 * becomes a pixel animation, the series shows it from then on.
 *
 *   node scripts/pixel-series.js                       a new issue of machine-poems
 *   node scripts/pixel-series.js NAME --dry            write and show one, keep nothing
 *   node scripts/pixel-series.js NAME --dry --seed N   ... another angle and another offer
 *   node scripts/pixel-series.js NAME --again ISSUE    make a kept issue the shown one again;
 *                                                      its animation is made anew from text and seed
 *
 * A series is a folder apps/pilot/ui/series/<name>/: series.json (form, lines, angles, what
 * holds when the model gives nonsense) and voice.md (the system prompt's first part; edit it
 * whenever the poems get stale). An issue is named <name>-YYMMDD-HHMM and kept for good in
 * output/_default/pixel-series/<name>/<YYYY-MM>/, with its text, steps, seed, model and the
 * fingerprint of the voice it was written in (voices/<fingerprint>.md). The animation
 * pixel/<name>.json is always the newest issue: whoever shows the series names only that.
 *
 * Runs on the host, every hour by mora02-pixel-series.timer. Standard library of Node only.
 * The model is asked through script-runner's step llm.complete, so it is always the local one.
 * Exit 0 also when no model answers (the hour is left out, the last issue stays); 1 when it
 * answered and nothing usable came of it, so a broken series shows up as a failed unit. */
'use strict';
const fs = require('fs'), path = require('path'), crypto = require('crypto');
const ROOT = path.resolve(__dirname, '..'), UI = path.join(ROOT, 'apps/pilot/ui');
const P = require(path.join(UI, 'js/pixel-motion.js')), Q = require(path.join(UI, 'js/pixel-qr.js')), Poet = require(path.join(UI, 'js/pixel-poet.js'));
const STEP = (process.env.STEP_RUNNER_URL || 'http://127.0.0.1:8096').replace(/\/$/, '') + '/pipeline/step/llm.complete';
const KEEP = process.env.PIXEL_SERIES_DIR || path.join(ROOT, 'output/_default/pixel-series');
const PIXEL = process.env.PIXEL_DIR || path.join(UI, 'pixel');

const args = process.argv.slice(2), dry = args.includes('--dry');
const flag = (name) => { const i = args.indexOf(name); return i < 0 ? '' : args[i + 1] || ''; };
const name = args[0] && !args[0].startsWith('--') ? args[0] : 'machine-poems';
if (!/^[a-z0-9][a-z0-9-]{0,40}$/.test(name)) { console.error(`not a series name: ${name}`); process.exit(2); }
const home = path.join(UI, 'series', name), kept = path.join(KEEP, name);

function put(file, text) {   // whole or not at all: a page may read it at any moment
  const own = (f) => {   // the timer runs as root: what it makes belongs to whoever owns the folder around it
    if (process.getuid() !== 0) return;
    const home = fs.statSync(path.dirname(f)); fs.chownSync(f, home.uid, home.gid);
  };
  const folder = (d) => { if (!fs.existsSync(d)) { folder(path.dirname(d)); fs.mkdirSync(d); fs.chmodSync(d, 0o775); own(d); } };
  folder(path.dirname(file));
  const tmp = `${file}.${process.pid}.tmp`;
  fs.writeFileSync(tmp, text); fs.chmodSync(tmp, 0o664); own(tmp); fs.renameSync(tmp, file);
}
const json = (d) => JSON.stringify(d, null, 1) + '\n';
const read = (file) => JSON.parse(fs.readFileSync(file, 'utf8'));
function issues() {   // file paths, the newest first: the name carries the time
  if (!fs.existsSync(kept)) return [];
  return fs.readdirSync(kept).filter((d) => /^\d{4}-\d{2}$/.test(d)).sort().reverse()
    .flatMap((d) => fs.readdirSync(path.join(kept, d)).filter((f) => f.endsWith('.json')).sort().reverse().map((f) => path.join(kept, d, f)));
}
function show(record) {   // the series' own name now means this issue
  put(path.join(PIXEL, `${name}.json`), json({ ...record, name, issue: record.name }));
  const file = path.join(PIXEL, 'index.json'), index = fs.existsSync(file) ? read(file) : { animations: [], use: {} };
  if (!index.animations.includes(name)) { index.animations = [...index.animations, name].sort(); put(file, json(index)); }
}
let model = '';
async function call(system, prompt, temperature) {
  let r;
  try {
    r = await fetch(`${STEP}?${new URLSearchParams({ system, temperature: String(temperature) })}`, { method: 'POST', body: prompt, signal: AbortSignal.timeout(180000) });
  } catch (e) { throw Object.assign(new Error(`the local LLM cannot be reached (${e.cause ? e.cause.code || e.cause.message : e.message})`), { away: true }); }
  const d = await r.json().catch(() => ({}));
  if (!r.ok || !d.ok) throw Object.assign(new Error(`the local LLM did not answer: ${JSON.stringify(d.detail || d.error || r.status).slice(0, 200)}`), { away: true });
  model = path.basename(String((d.log || {}).model || ''));
  return d.out;
}

async function main() {
  const series = read(path.join(home, 'series.json')), voice = fs.readFileSync(path.join(home, 'voice.md'), 'utf8');
  const stamp = P.sheetFromSvg(fs.readFileSync(path.join(UI, 'icons/icons.svg'), 'utf8'), { symbol: 'logo-small' });
  const again = flag('--again');
  if (again) {
    const file = issues().find((f) => path.basename(f, '.json') === again);
    if (!file) throw new Error(`no issue ${again} in ${kept}`);
    const old = read(file), { poem, series: was } = old;
    const made = Poet.record({ name: old.name, series: was, poem, seed: poem.seed, P, Q, stamp });
    // the kept numbers win over today's table: an issue looks as it did
    if (!dry) show({ ...made, motion: old.motion, poem });
    console.log(`${again}: ${JSON.stringify(made.frames) === JSON.stringify(old.frames) && JSON.stringify(made.motion) === JSON.stringify(old.motion) ? 'made again, the same' : 'made again; the table or the logo changed since, its kept movement is used'}`);
    return;
  }
  const recent = issues().slice(0, series.remember || 8).map((f) => read(f).poem).filter(Boolean);
  const now = new Date(), two = (n) => String(n).padStart(2, '0');
  const time = `${two(now.getFullYear() % 100)}${two(now.getMonth() + 1)}${two(now.getDate())}-${two(now.getHours())}${two(now.getMinutes())}`;
  const seed = Number(flag('--seed')) || P.seedOf(`${name}-${time}`) % 10000 + 1, issue = `${name}-${time}`;
  const left = (series.angles || []).filter((a) => !recent.some((p) => p.angle === a));
  const angle = left.length ? P.rng(seed).pick(left) : '';
  const poem = await Poet.write({ voice, series, room: Poet.room(series, Q, stamp), recent, angle, seed, P }, (s, p) => call(s, p, series.temperature));
  const mark = crypto.createHash('sha256').update(voice).digest('hex').slice(0, 8);
  Object.assign(poem, { seed, model, voice: mark, at: now.toISOString() });
  const { angles, ...recipe } = series;
  const record = { ...Poet.record({ name: issue, series, poem, seed, P, Q, stamp }), poem, series: recipe };
  if (!dry) {
    if (!fs.existsSync(path.join(kept, 'voices', `${mark}.md`))) put(path.join(kept, 'voices', `${mark}.md`), voice);
    put(path.join(kept, `${now.getFullYear()}-${two(now.getMonth() + 1)}`, `${issue}.json`), json(record));
    show(record);
  }
  console.log(`${issue}${dry ? ' (not kept)' : ''}  [${angle}]  ${model}, answer ${poem.tries}\n${poem.lines.map((l) => '  ' + l).join('\n')}\n  ${Poet.describe(poem.steps)}\n  ${poem.why}`);
}
main().catch((e) => { console.error(`${name}: ${e.message}${e.away ? '; this hour is left out, the last issue stays' : ''}`); process.exitCode = e.away ? 0 : 1; });
