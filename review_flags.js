// A 16 px separation means two points cannot both lie within 8 px of one center.
// This is a reason to inspect a frame, never a choice between the two points.
function reviewFlags(rows, method) {
  if (![1, 2, 3].includes(method)) throw new RangeError('Invalid tracking method');
  const flags = [];
  for (let frame = 0; frame < rows.length; frame++) {
    const row = rows[frame], point = row[method];
    if (!point || point[2] === 'coast') {
      flags.push({frame, reason: point ? 'coast' : 'missing'});
      continue;
    }
    // Slot zero holds a synthetic label when available. It must never enter selection.
    for (let other = 1; other <= 3; other++) {
      if (other === method || !row[other]) continue;
      const [x, y] = row[other];
      if (Math.hypot(point[0] - x, point[1] - y) > 16) {
        flags.push({frame, reason: 'disagreement'});
        break;
      }
    }
  }
  return flags;
}

if (typeof module !== 'undefined') module.exports = {reviewFlags};
