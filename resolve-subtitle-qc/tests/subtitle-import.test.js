const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const test = require('node:test');

const {
  createSubtitleImportOperations,
  parseSrtCues,
} = require('../com.duanju.subtitleqc/main/resolve/subtitle-import');

function subtitleItem(text, start, end) {
  return {
    GetName: async () => text,
    GetProperty: async () => null,
    GetStart: async () => start,
    GetEnd: async () => end,
  };
}

test('parseSrtCues accepts BOM, CRLF and multiline subtitle text', () => {
  const cues = parseSrtCues('\uFEFF1\r\n00:00:00,000 --> 00:00:01,000\r\n第一行\r\n第二行\r\n\r\n2\r\n00:00:02,000 --> 00:00:03,000\r\n结尾\r\n');
  assert.deepEqual(cues, [{ text: '第一行\n第二行' }, { text: '结尾' }]);
});

test('corrected SRT import backs up old subtitles, overwrites and verifies the target timeline', async () => {
  const temporaryRoot = fs.mkdtempSync(path.join(os.tmpdir(), 'duanju-subtitle-import-'));
  const srtPath = path.join(temporaryRoot, 'corrected.srt');
  fs.writeFileSync(srtPath, '\uFEFF1\r\n00:00:00,000 --> 00:00:01,000\r\n修正一\r\n\r\n2\r\n00:00:01,500 --> 00:00:02,500\r\n修正二\r\n', 'utf8');

  let trackItems = [subtitleItem('旧字幕', 100, 124)];
  let trackName = '';
  const timeline = {
    GetName: async () => '第01集',
    GetSetting: async () => '24',
    GetStartFrame: async () => 100,
    GetStartTimecode: async () => '01:00:00:00',
    SetCurrentTimecode: async () => true,
    GetTrackCount: async () => 1,
    GetItemListInTrack: async () => trackItems,
    DeleteClips: async () => { trackItems = []; return true; },
    SetTrackName: async (_type, _index, name) => { trackName = name; return true; },
  };
  const mediaPool = {
    GetCurrentFolder: async () => ({ name: 'current' }),
    GetRootFolder: async () => ({ name: 'root' }),
    SetCurrentFolder: async () => true,
    AddSubFolder: async () => ({ name: 'AI校对字幕' }),
    ImportMedia: async () => [{ path: srtPath }],
    AppendToTimeline: async () => {
      trackItems = [subtitleItem('修正一', 100, 124), subtitleItem('修正二', 136, 160)];
      return trackItems;
    },
  };
  const project = {
    GetTimelineByIndex: async () => timeline,
    GetCurrentTimeline: async () => timeline,
    SetCurrentTimeline: async () => true,
    GetMediaPool: async () => mediaPool,
  };
  const helperCalls = [];
  const operations = createSubtitleImportOperations({
    currentProject: async () => project,
    getResolve: async () => ({ OpenPage: async () => true }),
    directSubfolder: async () => null,
    fs,
    path,
    getTempPath: () => temporaryRoot,
    runResolveInput: async (...args) => { helperCalls.push(args); return { applied: true }; },
    delay: async () => {},
  });

  try {
    const result = await operations.importCorrectedSrt(null, {
      timelineIndex: 1,
      timelineName: '第01集',
      filePath: srtPath,
      subtitlePreset: '短剧中文',
    });
    assert.equal(result.subtitleCount, 2);
    assert.equal(result.verification, 'cue_count_and_boundary_text_match');
    assert.equal(result.subtitlePreset, '短剧中文');
    assert.equal(result.presetApplied, true);
    assert.deepEqual(helperCalls, [['apply_subtitle_preset', { presetName: '短剧中文' }]]);
    assert.equal(trackName, 'AI校对字幕');
    assert.ok(result.backupPath);
    assert.match(fs.readFileSync(result.backupPath, 'utf8'), /旧字幕/);
  } finally {
    fs.rmSync(temporaryRoot, { recursive: true, force: true });
  }
});

