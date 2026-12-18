import { chromium } from 'playwright';
import { existsSync } from 'node:fs';
import { mkdir, writeFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
const output = new URL('./artifacts/visual/actual/', import.meta.url);
const targets = [
  ['home', 1672, 941],
  ['project-init', 1586, 992],
  ['script-manager', 1586, 992],
  ['voice-clone', 1586, 992],
  ['voice-separation', 1586, 992],
  ['asr', 1586, 992],
  ['subtitle-qc', 1586, 992],
  ['picture-qc', 1586, 992],
  ['black-frame', 1586, 992],
  ['task-center', 1586, 992],
];
await mkdir(output, { recursive:true });
const installedChrome = 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe';
const browser = await chromium.launch({ headless:true, ...(existsSync(installedChrome) ? { executablePath: installedChrome } : {}) });
const report=[];
const failures=[];
for (const [page,width,height] of targets) {
  const view=await browser.newPage({viewport:{width,height},deviceScaleFactor:1});
  const pageErrors=[];
  view.on('pageerror', error => pageErrors.push(error.message));
  await view.goto(`http://127.0.0.1:4173/${page}`);
  await view.evaluate(() => document.fonts.ready);
  const guideCount = await view.locator('[data-action="guide"]').count();
  const guideTextCount = await view.getByText('使用指南', { exact:true }).count();
  await view.screenshot({path:fileURLToPath(new URL(`${page}.png`,output)),animations:'disabled',caret:'hide',scale:'css'});
  report.push({page,viewport:`${width}x${height}`,actual:`actual/${page}.png`,pageErrors,guideCount,guideTextCount});
  if (pageErrors.length || guideCount || guideTextCount) failures.push({page,pageErrors,guideCount,guideTextCount});
  await view.close();
}

async function openScriptManagerAs(role) {
  const view = await browser.newPage({viewport:{width:1586,height:992},deviceScaleFactor:1});
  await view.addInitScript(({ currentRole }) => {
    const user = { username: currentRole === 'admin' ? 'administrator' : 'editor', role: currentRole };
    localStorage.setItem('duanju.token', 'visual-test-token');
    localStorage.setItem('duanju.user', JSON.stringify(user));
    window.subtitleQc = {
      api: async ({ path }) => {
        if (path === '/api/auth/me') return { user };
        if (path === '/api/scripts') return { projects: [{ id:'pending-1', title:'测试剧本', status:'pending', episode_count:12, display_mode:'portrait', created_by:'editor' }] };
        if (path === '/api/scripts/pending') return { projects: [{ id:'pending-1', title:'测试剧本', status:'pending' }] };
        if (path.endsWith('/episodes')) return { episodes:[] };
        if (path === '/api/qc/jobs') return { jobs:[] };
        return {};
      },
    };
  }, { currentRole: role });
  await view.goto('http://127.0.0.1:4173/script-manager');
  await view.waitForLoadState('networkidle');
  return view;
}

const adminView = await openScriptManagerAs('admin');
const adminReviewCount = await adminView.locator('[data-action="script-approve"], [data-action="script-reject"]').count();
if (adminReviewCount !== 2) failures.push({page:'script-manager-admin',adminReviewCount});
await adminView.screenshot({path:fileURLToPath(new URL('script-manager-admin.png',output)),animations:'disabled',caret:'hide',scale:'css'});
report.push({page:'script-manager-admin',viewport:'1586x992',actual:'actual/script-manager-admin.png',adminReviewCount});
await adminView.close();

const editorView = await openScriptManagerAs('user');
const editorReviewCount = await editorView.locator('[data-action="script-approve"], [data-action="script-reject"]').count();
if (editorReviewCount !== 0) failures.push({page:'script-manager-user',editorReviewCount});
report.push({page:'script-manager-user',viewport:'1586x992',editorReviewCount});
await editorView.close();

const asrView = await browser.newPage({viewport:{width:1586,height:992},deviceScaleFactor:1});
await asrView.addInitScript(() => {
  localStorage.setItem('duanju.token', 'visual-test-token');
  localStorage.setItem('duanju.user', JSON.stringify({ username:'editor', role:'user' }));
  window.subtitleQc = {
    listTimelines: async () => [
      { index:1, name:'EP01_正片', fps:25, duration:'00:01:42:12', subtitleTracks:1, subtitleItems:0 },
      { index:2, name:'第02集_精剪', fps:25, duration:'00:01:36:08', subtitleTracks:1, subtitleItems:12 },
      { index:3, name:'预告片', fps:25, duration:'00:00:30:00', subtitleTracks:0, subtitleItems:0 },
    ],
    api: async ({ path }) => {
      if (path === '/api/auth/me') return { user:{ username:'editor', role:'user' } };
      if (path === '/api/scripts') return { projects:[{ id:8, title:'逆风而行', status:'approved', episode_count:3 }] };
      if (path === '/api/scripts/8/episodes') return { episodes:[
        { id:81, episode_no:1, title:'重逢' },
        { id:82, episode_no:2, title:'误会' },
        { id:83, episode_no:3, title:'和解' },
      ] };
      if (path === '/api/qc/jobs') return { jobs:[] };
      return {};
    },
  };
});
await asrView.goto('http://127.0.0.1:4173/asr');
await asrView.waitForLoadState('networkidle');
await asrView.waitForFunction(() => document.querySelectorAll('.asr-mapping-table tbody tr').length === 3);
const mappedRows = await asrView.locator('.asr-match-state.ok').count();
const inlineErrors = await asrView.locator('.field-error').count();
const duplicateOptions = await asrView.locator('.asr-episode-select option[value="81"]').count();
if (mappedRows !== 2 || inlineErrors !== 1 || duplicateOptions !== 3) failures.push({page:'asr-mapping',mappedRows,inlineErrors,duplicateOptions});
await asrView.screenshot({path:fileURLToPath(new URL('asr-mapping.png',output)),animations:'disabled',caret:'hide',scale:'css'});
report.push({page:'asr-mapping',viewport:'1586x992',actual:'actual/asr-mapping.png',mappedRows,inlineErrors,duplicateOptions});
await asrView.close();

await browser.close();
await writeFile(new URL('../visual-report.json',output),JSON.stringify(report,null,2));
if (failures.length) throw new Error(`Visual validation failed: ${JSON.stringify(failures)}`);
