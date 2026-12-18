"use strict";

const { getText } = require('./scan');
const { safeFileName, toSrt } = require('./subtitle-export');
const { framesToTimecode, timecodeToFrames, isDropFrameTimecode } = require('./timecode');
const { validateTimelineIdentity } = require('./workflows');

function parseSrtCues(contents) {
  const source = String(contents || '').replace(/^\uFEFF/, '').replace(/\r\n?/g, '\n').trim();
  if (!source) return [];
  return source.split(/\n{2,}/).map((block) => {
    const lines = block.split('\n');
    const timeIndex = lines.findIndex((line) => line.includes('-->'));
    if (timeIndex < 0) return null;
    const text = lines.slice(timeIndex + 1).join('\n').trim();
    return text ? { text } : null;
  }).filter(Boolean);
}

function normalizedSubtitleText(value) {
  return String(value || '').replace(/<[^>]+>/g, '').replace(/\s+/g, '');
}

async function collectSubtitleRows(timeline) {
  const fps = Math.max(1, Math.round(Number.parseFloat(await timeline.GetSetting('timelineFrameRate')) || 24));
  const timelineStart = Number(await timeline.GetStartFrame()) || 0;
  const rows = [];
  const trackCount = Number(await timeline.GetTrackCount('subtitle')) || 0;
  for (let trackIndex = 1; trackIndex <= trackCount; trackIndex += 1) {
    const items = await timeline.GetItemListInTrack('subtitle', trackIndex) || [];
    for (const item of items) {
      const text = String(await getText(item) || '').trim();
      const start = Number(await item.GetStart());
      const end = Number(await item.GetEnd());
      if (text && Number.isFinite(start) && Number.isFinite(end) && end > start) {
        rows.push({ text, fps, startFrame: start - timelineStart, endFrame: end - timelineStart, item });
      }
    }
  }
  rows.sort((left, right) => left.startFrame - right.startFrame || left.endFrame - right.endFrame);
  return rows;
}

