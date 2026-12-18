const assert = require('assert');
const { createTimelineOperations } = require('../com.duanju.subtitleqc/main/resolve/timeline');

(async () => {
  const first = {
    GetName: async () => 'Episode 1', GetSetting: async (key) => ({ timelineFrameRate: '23.976', timelineResolutionWidth: '1920', timelineResolutionHeight: '1080' }[key] || ''),
    GetStartFrame: async () => 100, GetEndFrame: async () => 200, GetTrackCount: async (type) => type === 'video' ? 3 : 0,
  };
  const list = await createTimelineOperations(async () => ({
    GetTimelineCount: async () => 2,
    GetTimelineByIndex: async (index) => index === 1 ? first : null,
  })).listSummaries();
  assert.deepStrictEqual(list, [{ index: 1, uniqueId: '', name: 'Episode 1', fps: 24, startFrame: 100, endFrame: 200, resolution: '1920 × 1080', durationFrames: 100, duration: '00:00:04:04', videoTracks: 3, subtitleTracks: 0, subtitleItems: 0 }]);

  const last = await createTimelineOperations(async () => null).getLastVideoItem({
    GetTrackCount: async () => 2,
    GetItemListInTrack: async (track) => track === 1
      ? [{ GetStart: async () => 1, GetEnd: async () => 10, GetDuration: async () => 9, GetName: async () => 'first' }]
      : [{ GetStart: async () => 2, GetEnd: async () => 10, GetDuration: async () => 8, GetName: async () => 'top' }],
  });
  assert.deepStrictEqual({ trackIndex: last.trackIndex, itemIndex: last.itemIndex, start: last.start, end: last.end, name: last.name }, { trackIndex: 2, itemIndex: 1, start: 2, end: 10, name: 'top' });

  let currentTimecode = '';
  const jump = createTimelineOperations(async () => ({
    GetTimelineByIndex: async () => ({
      GetSetting: async () => '24', GetStartFrame: async () => 100, GetStartTimecode: async () => '01:00:00:00',
      SetCurrentTimecode: async (value) => { currentTimecode = value; return true; },
    }),
    SetCurrentTimeline: async () => true,
  }), {
    timecodeToFrames: () => 86400,
    framesToTimecode: (frames) => `frame-${frames}`,
  }).jumpToSubtitle;
  assert.strictEqual(await jump(null, 1, 124), true);
  assert.strictEqual(currentTimecode, 'frame-86424');
})().catch((error) => { throw error; });
