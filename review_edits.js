// Shared by the self-contained review page and the Node tests.
function createReviewEdits(rows, fps) {
  if (!Number.isFinite(fps) || fps < 1 || fps > 240) throw new RangeError('Invalid frame rate');
  if (!Array.isArray(rows) || !rows.length) throw new TypeError('Expected review frames');
  for (const row of rows) {
    if (!Array.isArray(row) || row.length !== 4) throw new TypeError('Expected three tracking methods');
    for (const point of row.slice(1)) {
      if (point === null) continue;
      if (!Array.isArray(point) || !Number.isFinite(point[0]) || !Number.isFinite(point[1]) ||
          !['observed', 'coast'].includes(point[2])) throw new TypeError('Invalid tracker output');
    }
  }

  // An absent entry uses the tracker. An explicit null suppresses every method.
  const edits = new Map();
  const history = [];
  function checkFrame(frame) {
    if (!Number.isInteger(frame) || frame < 0 || frame >= rows.length) throw new RangeError('Invalid frame');
  }
  function checkMethod(method) {
    if (![1, 2, 3].includes(method)) throw new RangeError('Invalid tracking method');
  }
  function apply(frame, value) {
    if (value === undefined) edits.delete(frame);
    else edits.set(frame, value);
  }
  function change(frame, value) {
    checkFrame(frame);
    const prior = edits.get(frame);
    if (prior === value || (prior && value && prior[0] === value[0] && prior[1] === value[1])) return;
    history.push({frame, prior});
    apply(frame, value);
  }
  function pointAt(frame, method) {
    return edits.has(frame) ? edits.get(frame) : rows[frame][method];
  }

  return {
    get(frame, method) {
      checkFrame(frame);
      checkMethod(method);
      const point = pointAt(frame, method);
      return point && point.slice();
    },
    has(frame) {
      checkFrame(frame);
      return edits.has(frame);
    },
    set(frame, x, y) {
      if (!Number.isInteger(x) || x < 0 || x >= 1280 || !Number.isInteger(y) || y < 0 || y >= 720) {
        throw new RangeError('Expected a pixel in the 1280 × 720 frame');
      }
      change(frame, [x, y, 'manual']);
    },
    hide(frame) { change(frame, null); },
    restore(frame) { change(frame, undefined); },
    undo() {
      if (!history.length) return null;
      const {frame, prior} = history.pop();
      apply(frame, prior);
      return frame;
    },
    canUndo() { return history.length > 0; },
    count() { return edits.size; },
    csv(method) {
      checkMethod(method);
      const lines = ['frame,time_s,x_px,y_px,status'];
      for (let frame = 0; frame < rows.length; frame++) {
        const point = pointAt(frame, method);
        const status = point ? point[2] : edits.has(frame) ? 'hidden' : 'missing';
        lines.push([frame, (frame / fps).toFixed(5), point?.[0] ?? '', point?.[1] ?? '', status].join(','));
      }
      return lines.join('\n');
    },
  };
}

if (typeof module !== 'undefined') module.exports = {createReviewEdits};
