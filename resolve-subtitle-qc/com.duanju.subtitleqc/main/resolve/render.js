"use strict";

const fs = require('fs');
const path = require('path');

const delay = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const uniqueStrings = (values) => [...new Set(values
  .filter((value) => value !== null && value !== undefined && String(value).trim() !== '')
  .map((value) => String(value).trim()))];

function renderEntries(value) {
  if (Array.isArray(value)) return value.map((item) => [item, item]);
  if (!value || typeof value !== 'object') return [];
  return Object.entries(value);
}

function inferExtension(values, fallback) {
  for (const value of values) {
    const normalized = String(value || '').trim().toLowerCase().replace(/^\./, '');
    if (/\bwave?\b/.test(normalized)) return 'wav';
    if (/\bwav\b/.test(normalized)) return 'wav';
    if (/\bmp4\b/.test(normalized)) return 'mp4';
    if (/^[a-z0-9]{1,8}$/.test(normalized)) return normalized;
  }
  return fallback;
}

function findRenderFormat(formats, pattern, fallbackExtension) {
  const entry = renderEntries(formats).find(([label, identifier]) => (
    pattern.test(String(label || '')) || pattern.test(String(identifier || ''))
  ));
  if (!entry) return null;
  const [label, identifier] = entry;
  const labelText = String(label || '').trim();
  const identifierText = String(identifier || '').trim();
  return {
    label: labelText,
    identifier: identifierText || labelText,
    candidates: uniqueStrings([identifierText, labelText]),
    extension: inferExtension([identifierText, labelText], fallbackExtension),
  };
}

function orderCodecEntries(codecs, pattern) {
  return renderEntries(codecs)
    .map(([label, identifier], index) => ({ label, identifier, index }))
    .sort((left, right) => {
      const score = (entry) => {
        const label = String(entry.label || '');
        const identifier = String(entry.identifier || '');
        const matches = pattern.test(label) || pattern.test(identifier);
        return (matches ? 0 : 10) + (identifier.trim() ? 0 : 1);
      };
      return score(left) - score(right) || left.index - right.index;
    });
}

async function setRenderFormatAndCodec(project, format, codecPattern) {
  const isWaveFormat = format.candidates.some((candidate) => /wave|wav/i.test(String(candidate)));
  // Resolve 21 exposes Wave in GetRenderFormats(), but rejects every direct
  // SetCurrentRenderFormatAndCodec() call for it. If the Deliver page (or a
  // previously loaded preset) is already on Wave, keep that valid state and
  // do not ask the broken API setter to select it again.
  if (isWaveFormat && await isCurrentWaveFormat(project, format)) return true;
  if (isWaveFormat && await loadWaveAudioPreset(project, format)) return true;

  const attempts = [];
  const seen = new Set();
  const addAttempt = (formatCandidate, codecCandidate) => {
    const key = `${formatCandidate}\u0000${codecCandidate}`;
    if (seen.has(key)) return;
    seen.add(key);
    attempts.push([formatCandidate, codecCandidate]);
  };

  for (const formatCandidate of format.candidates) {
    let codecs;
    try {
      codecs = await project.GetRenderCodecs(formatCandidate);
    } catch (_) {
      continue;
    }
    const codecEntries = orderCodecEntries(codecs, codecPattern);
    if (!codecEntries.length) {
      // Resolve returns an empty codec map for formats such as WAV. Those
      // formats still require an explicit format selection with no codec.
      addAttempt(formatCandidate, '');
    }
    for (const entry of codecEntries) {
      const label = String(entry.label || '').trim();
      const identifier = String(entry.identifier || '').trim();
      const codecCandidates = uniqueStrings([identifier, label]);
      if (!identifier) codecCandidates.push('');
      for (const codecCandidate of codecCandidates) addAttempt(formatCandidate, codecCandidate);
    }
  }

  for (const [formatCandidate, codecCandidate] of attempts) {
    try {
      if (await project.SetCurrentRenderFormatAndCodec(formatCandidate, codecCandidate)) return true;
    } catch (_) {
      // Some Resolve versions reject the display-name compatibility attempt.
    }
  }
  if (isWaveFormat) {
    if (await loadWaveAudioPreset(project, format)) return true;
  }
  return false;
}

async function isCurrentWaveFormat(project, waveFormat) {
  if (typeof project.GetCurrentRenderFormatAndCodec !== 'function') return false;
  try {
    const current = await project.GetCurrentRenderFormatAndCodec();
    const currentFormat = String(current?.format || '').trim();
    return waveFormat.candidates.some((candidate) => String(candidate).toLowerCase() === currentFormat.toLowerCase())
      || /wave|wav/i.test(currentFormat);
  } catch (_) {
    return false;
  }
}

