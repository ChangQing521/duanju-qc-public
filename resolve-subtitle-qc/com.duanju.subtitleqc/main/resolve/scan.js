"use strict";

function countCharacters(text, ignorePunctuation) {
  const normalized = String(text || '').replace(/\s+/gu, '');
  return (ignorePunctuation ? normalized.replace(/[\p{P}\p{S}]/gu, '') : normalized).length;
}

function boundaryText(text) {
  return String(text || '').replace(/[\s\p{P}\p{S}]/gu, '');
}

function findBoundaryOverlap(previousText, currentText, maximumLength = 3) {
  const previous = boundaryText(previousText);
  const current = boundaryText(currentText);
  const limit = Math.min(Math.max(1, maximumLength), previous.length, current.length);
  for (let length = limit; length >= 1; length -= 1) {
    const overlap = previous.slice(-length);
    if (overlap === current.slice(0, length)) return overlap;
  }
  return '';
}

async function getText(item) {
  const name = await item.GetName();
  if (name && name !== 'Subtitle') return String(name);
  for (const key of ['Text', 'StyledText']) {
    try {
      const value = await item.GetProperty(key);
      if (value) return String(value);
    } catch (_) { /* unsupported property */ }
  }
  return String(name || '');
}

function requestedTimelineIndexes(options, availableCount) {
  const selected = [...new Set((options?.timelineIndexes || []).map(Number).filter((index) => Number.isInteger(index) && index >= 1 && index <= availableCount))];
  return selected.length ? selected : Array.from({ length: availableCount }, (_value, index) => index + 1);
}

