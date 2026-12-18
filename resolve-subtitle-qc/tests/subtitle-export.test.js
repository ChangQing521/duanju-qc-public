const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const test = require('node:test');
const { createSubtitleExportOperations, srtTimestamp } = require('../com.duanju.subtitleqc/main/resolve/subtitle-export');

test('subtitle export writes selected native subtitle tracks as SRT files', async () => {
  const outputDirectory = fs.mkdtempSync(path.join(os.tmpdir(), 'duanju-qc-subtitle-export-'));
  const timeline = {
    GetName: async () => 'EP01: Final', GetSetting: async () => '25', GetStartFrame: async () => 100, GetEndFrame: async () => 200,
    GetTrackCount: async (type) => type === 'subtitle' ? 1 : 0,
    GetItemListInTrack: async () => [
      { GetName: async () => '你好，世界', GetStart: async () => 125, GetEnd: async () => 175 },
    ],
  };
  try {
    const { exportSubtitles } = createSubtitleExportOperations({ currentProject: async () => ({ GetTimelineCount: async () => 1, GetTimelineByIndex: async () => timeline }), fs, path });
    const result = await exportSubtitles(null, { timelineIndexes: [1], outputDirectory });
    assert.equal(result.files.length, 1);
    assert.equal(result.files[0].subtitles, 1);
    assert.match(fs.readFileSync(result.files[0].filePath, 'utf8'), /00:00:01,000 --> 00:00:03,000/);
    assert.match(fs.readFileSync(result.files[0].filePath, 'utf8'), /你好，世界/);
    assert.equal(srtTimestamp(25, 25), '00:00:01,000');
  } finally { fs.rmSync(outputDirectory, { recursive: true, force: true }); }
});
