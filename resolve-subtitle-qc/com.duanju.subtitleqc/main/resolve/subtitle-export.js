"use strict";

const { getText, requestedTimelineIndexes } = require('./scan');

function pad(value, length = 2) { return String(Math.max(0, Math.floor(Number(value) || 0))).padStart(length, '0'); }

function srtTimestamp(frames, fps) {
  const milliseconds = Math.round((Math.max(0, Number(frames) || 0) / Math.max(1, Number(fps) || 24)) * 1000);
  const hours = Math.floor(milliseconds / 3600000);
  const minutes = Math.floor((milliseconds % 3600000) / 60000);
  const seconds = Math.floor((milliseconds % 60000) / 1000);
  return `${pad(hours)}:${pad(minutes)}:${pad(seconds)},${pad(milliseconds % 1000, 3)}`;
}

function safeFileName(value) {
  const cleaned = String(value || 'timeline').replace(/[<>:"/\\|?*\x00-\x1F]/g, '_').trim();
  return cleaned || 'timeline';
}

function toSrt(rows) {
  return rows.map((row, index) => `${index + 1}\r\n${srtTimestamp(row.startFrame, row.fps)} --> ${srtTimestamp(row.endFrame, row.fps)}\r\n${row.text}\r\n`).join('\r\n');
}

function createSubtitleExportOperations({ currentProject, fs, path, isCancelled = () => false }) {
  async function collectTimelineSubtitles(project, timelineIndex) {
    const timeline = await project.GetTimelineByIndex(Number(timelineIndex));
    if (!timeline) throw new Error(`时间线 #${timelineIndex} 不存在。`);
    const fps = Math.max(1, Math.round(Number.parseFloat(await timeline.GetSetting('timelineFrameRate')) || 24));
    const startFrame = Number(await timeline.GetStartFrame()) || 0;
    const rows = [];
    const trackCount = Number(await timeline.GetTrackCount('subtitle')) || 0;
    for (let trackIndex = 1; trackIndex <= trackCount; trackIndex += 1) {
      const items = await timeline.GetItemListInTrack('subtitle', trackIndex) || [];
      for (const item of items) {
        const text = (await getText(item)).trim();
        const start = Number(await item.GetStart());
        const end = Number(await item.GetEnd());
        if (!text || !Number.isFinite(start) || !Number.isFinite(end) || end <= start) continue;
        rows.push({ text, fps, startFrame: start - startFrame, endFrame: end - startFrame });
      }
    }
    rows.sort((left, right) => left.startFrame - right.startFrame || left.endFrame - right.endFrame);
    return { name: String(await timeline.GetName() || `Timeline ${timelineIndex}`), fps, durationFrames: Math.max(0, (Number(await timeline.GetEndFrame()) || startFrame) - startFrame), rows };
  }

  async function exportSubtitles(_event, options = {}) {
    const outputDirectory = String(options.outputDirectory || '').trim();
    if (!outputDirectory) throw new Error('请选择字幕导出目录。');
    const project = await currentProject();
    const timelineIndexes = requestedTimelineIndexes(options, Number(await project.GetTimelineCount()) || 0);
    if (!timelineIndexes.length) throw new Error('当前项目没有可导出的时间线。');
    const timelines = [];
    for (const index of timelineIndexes) {
      if (isCancelled()) throw new Error('操作已取消。');
      timelines.push(await collectTimelineSubtitles(project, index));
    }
    fs.mkdirSync(outputDirectory, { recursive: true });
    const files = [];
    if (options.merge) {
      let offsetSeconds = 0; const rows = [];
      for (const timeline of timelines) {
        rows.push(...timeline.rows.map((row) => ({
          ...row, fps: 1000,
          startFrame: Math.round((row.startFrame / row.fps + offsetSeconds) * 1000),
          endFrame: Math.round((row.endFrame / row.fps + offsetSeconds) * 1000),
        })));
        offsetSeconds += timeline.durationFrames / timeline.fps + 1;
      }
      const filePath = path.join(outputDirectory, '合并字幕.srt');
      fs.writeFileSync(filePath, '\uFEFF' + toSrt(rows), 'utf8');
      files.push({ timeline: '合并时间线', filePath, subtitles: rows.length });
    } else {
      for (const timeline of timelines) {
        const filePath = path.join(outputDirectory, `${safeFileName(timeline.name)}.srt`);
        fs.writeFileSync(filePath, '\uFEFF' + toSrt(timeline.rows), 'utf8');
        files.push({ timeline: timeline.name, filePath, subtitles: timeline.rows.length });
      }
    }
    return { outputDirectory, files, totalSubtitles: files.reduce((total, file) => total + file.subtitles, 0) };
  }

  return { exportSubtitles };
}

module.exports = { srtTimestamp, safeFileName, toSrt, createSubtitleExportOperations };
