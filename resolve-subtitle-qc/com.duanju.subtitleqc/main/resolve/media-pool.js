"use strict";

const path = require('path');

function safeMediaFileName(value) {
  return String(value || 'voice').replace(/[<>:"/\\|?*\u0000-\u001f]+/g, '_').replace(/\s+/g, ' ').trim().slice(0, 120) || 'voice';
}

async function findOrCreateFolder(mediaPool, root, name, findFolder) {
  let folder = await findFolder(root, name);
  if (!folder) folder = await mediaPool.AddSubFolder(root, name);
  if (!folder) throw new Error(`Unable to create media pool folder: ${name}`);
  return folder;
}

function createMediaPoolOperations(currentProject, { app, directSubfolder } = {}) {
  async function importVoiceAudio(_event, options = {}) {
    const fs = require('fs');
    const sourcePath = String(options.filePath || '');
    const requestedFolderName = safeMediaFileName(options.folderName || '音色克隆');
    if (!sourcePath || !fs.existsSync(sourcePath)) throw new Error('待导入的克隆语音文件不存在。');
    const project = await currentProject(); const mediaPool = await project.GetMediaPool(); const root = await mediaPool.GetRootFolder();
    let folder = await directSubfolder(root, requestedFolderName);
    if (!folder) folder = await mediaPool.AddSubFolder(root, requestedFolderName);
    if (!folder) throw new Error(`无法创建媒体池文件夹「${requestedFolderName}」。`);
    const outputDir = String(options.outputDirectory || path.join(app.getPath('temp'), 'duanju-qc-voices', 'media-pool'));
    fs.mkdirSync(outputDir, { recursive: true });
    const targetPath = path.join(outputDir, `${safeMediaFileName(options.name)}.wav`);
    fs.copyFileSync(sourcePath, targetPath);
    await mediaPool.SetCurrentFolder(folder);
    const clips = await mediaPool.ImportMedia([targetPath]);
    if (!clips || !clips.length) throw new Error('Resolve 未能导入克隆语音到媒体池。');
    return { folder: requestedFolderName, filePath: targetPath, name: safeMediaFileName(options.name) };
  }
  async function insertSeparatedAudio(_event, options = {}) {
    const fs = require('fs'); const sourcePath = String(options.filePath || ''); const trackIndex = Number(options.trackIndex);
    if (!sourcePath || !fs.existsSync(sourcePath)) throw new Error('待插入的分离音频不存在。');
    if (!Number.isInteger(trackIndex) || trackIndex < 1) throw new Error('请选择有效的音频轨道。');
    const targetPath = options.outputDirectory ? path.join(String(options.outputDirectory), path.basename(sourcePath)) : sourcePath;
    if (targetPath !== sourcePath) { fs.mkdirSync(path.dirname(targetPath), { recursive: true }); fs.copyFileSync(sourcePath, targetPath); }
    const project = await currentProject(); const timeline = await project.GetTimelineByIndex(Number(options.timelineIndex));
    if (!timeline || !await project.SetCurrentTimeline(timeline)) throw new Error('无法切换到目标时间线。');
    while (Number(await timeline.GetTrackCount('audio')) < trackIndex) if (!await timeline.AddTrack('audio')) throw new Error(`无法创建音频轨 A${trackIndex}。`);
    const mediaPool = await project.GetMediaPool(); const folderName = safeMediaFileName(options.folderName || '人声分离媒体'); const root = await mediaPool.GetRootFolder(); let folder = await directSubfolder(root, folderName); if (!folder) folder = await mediaPool.AddSubFolder(root, folderName); if (!folder) throw new Error(`无法创建媒体池文件夹「${folderName}」。`); await mediaPool.SetCurrentFolder(folder); const imported = await mediaPool.AddItemListToMediaPool([targetPath]); const mediaPoolItem = imported?.[0];
    if (!mediaPoolItem) throw new Error('无法将分离音频导入媒体池。');
    const recordFrame = Number(await timeline.GetStartFrame()) || 0;
    const inserted = await mediaPool.AppendToTimeline([{ mediaPoolItem, mediaType: 2, trackIndex, recordFrame }]);
    if (!inserted?.length) throw new Error(`无法将分离音频插入 A${trackIndex}。`);
    return { timeline: String(await timeline.GetName()), trackIndex, filePath: targetPath, folder: folderName, insertedCount: inserted.length };
  }
  return { importVoiceAudio, insertSeparatedAudio };
}

module.exports = { createMediaPoolOperations, findOrCreateFolder, safeMediaFileName };
