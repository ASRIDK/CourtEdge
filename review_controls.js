// The playhead moves immediately on seek. Wait for the matching video frame
// before accepting a position, even on a sequence of rapid scrubs.
const surface = document.querySelector('.frame');
let repairing = false, exercise = false;
let flags = [];
let elapsed = 0, started = null, timer;

function showTime() {
  const ms = elapsed + (started === null ? 0 : performance.now() - started);
  const seconds = Math.floor(ms / 1000);
  $('elapsed').textContent = 'Repair time ' + Math.floor(seconds / 60) + ':' +
    String(seconds % 60).padStart(2, '0');
  $('sessionTime').hidden = repairing || !ms;
  $('sessionTime').textContent = $('elapsed').textContent;
}

function updateTimer() {
  if (repairing && !document.hidden) {
    if (started === null) {
      started = performance.now();
      timer = setInterval(showTime, 500);
    }
  } else if (started !== null) {
    elapsed += performance.now() - started;
    started = null;
    clearInterval(timer);
  }
  showTime();
}

function ready() {
  return repairing && v.paused && !v.seeking && !v.error && v.readyState >= 2 &&
    Math.floor(v.currentTime * fps) === idx;
}

function guide() {
  if (!ready()) return 'Waiting for the paused frame…';
  if (exercise && idx === 91) {
    return edits.has(91) && !curr(91)
      ? 'Hidden. Step forward one frame with › to find the ball.'
      : 'The tracker followed a bystander. Choose Mark hidden on frame 092.';
  }
  if (exercise && idx === 92) {
    if (edits.has(92) && curr(92)) {
      const [x, y] = curr(92), [tx, ty] = rows[92][0];
      const distance = Math.hypot(x - tx, y - ty);
      return 'Your point is ' + distance.toFixed(1) + ' px from the known center. ' +
        (distance <= 8 ? 'Export the reviewed CSV or keep editing.' : 'Try placing it closer.');
    }
    return 'Click the yellow ball near the net or enter X 711 and Y 365, then choose Place.';
  }
  return 'Click the ball, enter its center in pixels or mark it hidden.';
}

function refreshEditor() {
  $('repair').disabled = $('exercise').disabled = !!v.error || v.readyState < 1;
  $('flagNext').disabled = !flags.length || $('repair').disabled;
  $('flagNext').textContent = flags.length ? 'Next flag (' + flags.length + ')' : 'No flags';
  const enabled = ready();
  surface.classList.toggle('ready', enabled);
  if (!repairing) return;
  for (const id of ['editX','editY','place','hideBall']) $(id).disabled = !enabled;
  $('restore').disabled = !enabled || !edits.has(idx);
  $('undo').disabled = !enabled || !edits.canUndo();
  const index = flags.findIndex(flag => flag.frame === idx);
  const reasons = {missing: 'No estimate', coast: 'Inferred position',
    disagreement: 'Trackers differ by more than 16 px'};
  $('reason').hidden = index < 0;
  $('reason').textContent = index < 0 ? '' :
    'Raw flag ' + (index + 1) + '/' + flags.length + ' · ' + reasons[flags[index].reason];
  $('instruction').textContent = guide();
  const point = curr(idx);
  $('editX').value = point ? Math.round(point[0]) : '';
  $('editY').value = point ? Math.round(point[1]) : '';
}

function markEdits() {
  const bars = $('ticks').querySelectorAll('b');
  for (let b = 0; b < bars.length; b++) {
    const end = Math.floor((b + 1) * n / bars.length);
    let edited = false;
    for (let i = Math.floor(b * n / bars.length); i < end; i++) edited ||= edits.has(i);
    bars[b].classList.toggle('edited', edited);
  }
  const count = edits.count();
  $('changes').textContent = count + (count === 1 ? ' frame changed' : ' frames changed');
  $('export').textContent = count ? '↓  Reviewed CSV (' + count + ')' : '↓  Export CSV';
}

function setRepair(active, frame = idx, drill = false) {
  repairing = active;
  exercise = drill;
  $('repair').setAttribute('aria-pressed', String(active));
  $('repair').textContent = active ? 'Done' : 'Repair track';
  $('editor').hidden = !active;
  updateTimer();
  if (active) {
    seek(frame);
    $('editor').scrollIntoView({block:'nearest'});
  } else {
    refreshEditor();
  }
}

function changed() {
  paint(idx);
  markEdits();
  refreshEditor();
}

function placePoint(x, y) {
  if (!ready()) return;
  edits.set(idx, x, y);
  changed();
}

$('repair').onclick = () => setRepair(!repairing);
$('flagNext').onclick = () => {
  const flag = flags.find(item => item.frame > idx) || flags[0];
  if (flag) setRepair(true, flag.frame);
};
$('exercise').hidden = !(data.demo && n >= 93);
$('exercise').onclick = () => {
  $('method').value = '1';
  track();
  setRepair(true, 91, true);
};
$('method').addEventListener('change', () => {
  exercise = false;
  refreshEditor();
});
$('coords').onsubmit = event => {
  event.preventDefault();
  placePoint($('editX').valueAsNumber, $('editY').valueAsNumber);
};
surface.onclick = event => {
  if (!ready()) return;
  const box = surface.getBoundingClientRect();
  const pixel = (offset, size, pixels) =>
    Math.min(pixels - 1, Math.max(0, Math.round(offset * pixels / size)));
  placePoint(pixel(event.clientX - box.left, box.width, 1280),
             pixel(event.clientY - box.top, box.height, 720));
};
$('hideBall').onclick = () => {
  if (!ready()) return;
  edits.hide(idx);
  changed();
};
$('restore').onclick = () => {
  if (!ready()) return;
  edits.restore(idx);
  changed();
};
$('undo').onclick = () => {
  if (!ready()) return;
  const frame = edits.undo();
  if (frame !== null) {
    markEdits();
    seek(frame);
  }
};

document.addEventListener('visibilitychange', updateTimer);
for (const name of ['loadeddata','seeked','seeking']) v.addEventListener(name, refreshEditor);
v.addEventListener('error', () => setRepair(false));
v.addEventListener('play', () => { if (!v.paused) setRepair(false); });
$('export').onclick = () => {
  const file = new Blob([edits.csv(method)], {type:'text/csv'});
  const link = document.createElement('a');
  link.href = URL.createObjectURL(file);
  link.download = 'court-' + ['', 'kalman', 'path', 'peak'][method] +
    (edits.count() ? '-reviewed.csv' : '.csv');
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
};
