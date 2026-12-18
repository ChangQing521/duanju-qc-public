const { app, BrowserWindow, Menu, ipcMain, dialog } = require('electron');
const path = require('path');
const { execFileSync } = require('child_process');
const fs = require('fs');
const WorkflowIntegration = require('./WorkflowIntegration.node');
const { apiRequest, createDownloadHandlers, uploadScriptFile, uploadVoiceProfile } = require('./main/backend');
const { createRenderers } = require('./main/resolve/render');
const { framesToTimecode, timecodeToFrames, isDropFrameTimecode } = require('./main/resolve/timecode');
const { registerIpcHandlers } = require('./main/ipc');
const { createTimelineOperations } = require('./main/resolve/timeline');
const { createFreezeTailInTimeline, createTailOperations } = require('./main/resolve/tail');
const { createScanOperations } = require('./main/resolve/scan');
const { createMediaPoolOperations } = require('./main/resolve/media-pool');
const { createProjectOperations, createProjectWorkflow } = require('./main/resolve/project');
const { createResolveInput, resolveProcessId } = require('./main/resolve/input');
const { createResolveWorkflows } = require('./main/resolve/workflows');
const { createWindowOperations } = require('./main/window');
const { createSubtitleExportOperations } = require('./main/resolve/subtitle-export');
const { createSubtitleImportOperations } = require('./main/resolve/subtitle-import');
const { createAudioOperations } = require('./main/resolve/audio');
const cancel = require('./main/cancel');

const PLUGIN_ID = 'com.duanju.subtitleqc';
const APP_TITLE = '剧灵';
let mainWindow;
let resolveObject;
const YIELD_EVERY_ITEMS = 40;
const { downloadSrt, downloadVoiceAudio, downloadSeparatedStem } = createDownloadHandlers(() => app.getPath('temp'));
const { renderTimelineAudio } = createRenderers(() => app.getPath('temp'), { isCancelled: () => cancel.isCancelled() });

const yieldToEventLoop = () => new Promise((resolve) => setImmediate(resolve));
const sendProgress = (progress) => { if (mainWindow && !mainWindow.isDestroyed()) mainWindow.webContents.send('qc:progress', progress); };
const { scanSubtitles, scanSubtitleBoundaryRepeats, scanOneFrameClips, scanEmptyFrames, cancelScan } = createScanOperations({ currentProject, framesToTimecode, timecodeToFrames, isDropFrameTimecode, sendProgress, yieldToEventLoop, yieldEveryItems: YIELD_EVERY_ITEMS });

async function getResolve() {
  if (resolveObject) return resolveObject;
  if (!await WorkflowIntegration.Initialize(PLUGIN_ID)) {
    throw new Error('无法连接 Resolve。请确认已在 DaVinci Resolve Studio 中启动本插件。');
  }
  resolveObject = await WorkflowIntegration.GetResolve();
  if (!resolveObject) throw new Error('无法取得 Resolve API。');
  return resolveObject;
}

async function currentProject() {
  const resolve = await getResolve();
  const project = await (await resolve.GetProjectManager()).GetCurrentProject();
  if (!project) throw new Error('没有打开项目。');
  return project;
}

const { listSummaries: listTimelineSummaries, getLastVideoItem, jumpToSubtitle } = createTimelineOperations(currentProject, { framesToTimecode, timecodeToFrames, isDropFrameTimecode });

const { directSubfolder, videoClips, findTimeline } = createProjectOperations({ path });
const { runResolveInput } = createResolveInput({ path, fs, execFileSync, crypto: require('crypto'), resolveProcessId: () => resolveProcessId(execFileSync) });
const { normalizeTimelineAudio } = createAudioOperations({ getResolve, runResolveInput });
const freezeTailInTimeline = createFreezeTailInTimeline({ getLastVideoItem, framesToTimecode, timecodeToFrames, isDropFrameTimecode, runResolveInput });
const { projectInitializationPreflight: runProjectInitializationPreflight, initializeProjectTimelines: runProjectInitializationTimelines } = createProjectWorkflow({ currentProject, directSubfolder, videoClips, findTimeline, yieldToEventLoop, runResolveInput, normalizeTimelineAudio, freezeTailInTimeline, isCancelled: () => cancel.isCancelled() });

const { freezeTailClip, batchProcessTimelines, scanTailCoverage } = createTailOperations({ currentProject, getLastVideoItem, framesToTimecode, timecodeToFrames, isDropFrameTimecode, runResolveInput, normalizeTimelineAudio, freezeTailInTimeline, yieldToEventLoop, isCancelled: () => cancel.isCancelled() });

