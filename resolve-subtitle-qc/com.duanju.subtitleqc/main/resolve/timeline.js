"use strict";

function createTimelineOperations(currentProject, { framesToTimecode, timecodeToFrames, isDropFrameTimecode = (timecode) => String(timecode || '').includes(';') } = {}) {
  function formatDuration(frameCount, fps) {
    const frames = Math.max(0, Math.round(Number(frameCount) || 0));
    const frameRate = Math.max(1, Math.round(Number(fps) || 24));
    const totalSeconds = Math.floor(frames / frameRate);
    const hours = Math.floor(totalSeconds / 3600);
    const minutes = Math.floor((totalSeconds % 3600) / 60);
    const seconds = totalSeconds % 60;
    const remainder = frames % frameRate;
    return [hours, minutes, seconds, remainder].map((value) => String(value).padStart(2, '0')).join(':');
  }

  async function listSummaries() {
    const project = await currentProject();
    const count = await project.GetTimelineCount();
    const timelines = [];
    for (let index = 1; index <= count; index += 1) {
      const timeline = await project.GetTimelineByIndex(index);
      if (!timeline) continue;
      const fps = Math.max(1, Math.round(Number.parseFloat(await timeline.GetSetting('timelineFrameRate')) || 24));
      const startFrame = Number(await timeline.GetStartFrame()) || 0;
      const endFrame = Number(await timeline.GetEndFrame()) || 0;
      const width = Number(await timeline.GetSetting('timelineResolutionWidth')) || 0;
      const height = Number(await timeline.GetSetting('timelineResolutionHeight')) || 0;
      const subtitleTracks = Number(await timeline.GetTrackCount('subtitle')) || 0;
      let subtitleItems = 0;
      for (let trackIndex = 1; trackIndex <= subtitleTracks; trackIndex += 1) {
        subtitleItems += (await timeline.GetItemListInTrack('subtitle', trackIndex) || []).length;
      }
      timelines.push({
        index,
        uniqueId: typeof timeline.GetUniqueId === 'function' ? String(await timeline.GetUniqueId() || '') : '',
        name: String(await timeline.GetName() || `Timeline ${index}`),
        fps,
        startFrame,
        endFrame,
        resolution: width && height ? `${width} × ${height}` : '—',
        durationFrames: Math.max(0, endFrame - startFrame),
        duration: formatDuration(endFrame - startFrame, fps),
        videoTracks: Number(await timeline.GetTrackCount('video')) || 0,
        subtitleTracks,
        subtitleItems,
      });
    }
    return timelines;
  }

  async function getLastVideoItem(timeline) {
    const tracks = Number(await timeline.GetTrackCount('video')) || 0;
    let selected = null;
    for (let trackIndex = 1; trackIndex <= tracks; trackIndex += 1) {
      const items = await timeline.GetItemListInTrack('video', trackIndex) || [];
      for (let itemIndex = 0; itemIndex < items.length; itemIndex += 1) {
        const item = items[itemIndex];
        const start = Number(await item.GetStart());
        const end = Number(await item.GetEnd());
        if (!Number.isFinite(start) || !Number.isFinite(end) || end <= start) continue;
        if (!selected || end > selected.end || (end === selected.end && trackIndex > selected.trackIndex)) {
          selected = {
            item, itemIndex: itemIndex + 1, trackIndex, start, end,
            duration: Number(await item.GetDuration()) || end - start,
            name: String(await item.GetName() || ''),
          };
        }
      }
    }
    return selected;
  }

  async function jumpToSubtitle(_event, timelineIndex, frame) {
    const project = await currentProject();
    const timeline = await project.GetTimelineByIndex(Number(timelineIndex));
    if (!timeline || !await project.SetCurrentTimeline(timeline)) throw new Error('无法切换到目标时间线。');
    const fps = Math.max(1, Math.round(Number.parseFloat(await timeline.GetSetting('timelineFrameRate')) || 24));
    const startFrame = Number(await timeline.GetStartFrame()) || 0;
    const startTimecode = String(await timeline.GetStartTimecode() || '');
    const startTc = timecodeToFrames(startTimecode, fps);
    // 29.97/59.94 丢帧时间线按丢帧公式换算，避免跳转偏移
    return timeline.SetCurrentTimecode(framesToTimecode(startTc + Number(frame) - startFrame, fps, isDropFrameTimecode(startTimecode)));
  }

  return { jumpToSubtitle, listSummaries, getLastVideoItem };
}

module.exports = { createTimelineOperations };
