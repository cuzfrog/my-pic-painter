/* ===================================================================
   Dream Painter — main script
   Modules:  State, UI Updates, API Communication, Reset
   =================================================================== */

// ── State ──────────────────────────────────────────────────────────
var duration   = 5;
var pollTimer  = null;
var progressTimer = null;
var progressStart  = null;
var maxUploadDim   = 1024;
var maxUploadBytes = 5 * 1024 * 1024; // 5 MB


// ── Duration buttons ───────────────────────────────────────────────
document.querySelectorAll('.dur-btn').forEach(function(btn) {
  btn.addEventListener('click', function() {
    document.querySelectorAll('.dur-btn').forEach(function(b) { b.classList.remove('active'); });
    btn.classList.add('active');
    duration = parseInt(btn.dataset.s);
  });
});


// ── UI Updates ─────────────────────────────────────────────────────

function setBtn(mode) {
  var btn = document.getElementById('recordBtn');
  btn.className = '';
  if (mode === 'recording') btn.classList.add('recording');
  else if (mode === 'working') btn.classList.add('working');
  else if (mode === 'done') btn.classList.add('done-state');
}

function showProgress(secs) {
  var wrap = document.getElementById('progressWrap');
  var bar  = document.getElementById('progressBar');
  wrap.classList.add('visible');
  bar.style.width = '0%';
  progressStart = Date.now();
  clearInterval(progressTimer);
  progressTimer = setInterval(function() {
    var pct = Math.min(100, ((Date.now() - progressStart) / (secs * 1000)) * 100);
    bar.style.width = pct + '%';
    if (pct >= 100) clearInterval(progressTimer);
  }, 50);
}

function hideProgress() {
  clearInterval(progressTimer);
  document.getElementById('progressWrap').classList.remove('visible');
  document.getElementById('progressBar').style.width = '0%';
}

function setStatus(msg, dim) {
  var el = document.getElementById('statusMsg');
  el.textContent = msg;
  el.className = dim ? 'dim' : '';
  // trigger slide-in animation on each update
  el.classList.remove('slide-in');
  void el.offsetWidth; // force reflow
  el.classList.add('slide-in');
}

function showTranscript(text) {
  var el = document.getElementById('transcriptBubble');
  el.textContent = '\uD83D\uDCAC "' + text + '"';
  el.classList.add('visible');
}

function hideTranscript() {
  document.getElementById('transcriptBubble').classList.remove('visible');
}

function showError(msg) {
  var el = document.getElementById('errorBox');
  el.textContent = '\u26A0\uFE0F ' + msg;
  el.classList.add('visible');
  // Also update status with a friendly message
  setStatus('Something went wrong — see above', true);
}

function hideError() {
  document.getElementById('errorBox').classList.remove('visible');
}

function showImage(url) {
  var img       = document.getElementById('outputImg');
  var placeholder = document.getElementById('imgPlaceholder');
  var uploadBtn = document.getElementById('uploadBtn');
  img.src = url + '?t=' + Date.now();
  img.classList.add('visible');
  placeholder.classList.add('hidden');
  uploadBtn.classList.add('has-image');
  // Reset button becomes available once we have an image
  document.getElementById('resetBtn').style.display = '';
}

function hideImage() {
  var img       = document.getElementById('outputImg');
  var placeholder = document.getElementById('imgPlaceholder');
  var uploadBtn = document.getElementById('uploadBtn');
  img.classList.remove('visible');
  img.src = '';
  placeholder.classList.remove('hidden');
  uploadBtn.classList.remove('has-image');
}


// ── Stepped progress indicator ──

function showStep(stepName) {
  var container = document.getElementById('stepsIndicator');
  container.classList.add('visible');
  var steps = container.querySelectorAll('.step');
  var names = ['record', 'transcribe', 'generate'];
  var idx   = names.indexOf(stepName);
  steps.forEach(function(s, i) {
    s.className = 'step';
    if (i < idx) s.classList.add('done');
    else if (i === idx) s.classList.add('active');
  });
}

function hideSteps() {
  document.getElementById('stepsIndicator').classList.remove('visible');
  document.querySelectorAll('.step').forEach(function(s) { s.className = 'step'; });
}


// ── Reset ──────────────────────────────────────────────────────────