async function listRenderPresetNames(project) {
  if (typeof project.GetRenderPresetList !== 'function') return [];
  try {
    const listed = await project.GetRenderPresetList();
    const values = Array.isArray(listed)
      ? listed
      : String(listed || '').split(/[\n,;]/);
    return uniqueStrings(values.map((item) => (
      typeof item === 'string'
        ? item
        : String(item?.name ?? item?.presetName ?? item?.Name ?? '')
    )));
  } catch (_) {
    return [];
  }
}

async function loadWaveAudioPreset(project, waveFormat) {
  if (typeof project.LoadRenderPreset !== 'function') return false;
  // Built-in Deliver presets are localized (纯音频 / 仅音频 / Audio Only), so
  // enumerate the real preset list when the API provides one and fuzzy-match
  // the audio-only preset instead of guessing names. Every candidate is
  // verified to land on the Wave format before being accepted.
  const audioLike = (await listRenderPresetNames(project))
    .filter((name) => /audio|音频|wave|wav/i.test(name))
    .sort((left, right) => left.length - right.length);
  const candidates = uniqueStrings(['纯音频', '仅音频', 'Audio Only', 'Pure Audio', ...audioLike]);
  for (const presetName of candidates) {
    let loaded = false;
    try {
      loaded = await project.LoadRenderPreset(presetName);
    } catch (_) {
      continue;
    }
    if (!loaded) continue;
    try {
      const current = await project.GetCurrentRenderFormatAndCodec();
      const currentFormat = String(current?.format || '').trim();
      if (waveFormat.candidates.some((candidate) => candidate === currentFormat) || /wave|wav/i.test(currentFormat)) return true;
    } catch (_) {
      // A successful preset load is still the best available fallback on older Resolve versions.
      return true;
    }
  }
  return false;
}

async function resolveProjectCacheDirectory(project) {
  try {
    const mediaPool = await project.GetMediaPool();
    const rootFolder = await mediaPool.GetRootFolder();
    const clips = await rootFolder.GetClipList();
    for (const clip of clips || []) {
      if (typeof clip?.GetClipProperty !== 'function') continue;
      let filePath = '';
      try {
        filePath = String(await clip.GetClipProperty('Path') || '').trim();
      } catch (_) {
        continue;
      }
      if (!filePath) {
        try {
          const snapshot = await clip.GetClipProperty();
          const pathKey = Object.keys(snapshot || {}).find((key) => /path|file|路径/i.test(key));
          filePath = String(snapshot?.[pathKey] || '').trim();
        } catch (_) {
          continue;
        }
      }
      if (/^[a-z]:[\\/]/i.test(filePath)) return path.join(path.dirname(filePath), 'duanju-qc-cache');
    }
  } catch (_) {
    // Fall back to the temporary directory when the project media folder is unavailable.
  }
  return null;
}

