const test = require('node:test');
const assert = require('node:assert/strict');
const { framesToTimecode, timecodeToFrames } = require('../com.duanju.subtitleqc/main/resolve/timecode');

test('timecode conversion round-trips whole frames', () => {
  const frame = timecodeToFrames('01:02:03:12', 24);
  assert.equal(frame, 89364);
  assert.equal(framesToTimecode(frame, 24), '01:02:03:12');
});

test('timecode conversion safely handles invalid input and fps', () => {
  assert.equal(timecodeToFrames('invalid', 0), 0);
  assert.equal(framesToTimecode(-1, 0), '00:00:00:00');
});
