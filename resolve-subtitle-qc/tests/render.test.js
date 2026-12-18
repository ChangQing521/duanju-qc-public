const assert = require('node:assert/strict');
const test = require('node:test');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');

const { createRenderers, setRenderFormatAndCodec, loadWaveAudioPreset, resolveProjectCacheDirectory } = require('../com.duanju.subtitleqc/main/resolve/render');

test('audio rendering fails before creating a render job when Resolve has no WAV format', async () => {
  const { renderTimelineAudio } = createRenderers(() => process.cwd());
  let addRenderJobCalled = false;
  const project = {
    SetCurrentTimeline: async () => true,
    SetCurrentRenderMode: async () => true,
    GetRenderFormats: async () => ({}),
    AddRenderJob: async () => { addRenderJobCalled = true; return 'job'; },
  };
  const timeline = { GetName: async () => 'Timeline 1' };
  await assert.rejects(renderTimelineAudio(project, timeline), /未提供 WAV 渲染格式/);
  assert.equal(addRenderJobCalled, false);
});

test('audio rendering uses Resolve format and codec identifiers before display names', async () => {
  const temporaryRoot = fs.mkdtempSync(path.join(os.tmpdir(), 'duanju-qc-render-'));
  const calls = [];
  try {
    const { renderTimelineAudio } = createRenderers(() => temporaryRoot);
    const project = {
      SetCurrentTimeline: async () => true,
      SetCurrentRenderMode: async () => true,
      GetRenderFormats: async () => ({ Wave: 'wav' }),
      GetRenderCodecs: async (format) => {
        calls.push(['codecs', format]);
        return { 'Linear PCM': 'pcm_s16le' };
      },
      SetCurrentRenderFormatAndCodec: async (format, codec) => {
        calls.push(['set', format, codec]);
        return format === 'wav' && codec === 'pcm_s16le';
      },
      SetRenderSettings: async (settings) => {
        fs.writeFileSync(path.join(settings.TargetDir, `${settings.CustomName}.wav`), '');
        return true;
      },
      AddRenderJob: async () => 'job-1',
      StartRendering: async () => true,
      GetRenderJobStatus: async () => ({ JobStatus: 'Complete' }),
    };
    const output = await renderTimelineAudio(project, { GetName: async () => 'Timeline 1' });
    assert.match(output, /\.wav$/);
    assert.deepEqual(calls.find((call) => call[0] === 'set'), ['set', 'wav', 'pcm_s16le']);
  } finally {
    fs.rmSync(temporaryRoot, { recursive: true, force: true });
  }
});

test('render format selection falls back to display names for older Resolve versions', async () => {
  const calls = [];
  const project = {
    GetRenderCodecs: async (format) => {
      calls.push(['codecs', format]);
      return { 'Linear PCM': 'pcm_s16le' };
    },
    SetCurrentRenderFormatAndCodec: async (format, codec) => {
      calls.push(['set', format, codec]);
      return format === 'Wave' && codec === 'Linear PCM';
    },
  };
  const selected = await setRenderFormatAndCodec(project, {
    candidates: ['wav', 'Wave'],
  }, /pcm|linear\s*pcm/i);
  assert.equal(selected, true);
  assert.deepEqual(calls.at(-1), ['set', 'Wave', 'Linear PCM']);
});

test('render format selection accepts formats with no selectable codec', async () => {
  const calls = [];
  const project = {
    GetRenderCodecs: async (format) => {
      calls.push(['codecs', format]);
      return {};
    },
    SetCurrentRenderFormatAndCodec: async (format, codec) => {
      calls.push(['set', format, codec]);
      return format === 'wav' && codec === '';
    },
  };
  const selected = await setRenderFormatAndCodec(project, {
    candidates: ['wav', 'Wave'],
  }, /pcm|linear\s*pcm/i);
  assert.equal(selected, true);
  assert.deepEqual(calls.at(-1), ['set', 'wav', '']);
});

test('WAV format selection falls back to Resolve audio-only preset when direct selection is rejected', async () => {
  const calls = [];
  const project = {
    LoadRenderPreset: async (name) => {
      calls.push(['preset', name]);
      return name === '纯音频';
    },
    GetCurrentRenderFormatAndCodec: async () => ({ format: 'wav', codec: '' }),
  };
  const loaded = await loadWaveAudioPreset(project, { candidates: ['wav', 'Wave'] });
  assert.equal(loaded, true);
  assert.deepEqual(calls, [['preset', '纯音频']]);
});