function createRenderers(getTempPath, { isCancelled = () => false } = {}) {
  let renderQueue = Promise.resolve();

  function runRenderExclusive(task) {
    const previous = renderQueue.catch(() => {});
    let release;
    const hold = new Promise((resolve) => { release = resolve; });
    renderQueue = previous.then(() => hold);
    return previous.then(async () => {
      try {
        return await task();
      } finally {
        release();
      }
    });
  }

  async function renderingState(project) {
    if (typeof project.IsRenderingInProgress !== 'function') return null;
    try {
      return Boolean(await project.IsRenderingInProgress());
    } catch (_) {
      return null;
    }
  }

  async function waitForRenderIdle(project, maxAttempts = 600) {
    for (let attempt = 0; attempt < maxAttempts; attempt += 1) {
      if (isCancelled()) {
        try { await project.StopRendering(); } catch (_) { /* best effort */ }
        throw new Error('操作已取消。');
      }
      const busy = await renderingState(project);
      if (busy !== true) return;
      await delay(1000);
    }
    throw new Error('Resolve 渲染任务仍在进行中，已等待超时。');
  }

  function isRenderBusyError(error) {
    return /rendering\s+is\s+still\s+in\s+progress|still\s+rendering|渲染.*进行|正在渲染/i.test(String(error?.message || error));
  }

  // Resolve only renders the current timeline. Switch first and verify the
  // switch actually took effect, so a silently ignored switch cannot produce
  // audio from the wrong timeline.
  async function switchCurrentTimeline(project, timeline) {
    let switched = false;
    for (let attempt = 0; attempt < 60 && !switched; attempt += 1) {
      try {
        await waitForRenderIdle(project, 3);
        if (!await project.SetCurrentTimeline(timeline)) throw new Error('无法切换到目标时间线。');
        switched = true;
      } catch (error) {
        if (!isRenderBusyError(error) || attempt === 59) throw error;
        await delay(1000);
      }
    }
    try {
      const current = await project.GetCurrentTimeline();
      const currentName = String(await current?.GetName?.() || '').trim();
      const targetName = String(await timeline.GetName?.() || '').trim();
      if (currentName && targetName && currentName !== targetName) {
        throw new Error(`Resolve 未按请求切换当前时间线（当前 ${currentName}，目标 ${targetName}），已中止渲染。`);
      }
    } catch (error) {
      if (error?.message?.includes('Resolve 未按请求切换')) throw error;
      // Versions without GetCurrentTimeline skip the verification.
    }
  }

  async function waitForRender(project, renderId, outputPath, maxAttempts, errorLabel) {
    let lastSize = -1;
    let stablePolls = 0;
    for (let attempt = 0; attempt < maxAttempts; attempt += 1) {
      if (isCancelled()) {
        try { await project.StopRendering(); } catch (_) { /* best effort */ }
        throw new Error('操作已取消。');
      }
      let info = null;
      try {
        info = await project.GetRenderJobStatus(renderId);
      } catch (_) {
        // Some Resolve versions reject status lookups for finished jobs.
      }
      const status = String(info?.JobStatus || '');
      if (/fail|cancel|error|错误|失败|取消|中断/i.test(status)) throw new Error(`${errorLabel}：${info?.JobStatus}`);
      const pending = /render|queue|progress|in progress|排队|渲染|进度/i.test(status);
      const busy = await renderingState(project);
      const size = fs.existsSync(outputPath) ? fs.statSync(outputPath).size : -1;
      if (size >= 0) {
        if (size === lastSize) stablePolls += 1;
        else stablePolls = 0;
      }
      lastSize = size;
      // The output file is the ground truth: it only appears once Resolve has
      // written it, while JobStatus strings vary across localized builds.
      const statusKnown = Boolean(status);
      const jobComplete = statusKnown ? (!pending || stablePolls >= 3) : stablePolls >= 3;
      const outputStable = stablePolls >= 3 || busy === false;
      if (size >= 0 && jobComplete && outputStable && busy !== true) return;
      await delay(1000);
    }
    throw new Error(`${errorLabel}：等待超时。`);
  }

  async function renderTimelineAudioUnsafe(project, timeline, outputDir) {
    // Resolve only renders the current timeline; switch before rendering so a
    // batch loop produces audio for each selected timeline, not the same one.
    await switchCurrentTimeline(project, timeline);
    const targetDir = outputDir || (await resolveProjectCacheDirectory(project)) || path.join(getTempPath(), 'duanju-qc-asr');
    fs.mkdirSync(targetDir, { recursive: true });
    const safeName = String(await timeline.GetName() || 'timeline').replace(/[<>:"/\\|?*]+/g, '_');
    const outputName = `${safeName}-${Date.now()}`;
    await project.SetCurrentRenderMode(1);
    const formats = await project.GetRenderFormats();
    const waveFormat = findRenderFormat(formats, /wave|wav/i, 'wav');
    const mp4Format = findRenderFormat(formats, /mp4/i, 'mp4');
    // Resolve 21 rejects the direct Wave setter, so rely on presets first;
    // when neither works, fall back to an audio-only MP4 render (AAC), which
    // the backend decodes with ffmpeg regardless of container.
    let renderFormat = null;
    if (waveFormat && await setRenderFormatAndCodec(project, waveFormat, /pcm|linear\s*pcm|uncompressed|wave/i)) {
      renderFormat = waveFormat;
    } else if (mp4Format && await setRenderFormatAndCodec(project, mp4Format, /h.?264|avc|aac/i)) {
      renderFormat = mp4Format;
    } else {
      throw new Error(waveFormat ? '无法设置 WAV 音频渲染格式。请在 Deliver 页手动选择 Wave 格式后重试。' : '当前 Resolve 未提供 WAV 渲染格式。');
    }
    const settings = { TargetDir: targetDir, CustomName: outputName, SelectAllFrames: true, ExportVideo: false, ExportAudio: true, AudioSampleRate: 48000, AudioBitDepth: 16 };
    if (renderFormat !== waveFormat) settings.AudioCodec = 'aac';
    if (!await project.SetRenderSettings(settings)) throw new Error('无法设置音频渲染参数。');
    const filePath = path.join(targetDir, `${outputName}.${renderFormat.extension}`);
    const renderId = await project.AddRenderJob();
    if (!renderId || !await project.StartRendering([renderId], false)) throw new Error('无法启动 Resolve 后台音频渲染。');
    await waitForRender(project, renderId, filePath, 1800, '音频渲染失败');
    if (!fs.existsSync(filePath)) throw new Error(`Resolve 已结束渲染，但未找到音频文件：${filePath}`);
    return filePath;
  }

  async function renderTimelineAudio(project, timeline, outputDir) {
    return runRenderExclusive(() => renderTimelineAudioUnsafe(project, timeline, outputDir));
  }

  return { renderTimelineAudio };
}

module.exports = { createRenderers, findRenderFormat, setRenderFormatAndCodec, loadWaveAudioPreset, resolveProjectCacheDirectory };
