"use strict";

const VIDEO_EXTENSIONS = new Set(['.mp4', '.mov', '.mxf', '.avi', '.mkv', '.m4v', '.r3d', '.braw', '.webm']);
const defaultFolderName = async (folder) => String(await folder.GetName() || '');
const defaultNaturalSort = (left, right) => left.localeCompare(right, 'zh-CN', { numeric: true, sensitivity: 'base' });
const defaultEpisodeNumber = (name) => (String(name).match(/\d+/u) || [''])[0];

function createProjectOperations({ path, folderName = defaultFolderName, naturalSort = defaultNaturalSort, videoExtensions = VIDEO_EXTENSIONS }) {
  async function directSubfolder(folder, wantedName) {
    for (const child of await folder.GetSubFolderList() || []) if ((await folderName(child)) === wantedName) return child;
    return null;
  }

  async function videoClips(folder) {
    const clips = await folder.GetClipList() || [];
    const video = [];
    for (const clip of clips) {
      const properties = await clip.GetClipProperty() || {};
      const filePath = String(properties['File Path'] || properties.FilePath || '');
      const fileName = path.basename(filePath) || String(await clip.GetName() || '');
      if (!path.extname(fileName) || videoExtensions.has(path.extname(fileName).toLowerCase())) video.push({ clip, fileName });
    }
    video.sort((left, right) => naturalSort(left.fileName, right.fileName));
    return video.map(({ clip }) => clip);
  }

  async function findTimeline(project, name) {
    for (let index = 1; index <= await project.GetTimelineCount(); index += 1) {
      const timeline = await project.GetTimelineByIndex(index);
      if (timeline && String(await timeline.GetName()) === name) return timeline;
    }
    return null;
  }

  return { directSubfolder, videoClips, findTimeline };
}

