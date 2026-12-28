// Score the review workload on the original synthetic rally without running the page.
const {readFileSync} = require('node:fs');
const {join} = require('node:path');
const assert = require('node:assert/strict');
const {reviewFlags} = require('../review_flags.js');

function report(rows, method) {
  const flags = reviewFlags(rows, method);
  // Match the old timeline independently, counting each frame inside each gap.
  const gap = [];
  const visibleErrors = new Set(), hiddenEstimates = new Set();
  for (const [i, row] of rows.entries()) {
    const target = row[0], guess = row[method];
    if (guess?.[2] !== 'observed') gap.push({frame: i});
    if (target && (!guess || Math.hypot(target[0] - guess[0], target[1] - guess[1]) > 8)) {
      visibleErrors.add(i);
    }
    if (!target && guess) hiddenEstimates.add(i);
  }
  function score(queue) {
    const visible = queue.filter(flag => visibleErrors.has(flag.frame)).length;
    const hidden = queue.filter(flag => hiddenEstimates.has(flag.frame)).length;
    return {
      inspect: queue.length,
      visible,
      hidden,
      extra: queue.length - visible - hidden,
      missed: visibleErrors.size + hiddenEstimates.size - visible - hidden,
    };
  }
  return {
    visibleErrors: visibleErrors.size,
    hiddenEstimates: hiddenEstimates.size,
    gaps: score(gap),
    combined: score(flags),
  };
}

function demo() {
  const html = readFileSync(join(__dirname, '..', 'CourtEdge.html'), 'utf8');
  const data = JSON.parse(html.split('const data=')[1].split(', $=')[0]);
  assert.equal(data.demo, true);
  assert.equal(data.rows.length, 252);
  return data.rows;
}

if (require.main === module) {
  const rows = demo();
  for (const [i, label] of ['Kalman', 'Path', 'Strongest spot'].entries()) {
    const result = report(rows, i + 1);
    console.log(label, '| visible errors', result.visibleErrors, '| hidden estimates', result.hiddenEstimates);
    console.table({gaps: result.gaps, combined: result.combined});
  }
}

module.exports = {report, demo};
