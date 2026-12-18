const assert = require('assert');
const { countCharacters, findBoundaryOverlap, getText, requestedTimelineIndexes, createScanOperations } = require('../com.duanju.subtitleqc/main/resolve/scan');

(async () => {
  assert.strictEqual(countCharacters('你 好！', true), 2);
  assert.deepStrictEqual(requestedTimelineIndexes({ timelineIndexes: [2, 2, 9, 1] }, 2), [2, 1]);
  assert.strictEqual(await getText({ GetName: async () => 'Subtitle', GetProperty: async (key) => key === 'Text' ? '字幕' : '' }), '字幕');
  const timeline = {
    GetName: async () => 'Episode 1', GetTrackCount: async () => 1, GetTrackName: async () => 'V1',
    GetSetting: async () => '24', GetStartFrame: async () => 0, GetEndFrame: async () => 10, GetStartTimecode: async () => '00:00:00:00',
    GetItemListInTrack: async () => [{ GetDuration: async () => 1, GetStart: async () => 2, GetEnd: async () => 3, GetName: async () => 'Flash' }, { GetDuration: async () => 3, GetStart: async () => 5, GetEnd: async () => 8, GetName: async () => 'Clip' }],
  };
  const operations = createScanOperations({ currentProject: async () => ({ GetTimelineCount: async () => 1, GetTimelineByIndex: async () => timeline }), framesToTimecode: (frame) => String(frame), timecodeToFrames: () => 0, sendProgress: () => {}, yieldToEventLoop: async () => {}, yieldEveryItems: 1 });
  const oneFrame = await operations.scanOneFrameClips(null, {});
  assert.strictEqual(oneFrame.rows.length, 1);
  assert.strictEqual(oneFrame.rows[0].startFrame, 2);
  const empty = await operations.scanEmptyFrames(null, {});
  assert.deepStrictEqual(empty.rows.map((row) => [row.startFrame, row.duration]), [[0, 2], [3, 2], [8, 2]]);
  assert.strictEqual(operations.cancelScan(), true);
  assert.strictEqual(findBoundaryOverlap('prefix abc', 'abc suffix'), 'abc');
  assert.strictEqual(findBoundaryOverlap('ends x', 'x starts'), 'x');
  assert.strictEqual(findBoundaryOverlap('first', 'second'), '');
  const subtitleTimeline = {
    GetName: async () => 'Episode 2', GetTrackCount: async () => 1, GetTrackName: async () => 'Subtitle 1',
    GetSetting: async () => '24', GetStartFrame: async () => 0, GetStartTimecode: async () => '00:00:00:00',
    GetItemListInTrack: async () => [
      { GetName: async () => 'opening abc', GetStart: async () => 0, GetEnd: async () => 24 },
      { GetName: async () => 'abc continue', GetStart: async () => 24, GetEnd: async () => 48 },
      { GetName: async () => 'unrelated ending', GetStart: async () => 48, GetEnd: async () => 72 },
    ],
  };
  const subtitleOperations = createScanOperations({ currentProject: async () => ({ GetTimelineCount: async () => 1, GetTimelineByIndex: async () => subtitleTimeline }), framesToTimecode: (frame) => String(frame), timecodeToFrames: () => 0, sendProgress: () => {}, yieldToEventLoop: async () => {} });
  const repeats = await subtitleOperations.scanSubtitleBoundaryRepeats(null, {});
  assert.strictEqual(repeats.rows.length, 1);
  assert.strictEqual(repeats.rows[0].overlap, 'abc');
})().catch((error) => { throw error; });
