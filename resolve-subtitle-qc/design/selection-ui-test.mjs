import assert from 'node:assert/strict';
import { chromium } from 'playwright';
import { readFile, mkdir, writeFile } from 'node:fs/promises';
import { existsSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const root = fileURLToPath(new URL('./dist/', import.meta.url));
const output = fileURLToPath(new URL('./artifacts/visual/ui-refinement/', import.meta.url));
await mkdir(output, { recursive: true });
const executablePath = 'C:/Program Files/Google/Chrome/Application/chrome.exe';
const browser = await chromium.launch({ headless: true, args: ['--disable-gpu'], ...(existsSync(executablePath) ? { executablePath } : {}) });
const results = [];
const scopes = [['project-init', 'init'], ['batch-process', 'batch'], ['subtitle-export', 'export'], ['voice-separation', 'separation'], ['picture-qc', 'picture'], ['asr', 'asr']];
const pages = ['home', 'project-init', 'batch-process', 'script-manager', 'asr', 'subtitle-qc', 'subtitle-export', 'voice-clone', 'voice-separation', 'picture-qc', 'task-center'];
const onlyRoute = process.argv.find(argument => argument.startsWith('--route='))?.slice(8);

async function openPage(route, { width = 1400, height = 1100, scale = 1, empty = false, timelineCount = 3 } = {}) {
  const page = await browser.newPage({ viewport: { width, height }, deviceScaleFactor: scale });
  const errors = [];
  page.on('pageerror', (error) => errors.push(error.message));
  await page.route('**/*', async (request) => {
    const url = new URL(request.request().url());
    if (url.hostname === 'plugin-preview.invalid') {
      const asset = url.pathname.startsWith('/assets/');
      const file = asset ? path.join(root, 'assets', path.basename(url.pathname)) : path.join(root, 'index.html');
      const contentType = !asset ? 'text/html' : file.endsWith('.js') ? 'text/javascript' : file.endsWith('.css') ? 'text/css' : 'image/png';
      await request.fulfill({ status: 200, contentType, body: await readFile(file) });
    } else {
      await request.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ status: 'healthy' }) });
    }
  });
  await page.addInitScript(({ empty, timelineCount }) => {
    const user = { username: 'editor', role: 'admin' };
    localStorage.setItem('duanju.token', 'offline-ui-test');
    localStorage.setItem('duanju.user', JSON.stringify(user));
    window.previewTimelines = empty ? [] : Array.from({ length: timelineCount }, (_, index) => index + 1).map(index => ({ index, uniqueId: `timeline-${index}`, name: `EP0${index}`, fps: 24, resolution: '1920 × 1080', duration: '00:01:42:12', subtitleTracks: 1, subtitleItems: index === 2 ? 12 : 0, videoTracks: 2 }));
    window.previewEpisodes = empty ? [] : [
      { name: '素材 EP01', timelineName: 'EP01', eligible: true },
      { name: '素材 EP02', timelineName: 'EP02', eligible: true },
      { name: '已存在 EP03', timelineName: 'EP03', eligible: true, hasConflict: true },
    ];
    const pending = (name, result = {}) => window.previewBlockedMethod === name ? new Promise(() => {}) : Promise.resolve(result);
    window.previewApiPaths = [];
    window.previewAsrSubmissions = [];
    window.previewSubtitleImports = [];
    window.previewAsrJobs = [];
    window.subtitleQc = {
      listTimelines: async () => window.previewTimelines,
      projectInitPreflight: async () => ({ episodes: window.previewEpisodes, issues: [] }),
      projectInitRun: () => pending('projectInitRun', { created: [] }),
      batchProcessTimelines: () => pending('batchProcessTimelines'),
      asrCurrentTimeline: async (options) => {
        const jobId = `preview-asr-${options.timelineIndex}`;
        await pending('asrCurrentTimeline');
        window.previewAsrSubmissions.push(options);
        window.previewAsrJobs.push({ job_id: jobId, name: '字幕识别', status: 'completed', progress: 1, result: { srt_path: 'preview.srt' } });
        return { job_id: jobId };
      },
      downloadSrt: async ({ jobId }) => `C:/preview/${jobId}.srt`,
      importCorrectedSrt: async (options) => {
        window.previewSubtitleImports.push(options);
        return { subtitleCount: 3 };
      },
      exportSubtitles: () => pending('exportSubtitles', { files: [], totalSubtitles: 0 }),
      submitVocalSeparation: () => pending('submitVocalSeparation', { job_id: 'preview-separation' }),
      scanOneFrame: () => pending('scanOneFrame', { rows: [] }),
      scanEmptyFrames: () => pending('scanEmptyFrames', { rows: [] }),
      selectOutputDirectory: async () => 'C:/preview-output',
      listSubtitlePresets: async () => [],
      api: async ({ path }) => {
        window.previewApiPaths.push(path);
        if (path === '/api/auth/me') return { user };
        if (path === '/api/scripts') return { projects: [{ id: 8, title: '逆风而行', status: 'approved', episode_count: 3 }] };
        if (path === '/api/scripts/8/episodes') return { episodes: window.previewTimelines.map(({ index }) => ({ id: 80 + index, episode_no: index, title: ['重逢', '误会', '和解'][index - 1] || `第${index}集` })) };
        if (path === '/api/scripts/pending') return { projects: [] };
        if (path === '/api/qc/jobs') return { jobs: window.previewAsrJobs };
        if (path === '/api/voice-clone/profiles') return { profiles: [] };
        if (path.endsWith('/projects')) return { projects: [] };
        return {};
      },
    };
  }, { empty, timelineCount });
  await page.goto('http://plugin-preview.invalid/' + route);
  await page.waitForLoadState('networkidle');
  await page.waitForFunction(() => !document.querySelector('.route-loading-indicator'));
  assert.deepEqual(errors, [], route + ' runtime errors');
  return { page, errors };
}

