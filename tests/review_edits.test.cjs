const test = require('node:test');
const assert = require('node:assert/strict');
const {createReviewEdits} = require('../review_edits.js');

// Each frame has a reference center and three independent detector outputs.
const rows = [
  [[934, 568], null, null, null],
  [null, [10.5, 0, 'coast'], [42, 17, 'observed'], null],
  [[31, 29], [31, 28.1, 'observed'], null, [0, 6, 'observed']],
];
const original = [
  'frame,time_s,x_px,y_px,status',
  '0,0.00000,,,missing',
  '1,0.03333,10.5,0,coast',
  '2,0.06667,31,28.1,observed',
].join('\n');

test('CSV preserves the exact original format until a reviewer acts', () => {
  const review = createReviewEdits(rows, 30);
  assert.equal(review.csv(1), original);
  assert.equal(review.count(), 0);
  assert.equal(review.canUndo(), false);
  assert.equal(review.undo(), null);
  review.set(0, 934, 568);
  review.hide(1);
  assert.equal(review.csv(1), [
    'frame,time_s,x_px,y_px,status',
    '0,0.00000,934,568,manual',
    '1,0.03333,,,hidden',
    '2,0.06667,31,28.1,observed',
  ].join('\n'));
  assert.equal(review.csv(3).split('\n').at(-1), '2,0.06667,0,6,observed');
});

test('edits follow the frame across methods without changing the source or reference', () => {
  const source = structuredClone(rows);
  const review = createReviewEdits(source, 30);
  review.get(1, 2)[0] = 87;
  review.set(1, 42, 17);
  review.get(1, 3)[1] = 20;
  for (const method of [1, 2, 3]) {
    assert.deepEqual(review.get(1, method), [42, 17, 'manual']);
  }
  review.hide(1);
  assert.equal(review.has(1), true);
  assert.equal(review.count(), 1);
  assert.equal(review.get(1, 1), null);
  assert.equal(review.get(1, 2), null);
  review.restore(1);
  for (const method of [1, 2, 3]) {
    assert.deepEqual(review.get(1, method), rows[1][method]);
  }
  assert.deepEqual(source, rows);
  assert.equal(review.csv(1), original);
});

test('undo distinguishes a hidden frame from a missing estimate and skips duplicate actions', () => {
  const review = createReviewEdits(rows, 30);
  review.restore(0);
  review.hide(0);
  review.hide(0);
  review.set(2, 0, 0);
  review.set(2, 0, 0);
  review.set(2, 1279, 719);
  assert.deepEqual(review.get(2, 1), [1279, 719, 'manual']);
  review.restore(0);
  review.restore(0);
  assert.equal(review.count(), 1);
  assert.equal(review.canUndo(), true);
  assert.equal(review.undo(), 0);
  assert.equal(review.count(), 2);
  assert.equal(review.has(0), true);
  assert.equal(review.undo(), 2);
  assert.deepEqual(review.get(2, 1), [0, 0, 'manual']);
  assert.equal(review.undo(), 2);
  assert.equal(review.undo(), 0);
  assert.equal(review.has(0), false);
  assert.equal(review.get(0, 1), null);
  assert.equal(review.undo(), null);
  assert.equal(review.csv(1), original);
});

test('invalid inputs never change corrections or expose reference data as a method', () => {
  for (const fps of [0, -1, NaN, Infinity, '30']) {
    assert.throws(() => createReviewEdits(rows, fps));
  }
  for (const source of [null, [], [[null]], [[null, null, null, [1, NaN, 'observed']]]]) {
    assert.throws(() => createReviewEdits(source, 30));
  }
  const review = createReviewEdits(rows, 29.97);
  for (const frame of [-1, rows.length, 0.1, NaN, '1']) {
    assert.throws(() => review.set(frame, 0, 0));
    assert.throws(() => review.hide(frame));
    assert.throws(() => review.restore(frame));
    assert.throws(() => review.has(frame));
    assert.throws(() => review.get(frame, 1));
  }
  for (const value of [-1, 0.5, NaN, Infinity, '1', null]) {
    assert.throws(() => review.set(0, value, 0));
    assert.throws(() => review.set(0, 0, value));
  }
  assert.throws(() => review.set(0, 1280, 0));
  assert.throws(() => review.set(0, 0, 720));
  assert.equal(review.canUndo(), false);
  review.set(0, 1, 1);
  for (const method of [0, 4, '1', 1.5, NaN]) {
    assert.throws(() => review.get(0, method));
    assert.throws(() => review.csv(method));
  }
  assert.equal(review.csv(1).split('\n')[2], '1,0.03337,10.5,0,coast');
});