function createProjectWorkflow({ currentProject, directSubfolder, videoClips, findTimeline, folderName = defaultFolderName, naturalSort = defaultNaturalSort, episodeNumber = defaultEpisodeNumber, yieldToEventLoop, runResolveInput, normalizeTimelineAudio, freezeTailInTimeline, isCancelled = () => false }) {
  async function projectInitializationPreflight(_event, options = {}) {
    const project = await currentProject();
    const allowedTemplates = new Map([['24p-横屏', 'landscape'], ['24p-竖屏', 'portrait']]);
    const fallbackTemplate = options.orientation === 'landscape' ? '24p-横屏' : '24p-竖屏';
    const templateName = String(options.templateName || fallbackTemplate);
    const orientation = allowedTemplates.get(templateName);
    if (!orientation) throw new Error('Template must be either 24p-横屏 or 24p-竖屏.');
    const fps = 24;
    const template = await findTimeline(project, templateName);
    if (!template) throw new Error(`Template timeline not found: ${templateName}`);
    const templateFps = Math.round(Number.parseFloat(await template.GetSetting('timelineFrameRate')) || 0);
    const width = Number(await template.GetSetting('timelineResolutionWidth')) || 0;
    const height = Number(await template.GetSetting('timelineResolutionHeight')) || 0;
    const expected = orientation === 'landscape' ? [1920, 1080] : [1080, 1920];
    const issues = [];
    if (templateFps !== fps) issues.push(`Template frame rate ${templateFps || 'unknown'} does not match ${fps} fps.`);
    if (width && height && (width !== expected[0] || height !== expected[1])) issues.push(`Template resolution ${width}x${height} does not match expected ${expected[0]}x${expected[1]}.`);
    const material = await directSubfolder(await (await project.GetMediaPool()).GetRootFolder(), '素材');
    if (!material) throw new Error('Media pool root is missing the 素材 folder.');
    const existing = new Set();
    for (let index = 1; index <= await project.GetTimelineCount(); index += 1) existing.add(String(await (await project.GetTimelineByIndex(index)).GetName()));
    const selectedMaterialFolderNames = new Set((options.materialFolderNames || []).map((name) => String(name)).filter(Boolean));
    const episodes = [];
    for (const folder of await material.GetSubFolderList() || []) {
      const name = await folderName(folder), timelineName = episodeNumber(name), clips = await videoClips(folder);
      episodes.push({ name, timelineName, clipCount: clips.length, hasConflict: Boolean(timelineName) && existing.has(timelineName), eligible: Boolean(timelineName) && clips.length > 0 });
    }
    episodes.sort((left, right) => naturalSort(left.timelineName || left.name, right.timelineName || right.name));
    const selectedEpisodes = selectedMaterialFolderNames.size ? episodes.filter((episode) => selectedMaterialFolderNames.has(episode.name)) : episodes;
    const duplicates = selectedEpisodes.filter((episode) => episode.eligible).reduce((result, episode, _index, all) => all.filter((candidate) => candidate.eligible && candidate.timelineName === episode.timelineName).length > 1 && !result.includes(episode.timelineName) ? [...result, episode.timelineName] : result, []);
    if (duplicates.length) issues.push(`Multiple material folders map to the same episode: ${duplicates.join('、')}.`);
    if (options.conflictMode !== 'skip' && selectedEpisodes.some((episode) => episode.eligible && episode.hasConflict)) issues.push('Existing timelines conflict with the requested operation.');
    return { templateName, templateFps, width, height, requestedFps: fps, orientation, issues, episodes: selectedEpisodes, canRun: issues.length === 0 && selectedEpisodes.some((episode) => episode.eligible) };
  }
  async function initializeProjectTimelines(_event, options = {}) {
    const preflight = await projectInitializationPreflight(_event, options);
    if (!preflight.canRun) throw new Error(preflight.issues[0] || 'No eligible episode folders.');
    const conflictMode = options.conflictMode === 'skip' ? 'skip' : 'stop';
    const conflicts = preflight.episodes.filter((episode) => episode.hasConflict && episode.eligible);
    if (conflicts.length && conflictMode === 'stop') throw new Error(`Existing timelines: ${conflicts.map((episode) => episode.timelineName).join('、')}.`);
    const project = await currentProject();
    const mediaPool = await project.GetMediaPool();
    const material = await directSubfolder(await mediaPool.GetRootFolder(), '素材');
    const template = await findTimeline(project, preflight.templateName);
    const created = [], skipped = [];
    const postProcess = { sceneCuts: options.sceneCuts !== false, normalize: options.normalize !== false, tailFrame: options.tailFrame !== false };
    for (const episode of preflight.episodes) {
      if (isCancelled()) break;
      if (!episode.timelineName) { skipped.push({ name: episode.name, reason: 'Folder name has no episode number.' }); continue; }
      if (!episode.eligible) { skipped.push({ name: episode.name, reason: 'Folder has no video.' }); continue; }
      if (episode.hasConflict) { skipped.push({ name: episode.timelineName, reason: 'Timeline already exists.' }); continue; }
      const folder = await directSubfolder(material, episode.name);
      if (!folder) { skipped.push({ name: episode.name, reason: 'Folder no longer exists.' }); continue; }
      const clips = await videoClips(folder);
      if (!clips.length) { skipped.push({ name: episode.name, reason: 'Folder no longer has video.' }); continue; }
      if (!await project.SetCurrentTimeline(template)) throw new Error(`Unable to switch to ${preflight.templateName}.`);
      const timeline = await template.DuplicateTimeline(episode.timelineName);
      if (!timeline || !await project.SetCurrentTimeline(timeline)) throw new Error(`Unable to create ${episode.timelineName}.`);
      const inserted = await mediaPool.AppendToTimeline(clips);
      if (!inserted || !inserted.length) throw new Error(`Timeline ${episode.timelineName} was created but media could not be inserted.`);
      created.push({ name: episode.timelineName, clipCount: clips.length, insertedCount: inserted.length, timeline });
      await yieldToEventLoop();
    }
    const processed = [];
    for (const entry of created) {
      if (isCancelled()) break;
      const result = { name: entry.name, sceneCuts: 'skipped', normalize: 'skipped', tailFrame: 'skipped', errors: [] };
      try { if (!await project.SetCurrentTimeline(entry.timeline)) throw new Error('Unable to switch target timeline.'); } catch (error) { result.errors.push(error.message || String(error)); processed.push(result); continue; }
      if (postProcess.sceneCuts) try { if (!await entry.timeline.DetectSceneCuts()) throw new Error('Scene detection did not start.'); result.sceneCuts = 'done'; } catch (error) { result.errors.push(`Scene cuts: ${error.message || error}`); }
      if (postProcess.normalize) try {
        if (!await project.SetCurrentTimeline(entry.timeline)) throw new Error('Unable to switch target timeline.');
        result.normalizeResult = normalizeTimelineAudio
          ? await normalizeTimelineAudio(project, entry.timeline)
          : await runResolveInput('normalize_audio_zero');
        result.normalize = 'done';
      } catch (error) { result.normalize = 'failed'; result.errors.push(`Normalize: ${error.message || error}`); }
      if (postProcess.tailFrame) try { await freezeTailInTimeline(project, entry.timeline); result.tailFrame = 'done'; } catch (error) { result.errors.push(`Tail frame: ${error.message || error}`); }
      processed.push(result);
      await yieldToEventLoop();
    }
    return { ...preflight, created: created.map(({ timeline, ...entry }) => entry), skipped, postProcess, processed };
  }
  return { projectInitializationPreflight, initializeProjectTimelines };
}

module.exports = { createProjectOperations, createProjectWorkflow };
