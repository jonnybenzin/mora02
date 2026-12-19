/* RUNS view — a persistent, live window on pipeline runs (independent of the chat).
 * Reads the run logs via script-runner (GET /pipeline/runs, /pipeline/run/{id}) and
 * renders each run as a step block-stack with per-step status + media previews.
 * Polls while a run is still active so progress updates live.
 * Every string a person sees here is English — house rule for the whole Pilot UI. */

var RUNS_API = (typeof LLM_API_BASE !== 'undefined') ? LLM_API_BASE : 'http://' + MORA02_HOST + ':8098/sr';
var _runsPoll = null;
var _runsLastCount = -1, _runsStable = 0;

function _runEsc(s){ return String(s == null ? '' : s).replace(/[&<>"]/g, function(c){ return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]; }); }

function _runsStopPoll(){ if (_runsPoll){ clearInterval(_runsPoll); _runsPoll = null; } }

async function initRuns(){
  _runsStopPoll();
  await _runsList();
}

async function _runsList(){
  _runsStopPoll();
  var el = document.getElementById('runs-list');
  if (!el) return;
  if (!el.innerHTML) el.innerHTML = '<div class="run-note">Loading runs…</div>';
  var runs;
  try { runs = ((await (await fetch(RUNS_API + '/pipeline/runs')).json()).runs) || []; }
  catch(e){ el.innerHTML = '<div class="run-err">Runs unreachable: ' + _runEsc(e.message) + '</div>'; return; }
  if (!runs.length){ el.innerHTML = '<div class="run-note">No runs yet. Start one with <code>/flow &lt;name&gt;</code>.</div>'; return; }
  el.innerHTML = runs.map(function(r){
    // The badge says what the log says (r.state), not what the mtime guessed.
    var badge = r.state === 'failed' ? '<span class="run-badge fail">failed</span>'
              : r.state === 'paused' ? '<span class="run-badge wait">waiting' + (r.waiting_gate ? ' · ' + _runEsc(r.waiting_gate.id) : '') + '</span>'
              : r.state === 'stale' ? '<span class="run-badge stale">stale</span>'
              : r.state === 'cancelled' ? '<span class="run-badge stale">cancelled</span>'   // stopped by hand: the muted look, no colour of its own
              : r.state === 'running' ? '<span class="run-badge live">running' + (r.current ? ' · ' + _runEsc(r.current.id) : '') + '</span>'
              : '<span class="run-badge done">done</span>';
    var count = (r.steps_total ? r.steps_done + '/' + r.steps_total : r.steps_done) + ' steps';
    var subj = (r.args && r.args.subject) ? ' · "' + _runEsc(r.args.subject) + '"' : '';
    // One recipe, many argument sets: the card says where in the batch this run sits.
    var batch = (r.batch && r.batch.id) ? ' · batch ' + _runEsc(String(r.batch.index)) + '/' + _runEsc(String(r.batch.size)) : '';
    var test = r.trigger === 'test' ? ' · test' : '';
    return '<div class="run-card" data-run="' + _runEsc(r.run_id) + '"><div class="run-card-h">' +
           '<span class="run-name">' + _runEsc(r.pipeline) + '</span>' + badge + '</div>' +
           '<div class="run-card-meta">' + count + ' · last ' + _runEsc(r.last_op || '—') + subj + batch + test + '</div>' +
           '<div class="run-card-meta" style="opacity:.65">' + _runEsc(r.run_id) + '</div></div>';
  }).join('');
}

async function _runsShow(runId, isPoll){
  var el = document.getElementById('runs-list');
  if (!el){ _runsStopPoll(); return; }
  var d;
  try { d = await (await fetch(RUNS_API + '/pipeline/run/' + encodeURIComponent(runId))).json(); }
  catch(e){ el.innerHTML = '<div class="run-err">' + _runEsc(e.message) + '</div>'; return; }
  var steps = d.steps || [];

  // liveness: stop polling once the step count has been stable for a few ticks
  if (isPoll){
    if (steps.length === _runsLastCount){ _runsStable++; } else { _runsStable = 0; }
    _runsLastCount = steps.length;
    var lastOk = steps.length && steps[steps.length - 1].status === 'ok';
    var lastFail = steps.length && steps[steps.length - 1].status === 'failed';
    if (_runsStable >= 3 && (lastFail || lastOk)) _runsStopPoll();
    // don't re-render if nothing changed (keeps media playback intact)
    if (steps.length === el.dataset.renderedCount * 1 && !lastFail) return;
  }

  var subj = (d.args && d.args.subject) ? ' · "' + _runEsc(d.args.subject) + '"' : '';
  var h = '<div class="run-back" data-run-back>← all runs</div>';
  h += '<div class="run-detail-title">' + _runEsc(d.pipeline || runId) + subj + '</div>';
  // The pipeline name repeats across runs — only the id says WHICH run this is.
  h += '<div class="run-card-meta" style="margin:-8px 0 14px;opacity:.7">Run id ' + _runEsc(runId) + '</div>';
  steps.forEach(function(s, i){
    // a step of a run someone stopped is over: no spinner that waits for it
    var icon = s.status === 'ok' ? '✅' : (s.status === 'failed' ? '❌' : (s.status === 'cancelled' ? '⏹' : '<span class="run-spin">⏳</span>'));
    if (i > 0) h += '<div class="run-conn"></div>';
    h += '<div class="run-block' + (s.status === 'failed' ? ' fail' : '') + '">';
    h += '<div class="run-block-h">' + icon + ' <span class="run-op">' + _runEsc(s.op) + '</span>' +
         '<span class="run-id">#' + _runEsc(s.step_id) + '</span>' +
         (s.out_type ? '<span class="run-badge type">' + _runEsc(s.out_type) + '</span>' : '') + '</div>';
    var body = '';
    if (s.status === 'failed' && s.error) body = '<div class="run-err-line">' + _runEsc(s.error) + '</div>';
    else if (s.url && s.out_type === 'image') body = '<img class="run-media" src="' + _runEsc(s.url) + '">';
    else if (s.url && s.out_type === 'video') body = '<video class="run-media" src="' + _runEsc(s.url) + '" controls preload="metadata"></video>';
    else if (s.url && s.out_type === 'audio') body = '<audio src="' + _runEsc(s.url) + '" controls style="width:100%;margin-top:8px"></audio>';
    else if (typeof s.out === 'string' && s.out && s.out.indexOf('asset://') !== 0) {
      // Long values are shortened for display — say so, with the real length,
      // otherwise a cut here looks like the step produced less than it did.
      var full = s.out, cut = full.length > 2000;
      body = '<div class="run-out-text">' + _runEsc(full.slice(0, 2000)) +
             (cut ? '</div><div class="run-card-meta" style="opacity:.7">… shortened here · ' +
                    full.length + ' characters in total</div>' : '</div>');
    }
    // The handler merges its "log" dict into the step record, so token counts and
    // the truncation flag sit flat on `s`. A cut-off completion must SAY so —
    // otherwise a story ending mid-sentence looks like the model gave up.
    if (s.truncated) {
      body += '<div class="run-err-line" style="color:#eb4">⚠ ' +
              _runEsc(s.hint || 'Output cut off at max_tokens.') + '</div>';
    }
    if (s.tokens_out) {
      body += '<div class="run-card-meta" style="opacity:.7">' +
              (s.tokens_in ? s.tokens_in + ' → ' : '') + s.tokens_out + ' tokens' +
              (s.model ? ' · ' + _runEsc(s.model) : '') + '</div>';
    } else if (s.model || s.flow || s.seed != null) {
      // Media steps (image/video/audio) log the checkpoint, the flow and the
      // seed the same way — without this line the view never said WHICH model
      // painted the picture, so a flow switch looked like nothing changed.
      var meta = [];
      if (s.model) meta.push(_runEsc(s.model));
      if (s.flow) meta.push('flow ' + _runEsc(s.flow));
      if (s.seed != null) meta.push('seed ' + _runEsc(s.seed));
      body += '<div class="run-card-meta" style="opacity:.7">' + meta.join(' · ') + '</div>';
    }
    if (body) h += '<div class="run-body">' + body + '</div>';
    h += '</div>';
  });
  el.innerHTML = h;
  el.dataset.renderedCount = steps.length;
  el.dataset.viewingRun = runId;

  // start polling for live progress (first open only)
  if (!isPoll){
    _runsStopPoll(); _runsLastCount = -1; _runsStable = 0;
    _runsPoll = setInterval(function(){
      if (el.dataset.viewingRun === runId && document.getElementById('runs-list') === el) _runsShow(runId, true);
      else _runsStopPoll();
    }, 3000);
  }
}

// delegated clicks for the runs page
document.addEventListener('click', function(e){
  var back = e.target.closest('[data-run-back]');
  if (back){ _runsStopPoll(); var el = document.getElementById('runs-list'); if (el){ el.dataset.viewingRun = ''; el.innerHTML = ''; } _runsList(); return; }
  var card = e.target.closest('[data-run]');
  if (card && document.getElementById('runs-list')){ _runsShow(card.getAttribute('data-run'), false); return; }
});