const { importVoiceAudio, insertSeparatedAudio } = createMediaPoolOperations(currentProject, { app, directSubfolder });
const { submitTimelineAsr, submitTimelineVocalSeparation } = createResolveWorkflows({ currentProject, renderTimelineAudio, path, fs, isCancelled: () => cancel.isCancelled() });
const { saveReport, selectOutputDirectory } = createWindowOperations({ dialog, getMainWindow: () => mainWindow, fs });
const { exportSubtitles } = createSubtitleExportOperations({ currentProject, fs, path, isCancelled: () => cancel.isCancelled() });
const { importCorrectedSrt, listSubtitlePresets } = createSubtitleImportOperations({
  currentProject,
  getResolve,
  directSubfolder,
  fs,
  path,
  getTempPath: () => app.getPath('temp'),
  runResolveInput,
});


function createWindow() {
  mainWindow = new BrowserWindow({
    title: APP_TITLE,
    // Resolve opens this as a standalone Electron surface on Windows.  Hiding
    // the system frame lets the renderer provide a compact, branded title bar
    // while retaining the normal minimize / maximize / close affordances.
    frame: false,
    backgroundColor: '#061322',
    icon: path.join(__dirname, 'assets', 'juling-logo.png'),
    width: 1400,
    height: 1100,
    minWidth: 1120,
    minHeight: 760,
    useContentSize: true,
    webPreferences: { preload: path.join(__dirname, 'preload.js') },
  });
  mainWindow.removeMenu();
  mainWindow.setMenuBarVisibility(false);
  mainWindow.setTitle(APP_TITLE);
  mainWindow.loadFile(path.join(__dirname, 'index.html'));
}

app.whenReady().then(() => {
  Menu.setApplicationMenu(null);
  // Long-running operations observe the shared cancel token (see main/cancel.js);
  // reset it before each call so a cancel request targets the current operation.
  const cancellable = (handler) => async (event, ...args) => {
    cancel.resetToken();
    return handler(event, ...args);
  };
  registerIpcHandlers(ipcMain, {
    'qc:scan': scanSubtitles, 'qc:scan-subtitle-boundary-repeats': scanSubtitleBoundaryRepeats, 'qc:scan-one-frame': scanOneFrameClips, 'qc:scan-empty-frames': scanEmptyFrames,
    'qc:cancel': cancelScan, 'qc:jump': jumpToSubtitle, 'qc:save-report': saveReport,
    'qc:select-output-directory': selectOutputDirectory, 'qc:api': apiRequest,
    'qc:upload-voice-profile': uploadVoiceProfile, 'qc:asr-current-timeline': cancellable(submitTimelineAsr),
    'qc:upload-script': uploadScriptFile,
    'qc:export-subtitles': cancellable(exportSubtitles),
    'qc:import-corrected-srt': importCorrectedSrt, 'qc:list-subtitle-presets': listSubtitlePresets,
    'qc:download-srt': downloadSrt, 'qc:download-voice-audio': downloadVoiceAudio,
    'qc:download-separated-stem': downloadSeparatedStem, 'qc:submit-vocal-separation': cancellable(submitTimelineVocalSeparation),
    'qc:import-voice-audio': importVoiceAudio, 'qc:list-timelines': listTimelineSummaries,
    'qc:project-init-preflight': runProjectInitializationPreflight, 'qc:project-init-run': cancellable(runProjectInitializationTimelines),
    'qc:batch-process-timelines': cancellable(batchProcessTimelines), 'qc:scan-tail-coverage': scanTailCoverage,
    'qc:freeze-tail-clip': freezeTailClip,
    'qc:insert-separated-audio': insertSeparatedAudio,
    'qc:cancel-operation': cancel.requestCancel,
    'qc:window-minimize': () => { if (mainWindow && !mainWindow.isDestroyed()) mainWindow.minimize(); },
    'qc:window-toggle-maximize': () => {
      if (!mainWindow || mainWindow.isDestroyed()) return false;
      if (mainWindow.isMaximized()) mainWindow.unmaximize();
      else mainWindow.maximize();
      return mainWindow.isMaximized();
    },
    'qc:window-close': () => { if (mainWindow && !mainWindow.isDestroyed()) mainWindow.close(); },
  });
  createWindow();
});
app.on('window-all-closed', () => { if (process.platform !== 'darwin') app.quit(); });
app.on('before-quit', () => { try { WorkflowIntegration.CleanUp(); } catch (_) {} });
