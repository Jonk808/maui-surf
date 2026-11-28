// One-tap "what did you actually see?" report. Posts to the Cloudflare Worker in /worker.
(function () {
  var f = document.getElementById('report');
  if (!f || !f.dataset.url) return;
  var msg = document.getElementById('report-msg');
  var key = 'rep-' + f.dataset.spot + '-' + new Date().toISOString().slice(0, 13);
  f.addEventListener('submit', function (e) {
    e.preventDefault();
    var b = e.submitter;
    if (!b) return;
    try { if (localStorage.getItem(key)) { msg.textContent = 'You already reported this hour. Thanks.'; return; } } catch (_) {}
    var v = b.value, ft = v === 'Flat' ? 0 : v === '20+' ? 22 : v.split('-').map(Number).reduce(function (a, c) { return a + c; }, 0) / 2;
    msg.textContent = 'Saving…';
    fetch(f.dataset.url.replace(/\/$/, '') + '/report', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ spot: f.dataset.spot, face_ft: ft, label: v, time: new Date().toISOString() })
    }).then(function (r) {
      if (!r.ok) throw new Error(r.status);
      try { localStorage.setItem(key, '1'); } catch (_) {}
      msg.textContent = 'Saved: ' + v + ' ft face. It will show up in the track record after the next hourly update.';
    }).catch(function () { msg.textContent = 'Not saved: the report service did not answer. Try again in a minute.'; });
  });
})();
