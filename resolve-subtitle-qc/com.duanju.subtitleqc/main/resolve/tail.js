"use strict";

function createFreezeTailInTimeline({ getLastVideoItem, framesToTimecode, timecodeToFrames, isDropFrameTimecode = (timecode) => String(timecode || '').includes(';'), runResolveInput }) {
  return async function freezeTailInTimeline(project, timeline) {
    if (!await project.SetCurrentTimeline(timeline)) throw new Error('无法切换到尾帧目标时间线。');
    const last = await getLastVideoItem(timeline); if (!last) throw new Error('没有可冻结的视频片段。');
    if (last.end !== Number(await timeline.GetEndFrame())) throw new Error('末尾片段未与时间线结尾对齐。');
    const fps = Math.max(1, Math.round(Number.parseFloat(await timeline.GetSetting('timelineFrameRate')) || 24));
    const startTimecode = String(await timeline.GetStartTimecode() || '');
    const startTc = timecodeToFrames(startTimecode, fps); const timelineStart = Number(await timeline.GetStartFrame()) || 0;
    // 29.97/59.94 丢帧时间线按丢帧公式换算，避免每小时偏 108 帧
    await timeline.SetCurrentTimecode(framesToTimecode(startTc + last.end - timelineStart - 1, fps, isDropFrameTimecode(startTimecode)));
    await runResolveInput('freeze_tail_frame_two_seconds', { durationFrames: fps * 2 });
    const items = await timeline.GetItemListInTrack('video', last.trackIndex) || [];
    for (const item of items) if (Number(await item.GetStart()) === last.end - 1 && Number(await item.GetEnd()) - Number(await item.GetStart()) === fps * 2) return;
    throw new Error('尾帧命令已执行，但未验证到 2 秒冻结片段。');
  };
}