function createSubtitleImportOperations({
  currentProject,
  getResolve,
  directSubfolder,
  fs,
  path,
  getTempPath,
  runResolveInput,
  delay = (milliseconds) => new Promise((resolve) => setTimeout(resolve, milliseconds)),
}) {
  async function importMediaSubtitle(mediaPool, subtitlePath, folderName) {
    let currentFolder = null;
    try {
      // Resolve may reject this call after a page/timeline change. The old
      // folder is optional for this import, so continue when it is unavailable.
      currentFolder = await mediaPool.GetCurrentFolder();
    } catch (_) {}
    const root = await mediaPool.GetRootFolder();
    const targetFolder = await directSubfolder(root, folderName) || await mediaPool.AddSubFolder(root, folderName);
    if (!targetFolder) throw new Error(`无法创建媒体池「${folderName}」文件夹。`);
    try {
      if (!await mediaPool.SetCurrentFolder(targetFolder)) throw new Error(`无法打开媒体池「${folderName}」文件夹。`);
      const imported = await mediaPool.ImportMedia([subtitlePath]);
      if (!imported?.length) throw new Error('Resolve 未能将 SRT 导入媒体池。');
      return imported;
    } finally {
      if (currentFolder) {
        try { await mediaPool.SetCurrentFolder(currentFolder); } catch (_) {}
      }
    }
  }

  async function ensureSubtitleTrack(timeline) {
    const existingCount = Number(await timeline.GetTrackCount('subtitle')) || 0;
    if (existingCount > 0) return { created: false, trackCount: existingCount };
    if (typeof timeline.AddTrack !== 'function') {
      throw new Error('目标时间线没有字幕轨道，且当前 Resolve API 不支持创建字幕轨道');
    }
    if (await timeline.AddTrack('subtitle') === false) {
      throw new Error('无法为目标时间线创建字幕轨道');
    }
    for (let attempt = 0; attempt < 20; attempt += 1) {
      const trackCount = Number(await timeline.GetTrackCount('subtitle')) || 0;
      if (trackCount > 0) return { created: true, trackCount };
      await delay(100);
    }
    throw new Error('Resolve 创建字幕轨道后仍未找到字幕轨道');
  }

  async function waitForImportedItems(timeline, expectedCount) {
    for (let attempt = 0; attempt < 20; attempt += 1) {
      const tracks = Number(await timeline.GetTrackCount('subtitle')) || 0;
      for (let trackIndex = 1; trackIndex <= tracks; trackIndex += 1) {
        const items = await timeline.GetItemListInTrack('subtitle', trackIndex) || [];
        if (items.length === expectedCount) return { trackIndex, items };
      }
      await delay(250);
    }
    throw new Error(`字幕导入后未找到预期的 ${expectedCount} 条字幕。`);
  }

  async function clearTimelineSubtitles(timeline) {
    const rows = await collectSubtitleRows(timeline);
    if (rows.length && !await timeline.DeleteClips(rows.map((row) => row.item), false)) {
      throw new Error('无法清空目标时间线的原字幕。');
    }
    return rows;
  }

  async function focusSubtitleItem(timeline, item) {
    if (!item || typeof timeline.SetCurrentTimecode !== 'function') throw new Error('无法定位字幕条目以读取或应用字幕预设。');
    const absoluteFrame = Number(await item.GetStart());
    const timelineStart = Number(await timeline.GetStartFrame()) || 0;
    const fps = Math.max(1, Math.round(Number.parseFloat(await timeline.GetSetting('timelineFrameRate')) || 24));
    const startTimecode = String(await timeline.GetStartTimecode() || '');
    if (!Number.isFinite(absoluteFrame) || !startTimecode) throw new Error('无法取得字幕条目的时间码。');
    const startFrame = timecodeToFrames(startTimecode, fps);
    const targetTimecode = framesToTimecode(
      startFrame + absoluteFrame - timelineStart,
      fps,
      isDropFrameTimecode(startTimecode),
    );
    if (await timeline.SetCurrentTimecode(targetTimecode) === false) throw new Error('无法定位到字幕条目。');
  }

  async function resolveTargetTimeline(options = {}) {
    const timelineIndex = Number(options.timelineIndex);
    if (!Number.isInteger(timelineIndex) || timelineIndex < 1) throw new Error('请选择有效的目标时间线。');
    const project = await currentProject();
    const timeline = await project.GetTimelineByIndex(timelineIndex);
    if (!timeline) throw new Error('关联的目标时间线不存在。');
    const timelineName = await validateTimelineIdentity(timeline, options, `Timeline ${timelineIndex}`);
    return { project, timeline, timelineIndex, timelineName };
  }

  async function listSubtitlePresets(_event, options = {}) {
    if (typeof runResolveInput !== 'function') throw new Error('字幕预设读取 Helper 未配置。');
    const { project, timeline, timelineIndex, timelineName } = await resolveTargetTimeline(options);
    const originalTimeline = await project.GetCurrentTimeline();
    try {
      if (originalTimeline !== timeline && !await project.SetCurrentTimeline(timeline)) throw new Error('无法切换到目标时间线。');
      const resolve = await getResolve();
      if (await resolve.OpenPage('edit') === false) throw new Error('无法打开 Resolve 编辑页面。');
      const rows = await collectSubtitleRows(timeline);
      if (!rows.length) return { ok: true, timelineIndex, timelineName, presets: [], availability: 'no_subtitle_item' };
      await focusSubtitleItem(timeline, rows[0].item);
      const result = await runResolveInput('list_subtitle_presets');
      return {
        ok: true,
        timelineIndex,
        timelineName,
        presets: Array.isArray(result.presets) ? result.presets.map((preset) => String(preset || '').trim()).filter(Boolean) : [],
      };
    } finally {
      if (originalTimeline && originalTimeline !== timeline) {
        await project.SetCurrentTimeline(originalTimeline);
      }
    }
  }

  async function appendSrt(mediaPool, timeline, subtitlePath, cues, subtitleName) {
    const imported = await importMediaSubtitle(mediaPool, subtitlePath, subtitleName);
    if (!await mediaPool.AppendToTimeline(imported)) throw new Error('Resolve 未能把 SRT 放入当前时间线。');
    const verified = await waitForImportedItems(timeline, cues.length);
    const firstText = String(await getText(verified.items[0]) || '');
    const lastText = String(await getText(verified.items[verified.items.length - 1]) || '');
    if (
      normalizedSubtitleText(firstText) !== normalizedSubtitleText(cues[0].text)
      || normalizedSubtitleText(lastText) !== normalizedSubtitleText(cues[cues.length - 1].text)
    ) {
      throw new Error('字幕导入后的首尾文本与生成结果不一致。');
    }
    await timeline.SetTrackName('subtitle', verified.trackIndex, subtitleName);
    return verified;
  }

  async function importCorrectedSrt(_event, options = {}) {
    const subtitlePath = path.resolve(String(options.filePath || ''));
    if (path.extname(subtitlePath).toLowerCase() !== '.srt' || !fs.existsSync(subtitlePath)) {
      throw new Error('待导入的 SRT 文件不存在。');
    }
    const cues = parseSrtCues(fs.readFileSync(subtitlePath, 'utf8'));
    if (!cues.length) throw new Error('待导入的 SRT 没有有效字幕。');
    const subtitlePreset = String(options.subtitlePreset || '').trim();
    if (subtitlePreset.length > 200 || /[\u0000-\u001f\u007f]/.test(subtitlePreset)) throw new Error('字幕预设名称无效。');
    if (subtitlePreset && typeof runResolveInput !== 'function') throw new Error('字幕预设应用 Helper 未配置。');
    const { project, timeline, timelineIndex, timelineName } = await resolveTargetTimeline(options);
    const subtitleName = options.directTranscription === true ? '语音识别字幕' : 'AI校对字幕';

    const originalTimeline = await project.GetCurrentTimeline();
    const restoreOriginalTimeline = options.restoreOriginalTimeline !== false;
    const mediaPool = await project.GetMediaPool();
    const resolve = await getResolve();
    const backupRows = await collectSubtitleRows(timeline);
    const backupDir = path.join(getTempPath(), 'duanju-qc-asr', 'subtitle-backups');
    let backupPath = '';
    if (backupRows.length) {
      fs.mkdirSync(backupDir, { recursive: true });
      backupPath = path.join(backupDir, `${safeFileName(timelineName)}-${Date.now()}.srt`);
      fs.writeFileSync(backupPath, '\uFEFF' + toSrt(backupRows), 'utf8');
    }

    try {
      if (!await project.SetCurrentTimeline(timeline)) throw new Error('无法切换到目标时间线。');
      if (await resolve.OpenPage('edit') === false) throw new Error('无法打开 Resolve 编辑页面。');
      await timeline.SetCurrentTimecode(await timeline.GetStartTimecode());
      const subtitleTrack = await ensureSubtitleTrack(timeline);
      await clearTimelineSubtitles(timeline);
      const verified = await appendSrt(mediaPool, timeline, subtitlePath, cues, subtitleName);
      let presetApplied = false;
      if (subtitlePreset) {
        await focusSubtitleItem(timeline, verified.items[0]);
        const presetResult = await runResolveInput('apply_subtitle_preset', { presetName: subtitlePreset });
        presetApplied = presetResult.applied !== false;
      }
      return {
        ok: true,
        timelineIndex,
        timelineName,
        trackIndex: verified.trackIndex,
        subtitleCount: verified.items.length,
        subtitleTrackCreated: subtitleTrack.created,
        subtitlePreset,
        presetApplied,
        backupPath,
        verification: 'cue_count_and_boundary_text_match',
      };
    } catch (error) {
      if (backupPath) {
        try {
          await clearTimelineSubtitles(timeline);
          await appendSrt(mediaPool, timeline, backupPath, parseSrtCues(fs.readFileSync(backupPath, 'utf8')), subtitleName);
        } catch (_) {}
      }
      throw new Error(`${error.message || error}${backupPath ? `；原字幕备份：${backupPath}` : ''}`);
    } finally {
      if (restoreOriginalTimeline && originalTimeline && originalTimeline !== timeline) {
        await project.SetCurrentTimeline(originalTimeline);
      }
    }
  }

  return { importCorrectedSrt, listSubtitlePresets };
}

module.exports = {
  collectSubtitleRows,
  createSubtitleImportOperations,
  normalizedSubtitleText,
  parseSrtCues,
};