function controls(page, scope) {
  return {
    master: page.locator(`[data-selection-scope="${scope}"][data-selection-master]`),
    rows: page.locator(`[data-selection-scope="${scope}"]:not([data-selection-master]):not(:disabled)`),
    count: page.locator(`[data-selection-summary="${scope}"]`),
  };
}

try {
  for (const [route, scope] of onlyRoute ? [] : scopes) {
    const { page } = await openPage(route);
    const { master, rows, count } = controls(page, scope);
    assert.equal(await master.count(), 1, route + ' one master');
    assert.equal(await count.count(), 1, route + ' one selected count');
    assert.equal(await page.locator('.timeline-select-all').count(), 0, route + ' no old button');
    assert.ok(await master.evaluate(input => Boolean(input.closest('th, .init-timeline-head'))), route + ' header placement');
    const total = await rows.count();
    assert.equal(total, scope === 'init' ? 2 : 3, route + ' eligible row count');
    if (!(await master.isChecked())) await master.click();
    assert.equal(await master.isChecked(), true, route + ' select all');
    await master.click();
    assert.equal(await rows.evaluateAll(inputs => inputs.filter(input => input.checked).length), 0, route + ' clear all');
    await rows.first().locator('..').click();
    assert.equal(await rows.evaluateAll(inputs => inputs.filter(input => input.checked).length), 1, route + ' label toggles once');
    assert.equal(await master.evaluate(input => input.indeterminate), true, route + ' mixed property');
    assert.equal(await master.getAttribute('aria-checked'), 'mixed', route + ' accessible mixed state');
    assert.match(await count.textContent(), new RegExp(`1\\s*/\\s*${total}`));
    assert.ok(await rows.first().evaluate(input => document.activeElement === input), route + ' row focus retained');
    const geometry = await master.evaluate(input => ({ width: input.nextElementSibling.getBoundingClientRect().width, height: input.nextElementSibling.getBoundingClientRect().height, x: input.getBoundingClientRect().x + 16 }));
    const rowX = await rows.first().evaluate(input => input.getBoundingClientRect().x + 16);
    assert.equal(geometry.width, 18, route + ' 18px mark');
    assert.equal(geometry.height, 18, route + ' 18px mark');
    assert.ok(Math.abs(geometry.x - rowX) < 1, route + ' aligned selection column');
    assert.equal(await rows.first().evaluate(input => getComputedStyle(input, '::after').content), 'none', route + ' no glyph pseudo element');
    const indicators = await page.evaluate(scope => {
      const master = document.querySelector(`[data-selection-scope="${scope}"][data-selection-master]`);
      const row = document.querySelector(`[data-selection-scope="${scope}"]:not([data-selection-master]):checked`);
      const style = input => ({ background: getComputedStyle(input.nextElementSibling).backgroundColor, opacity: getComputedStyle(input.nextElementSibling).opacity });
      return { master: style(master), row: style(row), tick: getComputedStyle(master.nextElementSibling.querySelector('.ui-checkbox-tick')).display, dash: getComputedStyle(master.nextElementSibling.querySelector('.ui-checkbox-dash')).display };
    }, scope);
    assert.deepEqual(indicators.master, indicators.row, route + ' master and row share indicator styling: ' + JSON.stringify(indicators));
    assert.equal(indicators.tick, 'none', route + ' mixed hides tick');
    assert.equal(indicators.dash, 'block', route + ' mixed shows one dash');
    await master.click();
    assert.equal(await rows.evaluateAll(inputs => inputs.filter(input => input.checked).length), total, route + ' partial to all');
    await master.focus();
    await page.keyboard.press('Space');
    assert.equal(await master.isChecked(), false, route + ' keyboard toggles once');
    assert.ok(await master.evaluate(input => document.activeElement === input), route + ' master focus retained');
    await rows.first().check();
    await page.screenshot({ path: path.join(output, `${route}-selection.png`), animations: 'disabled' });
    if (scope === 'asr') await page.locator('.asr-mapping-panel').screenshot({ path: path.join(output, 'checkbox-detail.png'), animations: 'disabled' });
    if (scope === 'batch') {
      await rows.first().uncheck();
      await page.locator('[data-selection-scope="batch"][value="2"]').check();
      await page.evaluate(() => { window.previewTimelines = [window.previewTimelines[1], { ...window.previewTimelines[2], index: 4, name: 'EP04' }]; });
      await page.locator('[data-action="batch-load"]').click();
      await page.waitForFunction(() => Boolean(document.querySelector('[data-selection-scope="batch"][value="4"]')));
      assert.equal(await page.locator('[data-selection-scope="batch"][value="2"]').isChecked(), true);
      assert.equal(await page.locator('[data-selection-scope="batch"][value="4"]').isChecked(), false);
      assert.equal(await master.evaluate(input => input.indeterminate), true);
    }
    results.push({ route, scope, checks: 'selection, mixed, keyboard, focus, alignment passed' });
    await page.close();
    const emptyPage = (await openPage(route, { empty: true })).page;
    const emptyMaster = controls(emptyPage, scope).master;
    assert.equal(await emptyMaster.isDisabled(), true, route + ' empty list disabled');
    await emptyPage.close();
  }

  for (const [route, scope, action, method] of onlyRoute ? [] : [
    ['project-init', 'init', 'init-run-refined', 'projectInitRun'],
    ['batch-process', 'batch', 'batch-run', 'batchProcessTimelines'],
    ['subtitle-export', 'export', 'subtitle-export-run-refined', 'exportSubtitles'],
    ['voice-separation', 'separation', 'separation-submit', 'submitVocalSeparation'],
    ['picture-qc', 'picture', 'picture-qc-run-one-frame', 'scanOneFrame'],
    ['asr', 'asr', 'asr-batch-submit', 'asrCurrentTimeline'],
  ]) {
    const { page } = await openPage(route);
    const { master } = controls(page, scope);
    if (!(await master.isChecked())) await master.click();
    if (scope === 'export') await page.locator('[data-action="subtitle-export-browse"]').click();
    await page.evaluate(method => { window.previewBlockedMethod = method; }, method);
    await page.locator(`[data-action="${action}"]`).click();
    await page.waitForFunction(scope => {
      const inputs = [...document.querySelectorAll(`[data-selection-scope="${scope}"]`)];
      return !inputs.length || inputs.every(input => input.disabled);
    }, scope);
    results.push({ route, checks: 'execution locks master and rows' });
    await page.close();
  }

  if (!onlyRoute || onlyRoute === 'asr') {
    const { page, errors } = await openPage('asr');
    const start = page.getByRole('button', { name: '开始识别' });
    assert.equal(await start.isDisabled(), true, 'an explicit timeline selection is required');
    await page.getByLabel('识别语言').selectOption('English');
    await page.getByRole('checkbox', { name: '选择 EP02' }).check();
    await page.getByRole('checkbox', { name: '选择 EP03' }).check();
    assert.equal(await page.getByLabel('识别语言').inputValue(), 'English', 'language survives row selection');
    await start.click();
    await page.waitForFunction(() => window.previewSubtitleImports.length === 2);
    const { requests, submissions, imports } = await page.evaluate(() => ({
      requests: window.previewApiPaths,
      submissions: window.previewAsrSubmissions,
      imports: window.previewSubtitleImports,
    }));
    assert.ok(requests.every(route => !route.startsWith('/api/scripts')), 'recognition never reads the script library');
    assert.deepEqual(submissions.map(request => request.timelineIndex), [2, 3]);
    assert.ok(submissions.every(request => request.language === 'English' && request.maximum === 30 && !('scriptEpisodeId' in request)));
    assert.deepEqual(imports.map(request => request.timelineUniqueId).sort(), ['timeline-2', 'timeline-3']);
    assert.ok(imports.every(request => request.directTranscription && request.filePath.endsWith(`preview-asr-${request.timelineIndex}.srt`)));
    assert.deepEqual(errors, []);
    results.push({ route: 'asr', checks: 'selected timelines and language submit without script and automatically receive their own SRT' });
    await page.close();
  }

  for (const [width, height, scale] of [[1120, 760, 1], [1400, 1100, 1], [1120, 760, 1.25], [1400, 1100, 1.5]]) {
    for (const route of onlyRoute ? [onlyRoute] : pages) {
      const { page } = await openPage(route, { width, height, scale });
      const layout = await page.evaluate(() => ({ width: innerWidth, documentWidth: document.documentElement.scrollWidth, sidebar: document.querySelector('.ref-sidebar').getBoundingClientRect().width }));
      if (layout.documentWidth > layout.width + 1) {
        await page.screenshot({ path: path.join(output, `${route}-overflow.png`), animations: 'disabled' });
        console.log(JSON.stringify(await page.evaluate(() => [...document.querySelectorAll('body *')]
          .filter(node => node.getBoundingClientRect().right > innerWidth + 1)
          .slice(0, 20).map(node => ({ tag: node.tagName, class: node.className, right: node.getBoundingClientRect().right, minWidth: getComputedStyle(node).minWidth, display: getComputedStyle(node).display })))));
      }
      assert.ok(layout.documentWidth <= layout.width + 1, `${route} horizontal overflow at ${width}/${scale}: ${layout.documentWidth}`);
      assert.equal(layout.sidebar, 224, route + ' sidebar width');
      const dropdowns = await page.locator('select').evaluateAll(selects => selects.map(select => ({
        color: getComputedStyle(select).color,
        scheme: getComputedStyle(select).colorScheme,
        options: [...select.options].filter(option => !option.disabled).map(option => getComputedStyle(option).color),
      })));
      for (const dropdown of dropdowns) {
        assert.equal(dropdown.color, 'rgb(243, 247, 255)', route + ' readable dropdown text');
        assert.equal(dropdown.scheme, 'dark', route + ' dark native controls');
        assert.ok(dropdown.options.every(color => ['rgb(243, 247, 255)', 'rgb(255, 255, 255)'].includes(color)), route + ' readable popup options');
      }
      if (route === 'project-init') {
        const options = await page.locator('.option-tile').evaluateAll(labels => labels.map(label => {
          const input = label.querySelector('input').getBoundingClientRect();
          const title = label.querySelector('b').getBoundingClientRect();
          const description = label.querySelector('small').getBoundingClientRect();
          return { width: input.width, height: input.height, overlaps: title.bottom > description.top };
        }));
        for (const option of options) {
          assert.equal(option.width, 18, 'option checkbox width');
          assert.equal(option.height, 18, 'option checkbox height');
          assert.equal(option.overlaps, false, 'option title and description do not overlap');
        }
      }
      await page.screenshot({ path: path.join(output, `${route}-${width}-${scale}.png`), animations: 'disabled' });
      const sidebarBefore = await page.locator('.ref-sidebar').boundingBox();
      await page.locator('.ref-main').evaluate(node => { node.scrollTop = node.scrollHeight; });
      assert.equal(await page.locator('.app-titlebar').evaluate(node => node.getBoundingClientRect().top), 0, route + ' window controls remain accessible while scrolling');
      assert.deepEqual(await page.locator('.ref-sidebar').boundingBox(), sidebarBefore, route + ' sidebar stays fixed');
      assert.equal(await page.evaluate(() => scrollY), 0, route + ' document does not scroll');
      results.push({ route, viewport: `${width}x${height}`, scale, checks: 'no runtime errors or page overflow' });
      await page.close();
    }
  }
  if (!onlyRoute) {
    const { page } = await openPage('asr', { timelineCount: 40 });
    const main = page.locator('.ref-main');
    const sidebar = await page.locator('.ref-sidebar').boundingBox();
    const bar = await main.evaluate(node => ({ width: getComputedStyle(node, '::-webkit-scrollbar').width, thumb: getComputedStyle(node, '::-webkit-scrollbar-thumb').backgroundColor }));
    assert.equal(bar.width, '8px', 'main scrollbar width');
    assert.equal(bar.thumb, 'rgb(71, 90, 120)', 'main scrollbar matches the dark palette');
    await main.evaluate(node => { node.scrollTop = 700; });
    assert.equal(await main.evaluate(node => node.scrollTop), 700, 'long content scrolls inside main');
    assert.deepEqual(await page.locator('.ref-sidebar').boundingBox(), sidebar, 'long-list scroll does not move sidebar');
    await page.screenshot({ path: path.join(output, 'fixed-sidebar-scrolled.png'), animations: 'disabled' });
    const visibleKey = await main.evaluate(node => {
      const box = node.getBoundingClientRect();
      return [...node.querySelectorAll('[data-selection-scope="asr"]:not([data-selection-master])')]
        .find(input => { const rect = input.getBoundingClientRect(); return rect.top > box.top + 50 && rect.bottom < box.bottom - 50; })?.dataset.selectionFocus;
    });
    assert.ok(visibleKey, 'there is a visible timeline checkbox in the scrolled list');
    await page.locator(`[data-selection-focus="${visibleKey}"]`).click();
    assert.equal(await main.evaluate(node => node.scrollTop), 700, 'selection redraw keeps main scroll position');
    assert.deepEqual(await page.locator('.ref-sidebar').boundingBox(), sidebar, 'selection redraw keeps sidebar fixed');
    await page.locator('a[href="#/home"]').click();
    await page.waitForFunction(() => document.querySelector('.ref-main')?.dataset.route === '/home');
    assert.equal(await main.evaluate(node => node.scrollTop), 0, 'navigation starts the next page at the top');
    results.push({ route: 'asr', checks: '40-row scroll, themed scrollbar, fixed sidebar and scroll preservation' });
    await page.close();
    const qc = (await openPage('subtitle-qc')).page;
    await qc.locator('#qc-timeline').selectOption('2');
    assert.equal(await qc.locator('#qc-timeline').inputValue(), '2', 'native dropdown selection still works');
    await qc.locator('#qc-timeline').focus();
    await qc.screenshot({ path: path.join(output, 'native-dropdown-dark.png'), animations: 'disabled' });
    results.push({ route: 'subtitle-qc', checks: 'native timeline selection works with dark text and popup styling' });
    await qc.close();
  }
} finally {
  await browser.close();
  await writeFile(path.join(output, 'report.json'), JSON.stringify(results, null, 2));
}
console.log(`UI verification passed: ${results.length} scenarios. Screenshots: ${output}`);
