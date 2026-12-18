const assert = require('assert');
const { createTailOperations } = require('../com.duanju.subtitleqc/main/resolve/tail');

(async () => {
  const item = { GetStart: async () => 47, GetEnd: async () => 95 };
  const timeline = { GetEndFrame: async () => 48, GetSetting: async () => '24', GetStartTimecode: async () => '00:00:00:00', GetStartFrame: async () => 0, SetCurrentTimecode: async () => true, GetItemListInTrack: async () => [item], GetName: async () => 'E01' };
  const project = { GetTimelineByIndex: async () => timeline, SetCurrentTimeline: async () => true };
  const operations = createTailOperations({ currentProject: async () => project, getLastVideoItem: async () => ({ trackIndex: 1, end: 48 }), timecodeToFrames: () => 0, framesToTimecode: (frame) => String(frame), runResolveInput: async (_action, options) => { assert.strictEqual(options.durationFrames, 48); return { nonce: 'audit' }; } });
  const result = await operations.freezeTailClip(null, 1);
  assert.deepStrictEqual(result, { timeline: 'E01', trackIndex: 1, itemIndex: 1, frame: 47, durationFrames: 48, auditNonce: 'audit' });
  const coverage = await createTailOperations({ currentProject: async () => ({ GetTimelineByIndex: async () => ({ GetName: async () => 'E02', GetSetting: async () => '24', GetEndFrame: async () => 100, GetStartFrame: async () => 0, GetTrackCount: async () => 1, GetItemListInTrack: async () => [{ GetStart: async () => 50, GetEnd: async () => 80 }] }) }), getLastVideoItem: async () => null, timecodeToFrames: () => 0, framesToTimecode: () => '', runResolveInput: async () => ({}) }).scanTailCoverage(null, 2, 2);
  assert.deepStrictEqual(coverage.emptyRanges, [{ startFrame: 80, endFrame: 100, duration: 20 }]);
  const batch = await createTailOperations({ currentProject: async () => ({ GetTimelineByIndex: async (index) => index === 1 ? ({ GetName: async () => 'E03', DetectSceneCuts: async () => true }) : null, SetCurrentTimeline: async () => true }), getLastVideoItem: async () => null, timecodeToFrames: () => 0, framesToTimecode: () => '', runResolveInput: async () => ({}), freezeTailInTimeline: async () => {}, yieldToEventLoop: async () => {} }).batchProcessTimelines(null, 'scene-cuts', [1, 2]);
  assert.deepStrictEqual(batch, { action: 'scene-cuts', results: [{ index: 1, name: 'E03', ok: true }, { index: 2, name: '#2', ok: false, error: 'Timeline does not exist.' }], cancelled: false });
})().catch((error) => { throw error; });
