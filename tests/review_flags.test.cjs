const test = require('node:test');
const assert = require('node:assert/strict');
const {reviewFlags} = require('../review_flags.js');
const {demo, report} = require('../benchmarks/review_flags.cjs');

const spot = (x, y = 0) => [x, y, 'observed'];

test('the demo exposes both the useful extra flags and the cost of checking good points', () => {
  const rows = demo();
  assert.deepEqual(report(rows, 1), {
    visibleErrors: 15,
    hiddenEstimates: 9,
    gaps: {inspect: 15, visible: 7, hidden: 5, extra: 3, missed: 12},
    combined: {inspect: 23, visible: 15, hidden: 5, extra: 3, missed: 4},
  });
  assert.equal(report(rows, 3).combined.extra, 14);
});

test('a flagged frame needs no reference, labels and future observations never enter selection', () => {
  const rows = [
    [null, spot(1), spot(2), null],
    [null, spot(1), null, spot(21)],
    [null, null, null, null],
  ];
  rows.forEach(row => Object.defineProperty(row, 0, {
    get() { throw new Error('label read during selection'); },
  }));
  assert.deepEqual(reviewFlags(rows, 1), [
    {frame: 1, reason: 'disagreement'}, {frame: 2, reason: 'missing'},
  ]);
  assert.deepEqual(reviewFlags(rows.slice(0, 2), 1), reviewFlags(rows, 1).slice(0, 1));
  assert.throws(() => reviewFlags(rows, 0), RangeError);
});

test('both points can be within tolerance at exactly 16 pixels', () => {
  const rows = [
    [null, spot(1), spot(17), null],
    [null, spot(1), spot(17.01), spot(18)],
    [null, spot(0), spot(12, 12), null],
  ];
  assert.deepEqual(reviewFlags(rows, 1).map(f => f.frame), [1, 2]);
  assert.deepEqual(reviewFlags(rows, 2).map(f => f.frame), [1, 2]);
});

test('only the selected tracker determines gaps and each frame is reported once', () => {
  const rows = [
    [null, [1, 1, 'coast'], spot(24), spot(42)],
    [null, null, spot(3), spot(2)],
    [null, spot(11), null, null],
  ];
  assert.deepEqual(reviewFlags(rows, 1), [
    {frame: 0, reason: 'coast'}, {frame: 1, reason: 'missing'},
  ]);
  assert.deepEqual(reviewFlags(rows, 3), [
    {frame: 0, reason: 'disagreement'}, {frame: 2, reason: 'missing'},
  ]);
});