test('WAV preset fallback enumerates localized presets via GetRenderPresetList', async () => {
  const calls = [];
  const project = {
    GetRenderPresetList: async () => ['Custom', '仅音频'],
    LoadRenderPreset: async (name) => {
      calls.push(['preset', name]);
      return name === '仅音频';
    },
    GetCurrentRenderFormatAndCodec: async () => ({ format: 'wav', codec: '' }),
  };
  const loaded = await loadWaveAudioPreset(project, { candidates: ['wav', 'Wave'] });
  assert.equal(loaded, true);
  assert.deepEqual(calls.at(-1), ['preset', '仅音频']);
});

test('audio rendering falls back to audio-only MP4 when Wave cannot be selected', async () => {
  const temporaryRoot = fs.mkdtempSync(path.join(os.tmpdir(), 'duanju-qc-render-'));
  const calls = [];
  try {
    const { renderTimelineAudio } = createRenderers(() => temporaryRoot);
    const project = {
      SetCurrentTimeline: async () => true,
      SetCurrentRenderMode: async () => true,
      GetRenderFormats: async () => ({ Wave: 'wav', MP4: 'mp4' }),
      GetRenderCodecs: async () => ({}),
      SetCurrentRenderFormatAndCodec: async (format, codec) => {
        calls.push(['set', format, codec]);
        return format === 'MP4';
      },
      GetCurrentRenderFormatAndCodec: async () => ({ format: 'Custom', codec: '' }),
      LoadRenderPreset: async () => false,
      SetRenderSettings: async (settings) => {
        calls.push(['settings', settings]);
        fs.writeFileSync(path.join(settings.TargetDir, `${settings.CustomName}.mp4`), '');
        return true;
      },
      AddRenderJob: async () => 'job-1',
      StartRendering: async () => true,
      GetRenderJobStatus: async () => ({ JobStatus: 'Complete' }),
    };
    const output = await renderTimelineAudio(project, { GetName: async () => 'Timeline 1' });
    assert.match(output, /\.mp4$/);
    const settings = calls.find((call) => call[0] === 'settings')[1];
    assert.equal(settings.ExportVideo, false);
    assert.equal(settings.ExportAudio, true);
    assert.equal(settings.AudioCodec, 'aac');
  } finally {
    fs.rmSync(temporaryRoot, { recursive: true, force: true });
  }
});

test('audio rendering completes on localized job status once the output file exists', async () => {
  const temporaryRoot = fs.mkdtempSync(path.join(os.tmpdir(), 'duanju-qc-render-'));
  try {
    const { renderTimelineAudio } = createRenderers(() => temporaryRoot);
    const project = {
      SetCurrentTimeline: async () => true,
      SetCurrentRenderMode: async () => true,
      GetRenderFormats: async () => ({ Wave: 'wav' }),
      GetRenderCodecs: async () => ({ 'Linear PCM': 'pcm_s16le' }),
      SetCurrentRenderFormatAndCodec: async () => true,
      GetCurrentRenderFormatAndCodec: async () => ({ format: 'Custom', codec: '' }),
      LoadRenderPreset: async () => false,
      SetRenderSettings: async (settings) => {
        fs.writeFileSync(path.join(settings.TargetDir, `${settings.CustomName}.wav`), '');
        return true;
      },
      AddRenderJob: async () => 'job-1',
      StartRendering: async () => true,
      GetRenderJobStatus: async () => ({ JobStatus: '完成', CompletionPercentage: 100 }),
    };
    const output = await renderTimelineAudio(project, { GetName: async () => 'Timeline 1' });
    assert.match(output, /\.wav$/);
  } finally {
    fs.rmSync(temporaryRoot, { recursive: true, force: true });
  }
});

test('audio rendering completes when job status stays Rendering but the file stops growing', async () => {
  const temporaryRoot = fs.mkdtempSync(path.join(os.tmpdir(), 'duanju-qc-render-'));
  try {
    const { renderTimelineAudio } = createRenderers(() => temporaryRoot);
    const project = {
      SetCurrentTimeline: async () => true,
      SetCurrentRenderMode: async () => true,
      GetRenderFormats: async () => ({ Wave: 'wav' }),
      GetRenderCodecs: async () => ({ 'Linear PCM': 'pcm_s16le' }),
      SetCurrentRenderFormatAndCodec: async () => true,
      GetCurrentRenderFormatAndCodec: async () => ({ format: 'Custom', codec: '' }),
      LoadRenderPreset: async () => false,
      SetRenderSettings: async (settings) => {
        fs.writeFileSync(path.join(settings.TargetDir, `${settings.CustomName}.wav`), '');
        return true;
      },
      AddRenderJob: async () => 'job-1',
      StartRendering: async () => true,
      GetRenderJobStatus: async () => ({ JobStatus: 'Rendering', CompletionPercentage: 50 }),
    };
    const output = await renderTimelineAudio(project, { GetName: async () => 'Timeline 1' });
    assert.match(output, /\.wav$/);
  } finally {
    fs.rmSync(temporaryRoot, { recursive: true, force: true });
  }
});

