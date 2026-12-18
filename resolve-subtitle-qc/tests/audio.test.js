const test = require('node:test');
const assert = require('node:assert/strict');
const { countTimelineAudioItems, createAudioOperations } = require('../com.duanju.subtitleqc/main/resolve/audio');

test('audio normalization opens edit page, checks audio and verifies the same timeline', async () => {
  const timeline = {
    GetName: async () => '第01集',
    GetTrackCount: async (kind) => kind === 'audio' ? 2 : 0,
    GetItemListInTrack: async (_kind, index) => index === 1 ? [{ id: 1 }, { id: 2 }] : [{ id: 3 }],
  };
  let current = null;
  const project = {
    SetCurrentTimeline: async (value) => { current = value; return true; },
    GetCurrentTimeline: async () => current,
  };
  const pages = [];
  const operation = createAudioOperations({
    getResolve: async () => ({ OpenPage: async (page) => { pages.push(page); return true; } }),
    runResolveInput: async () => ({ verified: true, verification: 'dialog_applied_and_closed' }),
    delay: async () => {},
  });
  const result = await operation.normalizeTimelineAudio(project, timeline);
  assert.deepStrictEqual(pages, ['edit']);
  assert.equal(result.audioItems, 3);
  assert.equal(result.verification, 'dialog_applied_and_closed');
});

test('audio normalization rejects an empty timeline before UI automation', async () => {
  const timeline = {
    GetName: async () => '静音时间线',
    GetTrackCount: async () => 1,
    GetItemListInTrack: async () => [],
  };
  const operation = createAudioOperations({
    getResolve: async () => ({ OpenPage: async () => true }),
    runResolveInput: async () => ({ verified: true }),
    delay: async () => {},
  });
  await assert.rejects(
    operation.normalizeTimelineAudio({ SetCurrentTimeline: async () => true }, timeline),
    /没有可归一化的音频片段/,
  );
  assert.deepStrictEqual(await countTimelineAudioItems(timeline), { trackCount: 1, itemCount: 0 });
});

test('audio normalization retries and returns the successful attempt', async () => {
  const timeline = {
    GetName: async () => '第02集',
    GetTrackCount: async () => 1,
    GetItemListInTrack: async () => [{}],
  };
  const project = {
    SetCurrentTimeline: async () => true,
    GetCurrentTimeline: async () => timeline,
  };
  let calls = 0;
  const operation = createAudioOperations({
    getResolve: async () => ({ OpenPage: async () => true }),
    runResolveInput: async () => {
      calls += 1;
      if (calls === 1) throw new Error('dialog not visible');
      return { verified: true, verification: 'dialog_applied_and_closed' };
    },
    delay: async () => {},
  });
  const result = await operation.normalizeTimelineAudio(project, timeline);
  assert.equal(calls, 2);
  assert.equal(result.attempt, 2);
});