function resetAll() {
  // Cancel any running timers
  clearInterval(pollTimer);
  clearInterval(progressTimer);

  // Tell the server to reset its state too
  fetch('/reset', { method: 'POST' }).catch(function() {});

  // Reset UI
  hideImage();
  hideTranscript();
  hideError();
  hideProgress();
  hideSteps();
  setBtn('');
  setStatus('Reset! Ready to start fresh.', true);

  // Hide the reset button until there's something to reset
  document.getElementById('resetBtn').style.display = 'none';
}


// ── Upload with validation ─────────────────────────────────────────

function handleUpload(input) {
  if (!input.files || !input.files[0]) return;

  var file = input.files[0];

  // ── Validate file size ──
  if (file.size > maxUploadBytes) {
    showError('Image too large! Max ' + (maxUploadBytes / 1024 / 1024) + ' MB.');
    input.value = '';
    return;
  }

  // ── Validate file type ──
  var validTypes = ['image/jpeg', 'image/png', 'image/webp', 'image/gif'];
  if (validTypes.indexOf(file.type) === -1) {
    showError('Please upload a JPEG, PNG, WebP, or GIF image.');
    input.value = '';
    return;
  }

  var reader = new FileReader();
  reader.onload = function(e) {
    var img = new Image();
    img.onload = function() {
      var w = img.width, h = img.height;
      var scale = Math.min(maxUploadDim / w, maxUploadDim / h, 1);
      var nw = Math.round(w * scale);
      var nh = Math.round(h * scale);

      var canvas = document.createElement('canvas');
      canvas.width  = nw;
      canvas.height = nh;
      var ctx = canvas.getContext('2d');
      ctx.drawImage(img, 0, 0, nw, nh);

      canvas.toBlob(function(blob) {
        var form = new FormData();
        form.append('image', blob, 'upload.jpg');
        fetch('/upload', { method: 'POST', body: form })
          .then(function(r) { return r.json(); })
          .then(function(data) {
            if (data.ok) {
              showImage(data.image_url);
              hideError();
              setStatus('\uD83D\uDCF7 Image ready — tap mic to modify it!');
            } else {
              showError(data.error || 'Upload failed');
            }
          })
          .catch(function() { showError('Upload failed — is the server running?'); });
      }, 'image/jpeg', 0.85);
    };
    img.src = e.target.result;
  };
  reader.readAsDataURL(file);
  input.value = ''; // allow re-uploading same file
}


// ── API Communication ──────────────────────────────────────────────

async function startPipeline() {
  // Prevent double-trigger
  var s = await (await fetch('/status')).json();
  if (['recording','transcribing','generating'].indexOf(s.status) !== -1) return;

  // Reset UI for new generation
  hideError();
  hideTranscript();
  hideImage();
  setBtn('recording');
  setStatus('\uD83C\uDFA4 Listening\u2026');
  showProgress(duration);
  showStep('record');

  await fetch('/start', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({duration: duration})
  });

  clearInterval(pollTimer);
  pollTimer = setInterval(poll, 600);
}

async function poll() {
  try {
    var s = await (await fetch('/status')).json();
    setStatus(s.message || '');

    if (s.status === 'recording') {
      setBtn('recording');
      showStep('record');
    } else if (s.status === 'transcribing') {
      hideProgress();
      setBtn('working');
      showStep('transcribe');
      if (s.transcript) showTranscript(s.transcript);
    } else if (s.status === 'generating') {
      hideProgress();
      setBtn('working');
      showStep('generate');
      if (s.transcript) showTranscript(s.transcript);
    } else if (s.status === 'done') {
      clearInterval(pollTimer);
      hideProgress();
      setBtn('done');
      showStep('generate');
      if (s.transcript) showTranscript(s.transcript);
      if (s.image_url)  showImage(s.image_url);
      setStatus('\u2728 ' + s.message);
      // Leave steps visible briefly, then hide after a moment
      setTimeout(hideSteps, 2500);
    } else if (s.status === 'error') {
      clearInterval(pollTimer);
      hideProgress();
      hideSteps();
      setBtn('');
      showError(s.message);
      setStatus('Tap to try again!', true);
    }
  } catch(e) {
    clearInterval(pollTimer);
    hideSteps();
    showError('Lost connection to the app server.');
  }
}


// ── Keyboard: Enter/Space on action buttons ────────────────────────
document.getElementById('recordBtn').addEventListener('keydown', function(e) {
  if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); startPipeline(); }
});
document.getElementById('uploadBtn').addEventListener('keydown', function(e) {
  if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); document.getElementById('fileInput').click(); }
});
document.getElementById('resetBtn').addEventListener('keydown', function(e) {
  if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); resetAll(); }
});