test('project cache directory resolves from the media pool root clip path', async () => {
  const project = {
    GetMediaPool: async () => ({
      GetRootFolder: async () => ({
        GetClipList: async () => [{ GetClipProperty: async (key) => (key === 'Path' ? 'D:/media/footage/01.mp4' : '') }],
      }),
    }),
  };
  assert.equal(await resolveProjectCacheDirectory(project), path.join('D:/media/footage', 'duanju-qc-cache'));
});

test('project cache directory falls back to null when no media path is available', async () => {
  const project = {
    GetMediaPool: async () => ({ GetRootFolder: async () => ({ GetClipList: async () => [] }) }),
  };
  assert.equal(await resolveProjectCacheDirectory(project), null);
});

test('audio rendering switches to the requested timeline before rendering', async () => {
  const temporaryRoot = fs.mkdtempSync(path.join(os.tmpdir(), 'duanju-qc-render-'));
  const calls = [];
  try {
    const { renderTimelineAudio } = createRenderers(() => temporaryRoot);
    const timeline = { GetName: async () => 'Timeline 2' };
    const project = {
      SetCurrentTimeline: async (target) => { calls.push(['set-current-timeline', target]); return true; },
      SetCurrentRenderMode: async () => true,
      GetRenderFormats: async () => ({ Wave: 'wav' }),
      GetRenderCodecs: async () => ({ 'Linear PCM': 'pcm_s16le' }),
      SetCurrentRenderFormatAndCodec: async () => true,
      GetCurrentRenderFormatAndCodec: async () => ({ format: 'Custom', codec: '' }),
      LoadRenderPreset: async () => false,
      SetRenderSettings: async (settings) => {
        fs.writeFileSync(path.join(settings.TargetDir, `${settings.CustomName}.wav`), '');
        return true;
      },
      AddRenderJob: async () => 'job-1',
      StartRendering: async () => true,
      GetRenderJobStatus: async () => ({ JobStatus: 'Complete' }),
    };
    await renderTimelineAudio(project, timeline);
    assert.deepEqual(calls, [['set-current-timeline', timeline]]);
  } finally {
    fs.rmSync(temporaryRoot, { recursive: true, force: true });
  }
});

test('audio rendering aborts when Resolve refuses to switch the current timeline', async () => {
  const temporaryRoot = fs.mkdtempSync(path.join(os.tmpdir(), 'duanju-qc-render-'));
  try {
    const { renderTimelineAudio } = createRenderers(() => temporaryRoot);
    const project = {
      SetCurrentTimeline: async () => true,
      GetCurrentTimeline: async () => ({ GetName: async () => 'other' }),
      SetCurrentRenderMode: async () => true,
      GetRenderFormats: async () => ({ Wave: 'wav' }),
    };
    await assert.rejects(
      renderTimelineAudio(project, { GetName: async () => 'target' }),
      /Resolve 未按请求切换当前时间线/,
    );
  } finally {
    fs.rmSync(temporaryRoot, { recursive: true, force: true });
  }
});

test('audio rendering stops and reports cancellation when requested', async () => {
  const temporaryRoot = fs.mkdtempSync(path.join(os.tmpdir(), 'duanju-qc-render-'));
  const calls = [];
  let cancelled = false;
  try {
    const { renderTimelineAudio } = createRenderers(() => temporaryRoot, { isCancelled: () => cancelled });
    const project = {
      SetCurrentTimeline: async () => true,
      SetCurrentRenderMode: async () => true,
      GetRenderFormats: async () => ({ Wave: 'wav' }),
      GetRenderCodecs: async () => ({ 'Linear PCM': 'pcm_s16le' }),
      SetCurrentRenderFormatAndCodec: async () => true,
      GetCurrentRenderFormatAndCodec: async () => ({ format: 'Custom', codec: '' }),
      LoadRenderPreset: async () => false,
      SetRenderSettings: async (settings) => {
        fs.writeFileSync(path.join(settings.TargetDir, `${settings.CustomName}.wav`), '');
        return true;
      },
      AddRenderJob: async () => 'job-1',
      StartRendering: async () => true,
      GetRenderJobStatus: async () => ({ JobStatus: 'Rendering' }),
      StopRendering: async () => { calls.push('stop'); return true; },
    };
    cancelled = true;
    await assert.rejects(renderTimelineAudio(project, { GetName: async () => 'Timeline 1' }), /操作已取消/);
    assert.ok(calls.includes('stop'));
  } finally {
    fs.rmSync(temporaryRoot, { recursive: true, force: true });
  }
});

