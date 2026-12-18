const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const root = path.join(__dirname, '..');
const pluginRoot = path.join(root, 'com.duanju.subtitleqc');
const read = (file) => fs.readFileSync(file, 'utf8');

test('Resolve shell loads the current Vite visual bundle', () => {
  const html = read(path.join(pluginRoot, 'index.html'));
  const bundle = html.match(/src="\.\/assets\/(index-[^"]+\.js)"/)?.[1];
  assert.ok(bundle, 'the plugin must load a built visual bundle');
  assert.ok(fs.existsSync(path.join(pluginRoot, 'assets', bundle)), `${bundle} is missing`);
  assert.doesNotMatch(html, /renderer\.js/);
});

test('new visual UI binds production actions to Resolve IPC and backend APIs', () => {
  const source = read(path.join(root, 'design', 'src', 'main.js'));
  for (const call of ['listTimelines', 'batchProcessTimelines', 'scan({', 'asrCurrentTimeline', "'/api/qc/jobs'"]) {
    assert.match(source, new RegExp(call.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')));
  }
  assert.match(source, /realToast\(error\.message/);
});

test('reference UI exposes video-to-SRT, native subtitle export and picture QC workflows', () => {
  const source = read(path.join(root, 'design', 'src', 'reference-app.js'));
  for (const call of ['asrCurrentTimeline', 'downloadSrt', 'exportSubtitles', 'scanOneFrame', 'scanEmptyFrames', 'picture-qc-run-one-frame', 'picture-qc-run-track-empty', "'/subtitle-export'", "'/picture-qc'"]) {
    assert.match(source, new RegExp(call.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')));
  }
  assert.match(source, /这两项检查只读取 Resolve 时间线与轨道数据，不会渲染视频/);
  assert.doesNotMatch(source, /scanTimelineNearBlack|picture-qc-run-pure-black|画面纯黑/);
});

test('reference UI exposes the requested production workflows and permissions', () => {
  const source = read(path.join(root, 'design', 'src', 'reference-app.js'));
  for (const contract of [
    "service.user?.role === 'admin'",
    'uploadScript',
    'separationSelection',
    "location.hash = '#/task-center'",
    "'/task-center': taskCenter",
    "voiceMediaFolder: '音色克隆'",
    "if (label === '使用指南' || action === 'guide') return ''",
  ]) {
    assert.match(source, new RegExp(contract.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')));
  }
});

test('voice clone keeps the selected script, reference filename and voice profile', () => {
  const source = read(path.join(root, 'design', 'src', 'reference-app.js'));
  for (const contract of [
    'voiceReferenceFileName',
    'state.selectedVoiceProject = node.value',
    'state.selectedVoiceProfile = node.value',
    'state.voiceCharacterName = event.target.value',
    'waitForJob(jobId',
    'loadVoiceCloneData(projectId, job.result?.profile?.id || null)',
    'profile_id: profileId',
  ]) {
    assert.match(source, new RegExp(contract.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')));
  }
  assert.match(source, /String\(item\.id\) === String\(selectedProject\)/);
  assert.match(source, /String\(profile\.id\) === String\(selectedProfile\)/);
  assert.match(source, /event\.stopImmediatePropagation\(\);[\s\S]*?state\.voiceReferenceFile = node\.files/);
});

test('voice clone keeps Qwen3-TTS as the only available engine', () => {
  const source = read(path.join(root, 'design', 'src', 'reference-app.js'));
  const renderer = read(path.join(pluginRoot, 'renderer.js'));
  const html = read(path.join(pluginRoot, 'index.html'));
  const bundleName = html.match(/src="\.\/assets\/(index-[^"]+\.js)"/)?.[1];
  assert.match(source, /Qwen3-TTS/);
  assert.doesNotMatch(source, /cosyvoice/i);
  assert.doesNotMatch(renderer, /cosyvoice/i);
  assert.ok(bundleName);
  assert.doesNotMatch(read(path.join(pluginRoot, 'assets', bundleName)), /cosyvoice/i);
});

test('preload and main process expose script upload and omit near-black scan channels', () => {
  const preload = read(path.join(pluginRoot, 'preload.js'));
  const main = read(path.join(pluginRoot, 'main.js'));
  for (const channel of ['qc:upload-script']) {
    assert.match(preload, new RegExp(channel));
    assert.match(main, new RegExp(channel));
  }
  assert.doesNotMatch(preload + main, /qc:scan-tail-near-black|qc:scan-timeline-near-black/);
});

test('subtitle preset discovery and application stay on the Resolve IPC bridge', () => {
  const preload = read(path.join(pluginRoot, 'preload.js'));
  const main = read(path.join(pluginRoot, 'main.js'));
  assert.match(preload, /listSubtitlePresets/);
  assert.match(preload, /qc:list-subtitle-presets/);
  assert.match(main, /qc:list-subtitle-presets/);
  assert.match(main, /runResolveInput/);
});

test('subtitle import retry reuses the downloaded SRT and keeps the target timeline', () => {
  const source = read(path.join(root, 'design', 'src', 'reference-app.js'));
  assert.match(source, /meta\.resultPath \|\| await window\.subtitleQc\.downloadSrt/);
  assert.match(source, /const isSubtitleImportRetry = action === 'task-result'[\s\S]*?Boolean\(meta\.deliveryError\)[\s\S]*?meta\.deliveryError = ''[\s\S]*?restoreOriginalTimeline: !isSubtitleImportRetry/);
  assert.match(source, /restoreOriginalTimeline: !isSubtitleImportRetry/);
  assert.match(source, /resultPath: ''/);
});

test('Electron shell uses the 剧灵 title, reference-sized window and no native menu', () => {
  const main = read(path.join(pluginRoot, 'main.js'));
  assert.match(main, /APP_TITLE\s*=\s*'剧灵'/);
  assert.match(main, /width:\s*1400/);
  assert.match(main, /height:\s*1100/);
  assert.match(main, /minWidth:\s*1120/);
  assert.match(main, /minHeight:\s*760/);
  assert.match(main, /Menu\.setApplicationMenu\(null\)/);
  assert.match(main, /mainWindow\.removeMenu\(\)/);
  assert.match(main, /mainWindow\.setMenuBarVisibility\(false\)/);
  assert.match(main, /mainWindow\.setTitle\(APP_TITLE\)/);
});

test('frameless 剧灵 shell keeps a renderer title bar and explicit window controls', () => {
  const main = read(path.join(pluginRoot, 'main.js'));
  const preload = read(path.join(pluginRoot, 'preload.js'));
  const source = read(path.join(root, 'design', 'src', 'reference-app.js'));
  const html = read(path.join(pluginRoot, 'index.html'));
  const bundleName = html.match(/src="\.\/assets\/(index-[^"]+\.js)"/)?.[1];
  const stylesheetName = html.match(/href="\.\/assets\/(index-[^"]+\.css)"/)?.[1];

  assert.match(main, /\bframe\s*:\s*false\b/, 'the Windows native title bar must be disabled');
  assert.match(html, /<title>剧灵<\/title>/, 'the packaged browser document must use the new product name');
  assert.ok(fs.existsSync(path.join(root, 'design', 'src', 'assets', 'juling-logo.svg')), 'the 剧灵 logo asset is missing');
  assert.match(source, /import\s+julingLogo\s+from\s+['"]\.\/assets\/juling-logo\.svg['"]/);
  for (const channel of ['qc:window-minimize', 'qc:window-toggle-maximize', 'qc:window-close']) {
    assert.match(main, new RegExp(channel), `main process is missing ${channel}`);
    assert.match(preload, new RegExp(channel), `preload bridge is missing ${channel}`);
  }
  assert.match(source, /class="[^"]*app-titlebar[^"]*"/, 'renderer must provide a draggable replacement title bar');
  assert.match(source, /data-window-action=/, 'renderer must expose explicit custom window controls');
  assert.ok(bundleName && stylesheetName, 'the packaged plugin needs its JS and CSS bundles');
  assert.match(read(path.join(pluginRoot, 'assets', bundleName)), /app-titlebar/, 'the packaged JS bundle is stale');
  assert.match(read(path.join(pluginRoot, 'assets', stylesheetName)), /(?:app-titlebar|timeline-table-controls)/, 'the packaged CSS bundle is stale');
});

test('picture QC parent navigation leads to a renderable page with a defined empty state', () => {
  const source = read(path.join(root, 'design', 'src', 'reference-app.js'));

  assert.match(source, /nav-group-trigger/, 'navigation group requires a clickable parent trigger');
  assert.match(source, /href="#\$\{destination\}"/, 'the parent trigger must navigate to its destination');
  assert.match(source, /\{\s*path:\s*'\/picture-qc',\s*label:\s*'画面质检'/);
  assert.match(source, /'\/picture-qc'\s*:\s*pictureQc/, 'picture QC route must have a renderer');
  assert.match(source, /needsTimelines\s*=\s*new Set\([\s\S]*?'\/picture-qc'/, 'picture QC must hydrate its timelines');

  // A previous visual-QC implementation could invoke an undeclared emptyState()
  // before any results existed, which made the entire route appear unresponsive.
  assert.match(source, /function\s+emptyState\s*\(/, 'empty picture-QC reports need a real renderer');
});