function createTailOperations({ currentProject, getLastVideoItem, framesToTimecode, timecodeToFrames, isDropFrameTimecode = (timecode) => String(timecode || '').includes(';'), runResolveInput, normalizeTimelineAudio, freezeTailInTimeline, yieldToEventLoop, isCancelled = () => false }) {
  async function freezeTailClip(_event, timelineIndex) {
    const project = await currentProject();
    const timeline = await project.GetTimelineByIndex(Number(timelineIndex));
    if (!timeline || !await project.SetCurrentTimeline(timeline)) throw new Error('无法切换到目标时间线。');
    const last = await getLastVideoItem(timeline);
    if (!last) throw new Error('目标时间线没有可冻结的视频片段。');
    const timelineEnd = Number(await timeline.GetEndFrame()) || 0;
    if (last.end !== timelineEnd) throw new Error('最末视频片段未与时间线结尾对齐；请先处理尾部空隙或叠加轨道，再执行冻结。');
    const fps = Math.max(1, Math.round(Number.parseFloat(await timeline.GetSetting('timelineFrameRate')) || 24));
    const startTimecode = String(await timeline.GetStartTimecode() || '');
    const startTc = timecodeToFrames(startTimecode, fps);
    const timelineStart = Number(await timeline.GetStartFrame()) || 0;
    // 29.97/59.94 丢帧时间线按丢帧公式换算，避免每小时偏 108 帧
    await timeline.SetCurrentTimecode(framesToTimecode(startTc + last.end - timelineStart - 1, fps, isDropFrameTimecode(startTimecode)));
    const targetStart = last.end - 1;
    const targetDuration = fps * 2;
    const result = await runResolveInput('freeze_tail_frame_two_seconds', { durationFrames: targetDuration });
    const updatedItems = await timeline.GetItemListInTrack('video', last.trackIndex) || [];
    let verifiedIndex = 0;
    for (let index = 0; index < updatedItems.length; index += 1) {
      const item = updatedItems[index];
      const start = Number(await item.GetStart());
      const end = Number(await item.GetEnd());
      if (start === targetStart && end - start === targetDuration) { verifiedIndex = index + 1; break; }
    }
    if (!verifiedIndex) throw new Error(`冻结命令已发送，但未验证到 V${last.trackIndex} 第 ${targetStart} 帧的 2 秒片段；请立即在 Resolve 中检查或撤销。`);
    return { timeline: String(await timeline.GetName()), trackIndex: last.trackIndex, itemIndex: verifiedIndex, frame: targetStart, durationFrames: targetDuration, auditNonce: result.nonce };
  }
  async function scanTailCoverage(_event, timelineIndex, seconds = 4) {
    const project = await currentProject();
    const timeline = await project.GetTimelineByIndex(Number(timelineIndex));
    if (!timeline) throw new Error('Target timeline does not exist.');
    const fps = Math.max(1, Math.round(Number.parseFloat(await timeline.GetSetting('timelineFrameRate')) || 24));
    const endFrame = Number(await timeline.GetEndFrame()) || 0;
    const startFrame = Math.max(Number(await timeline.GetStartFrame()) || 0, endFrame - Math.max(1, Number(seconds) || 4) * fps);
    const intervals = [];
    for (let track = 1; track <= Number(await timeline.GetTrackCount('video')) || 0; track += 1) for (const item of await timeline.GetItemListInTrack('video', track) || []) {
      const start = Number(await item.GetStart()); const end = Number(await item.GetEnd());
      if (end > start) intervals.push([Math.max(start, startFrame), Math.min(end, endFrame)]);
    }
    const covered = intervals.filter(([start, end]) => end > start).sort((left, right) => left[0] - right[0]);
    const gaps = []; let cursor = startFrame;
    for (const [start, end] of covered) { if (start > cursor) gaps.push({ startFrame: cursor, endFrame: start, duration: start - cursor }); cursor = Math.max(cursor, end); }
    if (cursor < endFrame) gaps.push({ startFrame: cursor, endFrame, duration: endFrame - cursor });
    const last = await getLastVideoItem(timeline);
    const lastItem = last ? { itemIndex: last.itemIndex, trackIndex: last.trackIndex, start: last.start, end: last.end, duration: last.duration, name: last.name } : null;
    return { timeline: String(await timeline.GetName()), timelineIndex: Number(timelineIndex), fps, startFrame, endFrame, seconds: (endFrame - startFrame) / fps, emptyRanges: gaps, lastItem };
  }

  async function batchProcessTimelines(_event, action, timelineIndexes = []) {
    const project = await currentProject();
    const allowed = new Set(['scene-cuts', 'normalize', 'tail-frame']);
    if (!allowed.has(action)) throw new Error('Unsupported batch operation.');
    const indexes = [...new Set((timelineIndexes || []).map(Number).filter((index) => Number.isInteger(index) && index > 0))];
    if (!indexes.length) throw new Error('Select at least one timeline.');
    const results = [];
    let cancelled = false;
    for (const index of indexes) {
      if (isCancelled()) { cancelled = true; break; }
      const timeline = await project.GetTimelineByIndex(index);
      if (!timeline) { results.push({ index, name: `#${index}`, ok: false, error: 'Timeline does not exist.' }); continue; }
      const name = String(await timeline.GetName());
      try {
        if (!await project.SetCurrentTimeline(timeline)) throw new Error('Unable to switch timeline.');
        if (action === 'scene-cuts') { if (!await timeline.DetectSceneCuts()) throw new Error('Scene detection did not start.'); }
        else if (action === 'normalize') {
          const normalizeResult = normalizeTimelineAudio
            ? await normalizeTimelineAudio(project, timeline)
            : await runResolveInput('normalize_audio_zero');
          results.push({ index, name, ok: true, normalize: normalizeResult });
          await yieldToEventLoop();
          continue;
        }
        else await freezeTailInTimeline(project, timeline);
        results.push({ index, name, ok: true });
      } catch (error) { results.push({ index, name, ok: false, error: error.message || String(error) }); }
      await yieldToEventLoop();
    }
    return { action, results, cancelled };
  }
  return { freezeTailClip, scanTailCoverage, batchProcessTimelines };
}

module.exports = { createFreezeTailInTimeline, createTailOperations };