test('lists saved subtitle presets from the selected Resolve timeline', async () => {
  const timeline = {
    GetName: async () => '第01集',
    GetSetting: async () => '24',
    GetStartFrame: async () => 100,
    GetStartTimecode: async () => '01:00:00:00',
    SetCurrentTimecode: async () => true,
    GetTrackCount: async () => 1,
    GetItemListInTrack: async () => [subtitleItem('已有字幕', 100, 124)],
  };
  const project = {
    GetTimelineByIndex: async () => timeline,
    GetCurrentTimeline: async () => timeline,
  };
  const helperCalls = [];
  const operations = createSubtitleImportOperations({
    currentProject: async () => project,
    getResolve: async () => ({ OpenPage: async () => true }),
    directSubfolder: async () => null,
    fs,
    path,
    getTempPath: () => os.tmpdir(),
    runResolveInput: async (...args) => { helperCalls.push(args); return { presets: ['默认字幕', '短剧中文'] }; },
    delay: async () => {},
  });

  const result = await operations.listSubtitlePresets(null, { timelineIndex: 1, timelineName: '第01集' });
  assert.deepEqual(result.presets, ['默认字幕', '短剧中文']);
  assert.deepEqual(helperCalls, [['list_subtitle_presets']]);
});

test('creates a missing subtitle track, tolerates an unavailable media-pool folder, and can keep the target timeline on retry', async () => {
  const temporaryRoot = fs.mkdtempSync(path.join(os.tmpdir(), 'duanju-subtitle-track-'));
  const srtPath = path.join(temporaryRoot, 'created.srt');
  fs.writeFileSync(srtPath, '1\n00:00:00,000 --> 00:00:01,000\ncreated\n', 'utf8');

  let trackCount = 0;
  let trackItems = [];
  const targetTimeline = {
    GetName: async () => 'Target',
    GetSetting: async () => '24',
    GetStartFrame: async () => 0,
    GetStartTimecode: async () => '00:00:00:00',
    SetCurrentTimecode: async () => true,
    GetTrackCount: async () => trackCount,
    GetItemListInTrack: async () => trackItems,
    AddTrack: async (type) => { assert.equal(type, 'subtitle'); trackCount = 1; return true; },
    SetTrackName: async () => true,
  };
  const originalTimeline = { GetName: async () => 'Original' };
  const switchedTo = [];
  const mediaPool = {
    GetCurrentFolder: async () => { throw new Error('Unable to retrieve current folder'); },
    GetRootFolder: async () => ({ name: 'root' }),
    AddSubFolder: async () => ({ name: 'AI校对字幕' }),
    SetCurrentFolder: async () => true,
    ImportMedia: async () => [{ path: srtPath }],
    AppendToTimeline: async () => {
      trackItems = [subtitleItem('created', 0, 24)];
      return trackItems;
    },
  };
  const project = {
    GetTimelineByIndex: async () => targetTimeline,
    GetCurrentTimeline: async () => originalTimeline,
    SetCurrentTimeline: async (timeline) => { switchedTo.push(timeline); return true; },
    GetMediaPool: async () => mediaPool,
  };
  const operations = createSubtitleImportOperations({
    currentProject: async () => project,
    getResolve: async () => ({ OpenPage: async () => true }),
    directSubfolder: async () => null,
    fs,
    path,
    getTempPath: () => temporaryRoot,
    delay: async () => {},
  });

  try {
    const result = await operations.importCorrectedSrt(null, {
      timelineIndex: 1,
      timelineName: 'Target',
      filePath: srtPath,
      restoreOriginalTimeline: false,
    });
    assert.equal(result.subtitleTrackCreated, true);
    assert.equal(result.subtitleCount, 1);
    assert.deepEqual(switchedTo, [targetTimeline]);
  } finally {
    fs.rmSync(temporaryRoot, { recursive: true, force: true });
  }
});