function createScanOperations({ currentProject, framesToTimecode, timecodeToFrames, isDropFrameTimecode = (timecode) => String(timecode || '').includes(';'), sendProgress, yieldToEventLoop, yieldEveryItems = 40 }) {
  const state = { cancelRequested: false };
  const YIELD_EVERY_ITEMS = yieldEveryItems;
async function scanSubtitles(_event, options = {}) {
  state.cancelRequested = false;
  const maximum = Math.max(1, Number.parseInt(options.maximum, 10) || 9);
  const project = await currentProject();
  const timelineCount = await project.GetTimelineCount(); const timelineIndexes = requestedTimelineIndexes(options, timelineCount); const selectedTimelineCount = timelineIndexes.length;
  const rows = [];
  let total = 0;
  let totalTracks = 0;
  let processed = 0;
  const warnings = [];

  for (const timelineIndex of timelineIndexes) {
    if (state.cancelRequested) break;
    const timeline = await project.GetTimelineByIndex(timelineIndex);
    if (!timeline) continue;
    const timelineName = await timeline.GetName();
    sendProgress({ phase: 'timeline', timelineName, timelineIndex, timelineCount: selectedTimelineCount, processed, total });
    const trackCount = await timeline.GetTrackCount('subtitle');
    totalTracks += trackCount;
    const fps = Math.max(1, Math.round(Number.parseFloat(await timeline.GetSetting('timelineFrameRate')) || 24));
    const timelineStartFrame = Number(await timeline.GetStartFrame()) || 0;
    const timelineStartTimecode = String(await timeline.GetStartTimecode() || '');
    const timelineStartTc = timecodeToFrames(timelineStartTimecode, fps);
    const dropFrame = isDropFrameTimecode(timelineStartTimecode);
    for (let trackIndex = 1; trackIndex <= trackCount; trackIndex += 1) {
      const trackName = await timeline.GetTrackName('subtitle', trackIndex) || `字幕 ${trackIndex}`;
      const items = await timeline.GetItemListInTrack('subtitle', trackIndex) || [];
      for (let itemIndex = 0; itemIndex < items.length; itemIndex += 1) {
        if (state.cancelRequested) break;
        try {
          const item = items[itemIndex];
          const text = await getText(item);
          const count = countCharacters(text, options.ignorePunctuation);
          total += 1;
          if (count > maximum) {
            const startFrame = Number(await item.GetStart());
            const endFrame = Number(await item.GetEnd());
            rows.push({
              timeline: timelineName,
              timelineIndex,
              track: trackName,
              itemIndex: itemIndex + 1,
              startFrame,
              start: framesToTimecode(timelineStartTc + startFrame - timelineStartFrame, fps, dropFrame),
              end: framesToTimecode(timelineStartTc + endFrame - timelineStartFrame, fps, dropFrame),
              count,
              text,
            });
          }
        } catch (error) {
          warnings.push(`${timelineName} / ${trackName} / #${itemIndex + 1}: ${error.message || error}`);
        }
        processed += 1;
        if (processed % YIELD_EVERY_ITEMS === 0) {
          sendProgress({ phase: 'items', timelineName, timelineIndex, timelineCount: selectedTimelineCount, processed, total });
          await yieldToEventLoop();
        }
      }
    }
  }
  return { timelineCount: selectedTimelineCount, totalTracks, total, maximum, rows, warnings, cancelled: state.cancelRequested };
}
  async function scanSubtitleBoundaryRepeats(_event, options = {}) {
    state.cancelRequested = false;
    const project = await currentProject();
    const timelineCount = await project.GetTimelineCount();
    const timelineIndexes = requestedTimelineIndexes(options, timelineCount);
    const rows = []; const warnings = []; let total = 0; let totalTracks = 0; let processed = 0;

    for (const timelineIndex of timelineIndexes) {
      if (state.cancelRequested) break;
      const timeline = await project.GetTimelineByIndex(timelineIndex);
      if (!timeline) continue;
      const timelineName = await timeline.GetName();
      const trackCount = await timeline.GetTrackCount('subtitle');
      totalTracks += trackCount;
      const fps = Math.max(1, Math.round(Number.parseFloat(await timeline.GetSetting('timelineFrameRate')) || 24));
      const timelineStartFrame = Number(await timeline.GetStartFrame()) || 0;
      const timelineStartTimecode = String(await timeline.GetStartTimecode() || '');
      const timelineStartTc = timecodeToFrames(timelineStartTimecode, fps);
      const dropFrame = isDropFrameTimecode(timelineStartTimecode);
      for (let trackIndex = 1; trackIndex <= trackCount; trackIndex += 1) {
        const trackName = await timeline.GetTrackName('subtitle', trackIndex) || `字幕 ${trackIndex}`;
        const items = await timeline.GetItemListInTrack('subtitle', trackIndex) || [];
        let previous = null;
        for (let itemIndex = 0; itemIndex < items.length; itemIndex += 1) {
          if (state.cancelRequested) break;
          try {
            const item = items[itemIndex];
            const text = await getText(item);
            const startFrame = Number(await item.GetStart());
            const endFrame = Number(await item.GetEnd());
            const current = { text, startFrame, endFrame, itemIndex: itemIndex + 1 };
            total += 1;
            if (previous) {
              const overlap = findBoundaryOverlap(previous.text, current.text);
              if (overlap) rows.push({
                timeline: timelineName, timelineIndex, track: trackName, itemIndex: current.itemIndex,
                previousItemIndex: previous.itemIndex, startFrame: current.startFrame,
                start: framesToTimecode(timelineStartTc + current.startFrame - timelineStartFrame, fps, dropFrame),
                end: framesToTimecode(timelineStartTc + current.endFrame - timelineStartFrame, fps, dropFrame),
                overlap, count: overlap.length, previousText: previous.text, text: current.text,
              });
            }
            previous = current;
          } catch (error) { warnings.push(`${timelineName} / ${trackName} / #${itemIndex + 1}: ${error.message || error}`); }
          processed += 1;
          if (processed % YIELD_EVERY_ITEMS === 0) { sendProgress({ phase: 'items', timelineName, timelineIndex, timelineCount: timelineIndexes.length, processed, total }); await yieldToEventLoop(); }
        }
      }
    }
    return { timelineCount: timelineIndexes.length, totalTracks, total, rows, warnings, cancelled: state.cancelRequested };
  }
  async function scanOneFrameClips(_event, options = {}) {
    state.cancelRequested = false;
    const project = await currentProject();
    const timelineCount = await project.GetTimelineCount();
    const timelineIndexes = requestedTimelineIndexes(options, timelineCount);
    const rows = []; const warnings = [];
    let total = 0; let totalTracks = 0; let processed = 0;

    for (const timelineIndex of timelineIndexes) {
      if (state.cancelRequested) break;
      const timeline = await project.GetTimelineByIndex(timelineIndex);
      if (!timeline) continue;
      const timelineName = await timeline.GetName();
      sendProgress({ phase: 'timeline', timelineName, timelineIndex, timelineCount: timelineIndexes.length, processed, total });
      const trackCount = await timeline.GetTrackCount('video');
      totalTracks += trackCount;
      const fps = Math.max(1, Math.round(Number.parseFloat(await timeline.GetSetting('timelineFrameRate')) || 24));
      const timelineStartFrame = Number(await timeline.GetStartFrame()) || 0;
      const timelineStartTimecode = String(await timeline.GetStartTimecode() || '');
      const timelineStartTc = timecodeToFrames(timelineStartTimecode, fps);
      const dropFrame = isDropFrameTimecode(timelineStartTimecode);
      for (let trackIndex = 1; trackIndex <= trackCount; trackIndex += 1) {
        const trackName = await timeline.GetTrackName('video', trackIndex) || `Video ${trackIndex}`;
        const items = await timeline.GetItemListInTrack('video', trackIndex) || [];
        for (let itemIndex = 0; itemIndex < items.length; itemIndex += 1) {
          if (state.cancelRequested) break;
          try {
            const item = items[itemIndex]; const duration = Number(await item.GetDuration()); const startFrame = Number(await item.GetStart());
            total += 1;
            if (duration === 1) rows.push({ timeline: timelineName, timelineIndex, track: trackName, itemIndex: itemIndex + 1, startFrame, start: framesToTimecode(timelineStartTc + startFrame - timelineStartFrame, fps, dropFrame), end: framesToTimecode(timelineStartTc + startFrame + duration - timelineStartFrame, fps, dropFrame), duration, text: String(await item.GetName() || 'Unnamed clip') });
          } catch (error) { warnings.push(`${timelineName} / ${trackName} / #${itemIndex + 1}: ${error.message || error}`); }
          processed += 1;
          if (processed % YIELD_EVERY_ITEMS === 0) { sendProgress({ phase: 'items', timelineName, timelineIndex, timelineCount: timelineIndexes.length, processed, total }); await yieldToEventLoop(); }
        }
      }
    }
    return { type: 'one-frame', timelineCount: timelineIndexes.length, totalTracks, total, rows, warnings, cancelled: state.cancelRequested };
  }

  async function scanEmptyFrames(_event, options = {}) {
    state.cancelRequested = false;
    const project = await currentProject(); const timelineCount = await project.GetTimelineCount(); const timelineIndexes = requestedTimelineIndexes(options, timelineCount);
    const rows = []; const warnings = []; let total = 0; let totalTracks = 0; let processed = 0;
    for (const timelineIndex of timelineIndexes) {
      if (state.cancelRequested) break;
      const timeline = await project.GetTimelineByIndex(timelineIndex); if (!timeline) continue;
      const timelineName = await timeline.GetName(); sendProgress({ phase: 'timeline', timelineName, timelineIndex, timelineCount: timelineIndexes.length, processed, total });
      const trackCount = await timeline.GetTrackCount('video'); totalTracks += trackCount;
      const fps = Math.max(1, Math.round(Number.parseFloat(await timeline.GetSetting('timelineFrameRate')) || 24)); const timelineStartFrame = Number(await timeline.GetStartFrame()) || 0; const timelineEndFrame = Number(await timeline.GetEndFrame()) || timelineStartFrame; const timelineStartTimecode = String(await timeline.GetStartTimecode() || ''); const timelineStartTc = timecodeToFrames(timelineStartTimecode, fps); const dropFrame = isDropFrameTimecode(timelineStartTimecode); const intervals = [];
      for (let trackIndex = 1; trackIndex <= trackCount; trackIndex += 1) {
        const items = await timeline.GetItemListInTrack('video', trackIndex) || [];
        for (const item of items) {
          if (state.cancelRequested) break;
          try { const start = Number(await item.GetStart()); const end = Number(await item.GetEnd()); if (Number.isFinite(start) && Number.isFinite(end) && end > start) intervals.push([start, end]); } catch (error) { warnings.push(`${timelineName} / video track ${trackIndex}: ${error.message || error}`); }
          processed += 1;
          if (processed % YIELD_EVERY_ITEMS === 0) { sendProgress({ phase: 'items', timelineName, timelineIndex, timelineCount: timelineIndexes.length, processed, total }); await yieldToEventLoop(); }
        }
      }
      intervals.sort((left, right) => left[0] - right[0]); let cursor = timelineStartFrame;
      for (const [start, end] of intervals) {
        if (start > cursor) { const gapEnd = Math.min(start, timelineEndFrame); if (gapEnd > cursor) rows.push({ timeline: timelineName, timelineIndex, startFrame: cursor, start: framesToTimecode(timelineStartTc + cursor - timelineStartFrame, fps, dropFrame), end: framesToTimecode(timelineStartTc + gapEnd - timelineStartFrame, fps, dropFrame), duration: gapEnd - cursor, text: gapEnd - cursor === 1 ? 'Single-frame empty video' : 'Empty video range' }); }
        cursor = Math.max(cursor, end); if (cursor >= timelineEndFrame) break;
      }
      if (!state.cancelRequested && cursor < timelineEndFrame) rows.push({ timeline: timelineName, timelineIndex, startFrame: cursor, start: framesToTimecode(timelineStartTc + cursor - timelineStartFrame, fps, dropFrame), end: framesToTimecode(timelineStartTc + timelineEndFrame - timelineStartFrame, fps, dropFrame), duration: timelineEndFrame - cursor, text: timelineEndFrame - cursor === 1 ? 'Single-frame empty video' : 'Empty video range' });
      total += 1;
    }
    return { type: 'empty-frame', timelineCount: timelineIndexes.length, totalTracks, total, rows, warnings, cancelled: state.cancelRequested };
  }
  function cancelScan() { state.cancelRequested = true; return true; }
  return { scanSubtitles, scanSubtitleBoundaryRepeats, scanOneFrameClips, scanEmptyFrames, cancelScan };
}
module.exports = { countCharacters, boundaryText, findBoundaryOverlap, getText, requestedTimelineIndexes, createScanOperations };
