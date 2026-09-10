// UPLOAD page - the door for material a human brings in.
//
// Two targets. SKETCH drops one or more images into the uploads store
// (POST /upload/source on Pilot), where `source.file store=uploads
// pick=latest` finds the newest one - the first step of the sketch
// workflow. STYLE PACK sends images to the existing style-pack door
// (POST /api/styles/upload?name=...), the folder the IPAdapter reads.
//
// Built for a thumb on the iPad over the VPN: one big tap target, no
// drag required, the recent tiles confirm the file really landed.

var UPLOAD_API = (typeof API_BASE !== 'undefined') ? API_BASE : 'http://' + MORA02_HOST + ':8098';
var UPLOAD_IMG_BASE = 'http://' + MORA02_HOST + ':8092';

function initUpload() {
  var target = document.getElementById('upload-target');
  var styleRow = document.getElementById('upload-style-row');
  var input = document.getElementById('upload-file');
  var drop = document.getElementById('upload-drop');
  if (!target || !input || !drop) return;

  target.addEventListener('change', function () {
    styleRow.hidden = target.value !== 'style';
  });
  input.addEventListener('change', function () {
    if (input.files && input.files.length) uploadSend(Array.from(input.files));
    input.value = '';
  });
  drop.addEventListener('dragover', function (e) { e.preventDefault(); drop.style.borderColor = 'var(--ac,#4a9eff)'; });
  drop.addEventListener('dragleave', function () { drop.style.borderColor = 'var(--bd)'; });
  drop.addEventListener('drop', function (e) {
    e.preventDefault();
    drop.style.borderColor = 'var(--bd)';
    if (e.dataTransfer && e.dataTransfer.files.length) uploadSend(Array.from(e.dataTransfer.files));
  });

  uploadLoadRecent();
}

function uploadSetStatus(text, isError) {
  var el = document.getElementById('upload-status');
  if (!el) return;
  el.textContent = text;
  el.style.color = isError ? 'var(--err,#ff6b6b)' : 'var(--tx-muted)';
}

async function uploadSend(files) {
  var target = document.getElementById('upload-target').value;
  if (target === 'style') {
    var pack = (document.getElementById('upload-style-name').value || '').trim();
    if (!pack) { uploadSetStatus('pack name required', true); return; }
    var fd = new FormData();
    files.forEach(function (f) { fd.append('files', f, f.name); });
    uploadSetStatus('uploading ' + files.length + ' file(s) to pack "' + pack + '"...');
    try {
      var r = await fetch(UPLOAD_API + '/api/styles/upload?name=' + encodeURIComponent(pack), { method: 'POST', body: fd });
      var j = await r.json();
      if (!r.ok) { uploadSetStatus(j.error || ('upload failed (' + r.status + ')'), true); return; }
      uploadSetStatus('pack "' + pack + '": ' + (j.image_count || files.length) + ' image(s) saved');
    } catch (e) {
      uploadSetStatus('upload failed: ' + e.message, true);
    }
    return;
  }
  // sketches go one by one, so a refused file names itself
  var done = 0;
  for (var i = 0; i < files.length; i++) {
    var f = files[i];
    uploadSetStatus('uploading ' + f.name + ' (' + (i + 1) + '/' + files.length + ')...');
    var body = new FormData();
    body.append('file', f, f.name);
    try {
      var res = await fetch(UPLOAD_API + '/upload/source', { method: 'POST', body: body });
      var out = await res.json();
      if (!res.ok || !out.success) { uploadSetStatus(f.name + ': ' + (out.error || res.status), true); continue; }
      done++;
    } catch (err) {
      uploadSetStatus(f.name + ': ' + err.message, true);
    }
  }
  if (done) uploadSetStatus(done + ' file(s) in the uploads store');
  uploadLoadRecent();
}

async function uploadLoadRecent() {
  var grid = document.getElementById('upload-recent');
  if (!grid) return;
  try {
    var r = await fetch(UPLOAD_API + '/upload/source/recent?limit=8');
    var j = await r.json();
    if (!j.mounted) {
      grid.innerHTML = '<div style="font-family:var(--font);font-size:11px;color:var(--tx-muted)">uploads store not mounted in the Pilot container</div>';
      return;
    }
    if (!j.files.length) {
      grid.innerHTML = '<div style="font-family:var(--font);font-size:11px;color:var(--tx-muted)">nothing yet</div>';
      return;
    }
    grid.innerHTML = j.files.map(function (f) {
      var when = f.modified ? f.modified.replace('T', ' ').slice(0, 16) : '';
      var kb = Math.round((f.bytes || 0) / 1024);
      var full = UPLOAD_IMG_BASE + f.url;
      return '<div style="position:relative;font-family:var(--font);font-size:10px;color:var(--tx-muted)">' +
        '<a href="' + full + '" target="_blank" style="display:block;text-decoration:none;color:inherit">' +
        '<img src="' + full + '" loading="lazy" style="width:100%;aspect-ratio:1;object-fit:cover;border-radius:8px;border:1px solid var(--bd);background:#111">' +
        '<div style="margin-top:4px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap" title="' + f.filename + '">' + f.filename + '</div>' +
        '<div>' + when + ' · ' + kb + ' KB</div></a>' +
        '<button type="button" data-url="' + full + '" title="delete" style="position:absolute;top:6px;right:6px;width:28px;height:28px;border-radius:14px;border:1px solid var(--bd);background:rgba(0,0,0,.6);color:var(--tx);cursor:pointer;font-size:14px;line-height:1">\u00d7</button>' +
        '</div>';
    }).join('');
    grid.querySelectorAll('button[data-url]').forEach(function (b) {
      b.addEventListener('click', function () { uploadDelete(b.getAttribute('data-url')); });
    });
  } catch (e) {
    grid.innerHTML = '<div style="font-family:var(--font);font-size:11px;color:var(--err,#ff6b6b)">' + e.message + '</div>';
  }
}

// The FILES page's delete door, which maps /tool-assets/uploads/ onto the
// store's mount in the Pilot container; a tap on the tile's cross is enough.
async function uploadDelete(url) {
  if (!window.confirm('Delete ' + url.split('/').pop() + ' from the uploads store?')) return;
  try {
    var r = await fetch(UPLOAD_API + '/api/files/delete', {
      method: 'DELETE', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ url: url })
    });
    var j = await r.json();
    uploadSetStatus(j.success ? 'deleted' : (j.error || ('delete failed (' + r.status + ')')), !j.success);
  } catch (e) {
    uploadSetStatus('delete failed: ' + e.message, true);
  }
  uploadLoadRecent();
}
