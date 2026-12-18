"use strict";

async function countTimelineAudioItems(timeline) {
  const trackCount = Math.max(0, Number(await timeline.GetTrackCount('audio')) || 0);
  let itemCount = 0;
  for (let trackIndex = 1; trackIndex <= trackCount; trackIndex += 1) {
    itemCount += (await timeline.GetItemListInTrack('audio', trackIndex) || []).length;
  }
  return { trackCount, itemCount };
}

function createAudioOperations({
  getResolve,
  runResolveInput,
  delay = (milliseconds) => new Promise((resolve) => setTimeout(resolve, milliseconds)),
  maxAttempts = 2,
}) {
  async function normalizeTimelineAudio(project, timeline) {
    if (!project || !timeline) throw new Error('无法确定要归一化的时间线。');
    const timelineName = String(await timeline.GetName());
    const audio = await countTimelineAudioItems(timeline);
    if (!audio.itemCount) throw new Error(`时间线「${timelineName}」没有可归一化的音频片段。`);

    let lastError;
    for (let attempt = 1; attempt <= maxAttempts; attempt += 1) {
      try {
        if (!await project.SetCurrentTimeline(timeline)) {
          throw new Error(`无法切换到时间线「${timelineName}」。`);
        }
        const resolve = await getResolve();
        if (await resolve.OpenPage('edit') === false) {
          throw new Error('无法打开 Resolve 编辑页面。');
        }
        // Resolve needs a short settling period after a page/timeline switch;
        // without it the first shortcut can be delivered to the old page.
        await delay(350);
        const result = await runResolveInput('normalize_audio_zero', {
          expectedTimeline: timelineName,
          expectedAudioItems: audio.itemCount,
        });
        const current = await project.GetCurrentTimeline();
        const currentName = current ? String(await current.GetName()) : '';
        if (currentName !== timelineName) {
          throw new Error(`归一化后当前时间线变为「${currentName || '未知'}」。`);
        }
        if (!result.verified) throw new Error('Resolve 未确认归一化对话框已应用并关闭。');
        return {
          ok: true,
          timeline: timelineName,
          audioTracks: audio.trackCount,
          audioItems: audio.itemCount,
          attempt,
          verification: result.verification,
        };
      } catch (error) {
        lastError = error;
        if (attempt < maxAttempts) await delay(500);
      }
    }
    throw new Error(`时间线「${timelineName}」音频归一化失败（已重试 ${maxAttempts} 次）：${lastError?.message || lastError}`);
  }

  return { normalizeTimelineAudio };
}

module.exports = { countTimelineAudioItems, createAudioOperations };