test('audio rendering defaults to the project cache directory when no output directory is given', async () => {
  const temporaryRoot = fs.mkdtempSync(path.join(os.tmpdir(), 'duanju-qc-render-'));
  let targetDir = '';
  try {
    const { renderTimelineAudio } = createRenderers(() => temporaryRoot);
    const project = {
      GetMediaPool: async () => ({
        GetRootFolder: async () => ({
          GetClipList: async () => [{ GetClipProperty: async (key) => (key === 'Path' ? path.join(temporaryRoot, 'media', 'clip.mp4') : '') }],
        }),
      }),
      SetCurrentTimeline: async () => true,
      SetCurrentRenderMode: async () => true,
      GetRenderFormats: async () => ({ Wave: 'wav' }),
      GetRenderCodecs: async () => ({ 'Linear PCM': 'pcm_s16le' }),
      SetCurrentRenderFormatAndCodec: async () => true,
      GetCurrentRenderFormatAndCodec: async () => ({ format: 'Custom', codec: '' }),
      LoadRenderPreset: async () => false,
      SetRenderSettings: async (settings) => {
        targetDir = settings.TargetDir;
        fs.writeFileSync(path.join(settings.TargetDir, `${settings.CustomName}.wav`), '');
        return true;
      },
      AddRenderJob: async () => 'job-1',
      StartRendering: async () => true,
      GetRenderJobStatus: async () => ({ JobStatus: 'Complete' }),
    };
    await renderTimelineAudio(project, { GetName: async () => 'Timeline 1' });
    assert.equal(targetDir, path.join(temporaryRoot, 'media', 'duanju-qc-cache'));
  } finally {
    fs.rmSync(temporaryRoot, { recursive: true, force: true });
  }
});

test('WAV format selection accepts an already configured Wave render state', async () => {
  const calls = [];
  const project = {
    GetCurrentRenderFormatAndCodec: async () => ({ format: 'Wave', codec: 'Linear PCM' }),
    SetCurrentRenderFormatAndCodec: async (...args) => {
      calls.push(args);
      return false;
    },
  };
  const selected = await setRenderFormatAndCodec(project, {
    candidates: ['wav', 'Wave'],
  }, /pcm|linear\s*pcm/i);
  assert.equal(selected, true);
  assert.deepEqual(calls, []);
});

test('render waits for Resolve to report idle even when the output file already exists', async () => {
  const temporaryRoot = fs.mkdtempSync(path.join(os.tmpdir(), 'duanju-qc-render-'));
  let busyCalls = 0;
  try {
    const { renderTimelineAudio } = createRenderers(() => temporaryRoot);
    const project = {
      SetCurrentTimeline: async () => true,
      IsRenderingInProgress: async () => {
        busyCalls += 1;
        return busyCalls >= 2 && busyCalls <= 3;
      },
      SetCurrentRenderMode: async () => true,
      GetRenderFormats: async () => ({ Wave: 'wav' }),
      GetRenderCodecs: async () => ({ 'Linear PCM': 'pcm_s16le' }),
      SetCurrentRenderFormatAndCodec: async () => true,
      GetCurrentRenderFormatAndCodec: async () => ({ format: 'Custom', codec: '' }),
      LoadRenderPreset: async () => false,
      SetRenderSettings: async (settings) => {
        fs.writeFileSync(path.join(settings.TargetDir, `${settings.CustomName}.wav`), 'finished');
        return true;
      },
      AddRenderJob: async () => 'job-1',
      StartRendering: async () => true,
      GetRenderJobStatus: async () => ({ JobStatus: 'Complete' }),
    };
    await renderTimelineAudio(project, { GetName: async () => 'Timeline 1' });
    assert.ok(busyCalls >= 4, `expected idle polling after output creation, got ${busyCalls} calls`);
  } finally {
    fs.rmSync(temporaryRoot, { recursive: true, force: true });
  }
});
