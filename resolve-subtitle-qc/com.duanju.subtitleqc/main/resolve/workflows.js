"use strict";

async function validateTimelineIdentity(timeline, { timelineName, timelineUniqueId } = {}, fallbackName = '') {
  const actualName = String(await timeline.GetName() || fallbackName);
  if (timelineName && timelineName !== actualName) {
    throw new Error(`目标时间线名称已由「${timelineName}」变为「${actualName}」，请刷新时间线列表后再试。`);
  }
  if (timelineUniqueId) {
    const actualId = String(await timeline.GetUniqueId?.() || '');
    if (actualId !== timelineUniqueId) {
      throw new Error(`无法确认「${actualName}」是原目标时间线，请检查 Resolve 项目和时间线。`);
    }
  }
  return actualName;
}

function createResolveWorkflows({ currentProject, renderTimelineAudio, path, fs, isCancelled = () => false }) {
  function serviceUrl(value) { return String(value || 'http://127.0.0.1:8863').replace(/\/$/, ''); }
  function headers(token) { return token ? { Authorization: `Bearer ${token}` } : {}; }
  // A hanging submission must not block the batch loop for tens of minutes.
  async function postForm(url, init, timeoutMs = 120000) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), timeoutMs);
    const cancelPoll = setInterval(() => { if (isCancelled()) controller.abort(); }, 400);
    try {
      return await fetch(url, { ...init, signal: controller.signal });
    } catch (error) {
      if (controller.signal.aborted && isCancelled()) throw new Error('操作已取消。');
      throw error;
    } finally {
      clearTimeout(timer);
      clearInterval(cancelPoll);
    }
  }
  function audioMime(filePath) { return String(path.extname(filePath)).toLowerCase() === '.mp4' ? 'audio/mp4' : 'audio/wav'; }


  async function submitTimelineAsr(_event, options = {}) {
    const useScript = options.scriptEpisodeId != null;
    const scriptEpisodeId = Number(options.scriptEpisodeId);
    if (useScript && (!Number.isInteger(scriptEpisodeId) || scriptEpisodeId <= 0)) {
      throw new Error('请选择与时间线关联的剧本分集。');
    }
    const language = String(options.language || '').trim();
    if (!useScript && !language) throw new Error('请选择识别语言。');

    const timelineIndex = Number(options.timelineIndex);
    const hasTimelineIndex = Number.isInteger(timelineIndex) && timelineIndex > 0;
    if (!useScript && !hasTimelineIndex) throw new Error('请选择有效的目标时间线。');
    const project = await currentProject();
    const timeline = hasTimelineIndex
      ? await project.GetTimelineByIndex(timelineIndex)
      : await project.GetCurrentTimeline();
    if (!timeline) throw new Error('请选择有效的目标时间线。');
    const timelineName = await validateTimelineIdentity(timeline, options, `Timeline ${hasTimelineIndex ? timelineIndex : ''}`);
    if (isCancelled()) throw new Error('操作已取消。');
    const audioPath = await renderTimelineAudio(project, timeline, String(options.outputDir || '').trim() || undefined);
    try {
      if (isCancelled()) throw new Error('操作已取消。');
      const form = new FormData();
      form.set('video', new Blob([fs.readFileSync(audioPath)], { type: audioMime(audioPath) }), path.basename(audioPath));
      form.set('max_chars', String(Math.max(2, Math.min(30, Math.trunc(Number(options.maximum)) || 9))));
      form.set('timeline_name', timelineName);
      if (useScript) {
        form.set('script_episode_id', String(scriptEpisodeId));
        form.set('use_ai', 'true');
      } else {
        form.set('language', language);
      }
      const response = await postForm(`${serviceUrl(options.url)}/api/video-to-srt`, { method: 'POST', headers: headers(options.token), body: form });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(payload.detail || `ASR 提交失败（${response.status}）`);
      return { ...payload, timelineIndex: hasTimelineIndex ? timelineIndex : null, timelineName, ...(useScript ? { scriptEpisodeId } : {}) };
    } finally {
      fs.unlink(audioPath, () => {});
    }
  }

  async function submitTimelineVocalSeparation(_event, options = {}) {
    const project = await currentProject(); const timeline = await project.GetTimelineByIndex(Number(options.timelineIndex));
    if (!timeline) throw new Error('目标时间线不存在。');
    const audioPath = await renderTimelineAudio(project, timeline, String(options.outputDir || '').trim() || undefined);
    if (isCancelled()) throw new Error('操作已取消。');
    try {
      const form = new FormData(); form.set('video', new Blob([fs.readFileSync(audioPath)], { type: audioMime(audioPath) }), path.basename(audioPath));
      form.set('mode', String(options.mode || 'full_split')); form.set('model', String(options.model || 'htdemucs'));
      const response = await postForm(`${serviceUrl(options.url)}/api/separate-vocals`, { method: 'POST', headers: headers(options.token), body: form });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(payload.detail || `人声分离提交失败（${response.status}）`);
      return { ...payload, timeline: String(await timeline.GetName()) };
    } finally {
      // 渲染的整条时间线 WAV 仅用于提交，用完即删，避免每次操作泄漏上百 MB
      fs.unlink(audioPath, () => {});
    }
  }

  return { submitTimelineAsr, submitTimelineVocalSeparation };
}

module.exports = { createResolveWorkflows, validateTimelineIdentity };
