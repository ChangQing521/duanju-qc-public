const assert = require('assert');
const { createProjectOperations, createProjectWorkflow } = require('../com.duanju.subtitleqc/main/resolve/project');

(async () => {
  const ops = createProjectOperations({ path: require('path'), folderName: async (folder) => folder.name, naturalSort: (a, b) => a.localeCompare(b), videoExtensions: new Set(['.mp4']) });
  const root = { GetSubFolderList: async () => [{ name: '素材' }] };
  assert.strictEqual((await ops.directSubfolder(root, '素材')).name, '素材');
  const clips = await ops.videoClips({ GetClipList: async () => [{ GetClipProperty: async () => ({ 'File Path': 'b.mp4' }) }, { GetClipProperty: async () => ({ 'File Path': 'a.mp4' }) }] });
  assert.strictEqual(clips.length, 2);
  const template = { GetName: async () => '24p-竖屏', GetSetting: async (key) => ({ timelineFrameRate: '24', timelineResolutionWidth: '1080', timelineResolutionHeight: '1920' }[key]) };
  const material = { GetSubFolderList: async () => [{ name: '第01集' }] };
  const preflight = await createProjectWorkflow({ currentProject: async () => ({ GetTimelineCount: async () => 1, GetTimelineByIndex: async () => template, GetMediaPool: async () => ({ GetRootFolder: async () => ({}) }) }), directSubfolder: async () => material, videoClips: async () => [{}], findTimeline: async () => template, folderName: async (folder) => folder.name, naturalSort: (a, b) => a.localeCompare(b), episodeNumber: () => '01' }).projectInitializationPreflight(null, {});
  assert.strictEqual(preflight.canRun, true);
  assert.strictEqual(preflight.episodes[0].timelineName, '01');
  const outputTimeline = { DetectSceneCuts: async () => true };
  const sourceTemplate = { ...template, DuplicateTimeline: async () => outputTimeline };
  const initProject = { GetTimelineCount: async () => 1, GetTimelineByIndex: async () => sourceTemplate, GetMediaPool: async () => ({ GetRootFolder: async () => ({}), AppendToTimeline: async () => [{}] }), SetCurrentTimeline: async () => true };
  const initialized = await createProjectWorkflow({ currentProject: async () => initProject, directSubfolder: async () => material, videoClips: async () => [{}], findTimeline: async () => sourceTemplate, folderName: async (folder) => folder.name, naturalSort: (a, b) => a.localeCompare(b), episodeNumber: () => '01', yieldToEventLoop: async () => {}, runResolveInput: async () => ({}), freezeTailInTimeline: async () => {} }).initializeProjectTimelines(null, { sceneCuts: false, normalize: false, tailFrame: false });
  assert.deepStrictEqual(initialized.created, [{ name: '01', clipCount: 1, insertedCount: 1 }]);
})();
