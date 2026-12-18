import { createIcons, BookOpen, Captions, CheckCircle2, ChevronDown, ChevronRight, ClipboardCheck, Copy, Download, FileText, Folder, FolderPlus, Gauge, History, House, Layers3, ListChecks, LoaderCircle, LogIn, Maximize2, Menu, Mic2, Minus, Play, RefreshCw, RotateCcw, ScanLine, Scissors, Search, Settings2, SlidersHorizontal, Sparkles, SquareDashed, Subtitles, Upload, Video, Volume2, X } from 'lucide';
import { AudioLines } from 'lucide';
import julingLogo from './assets/juling-logo.svg';
import './reference-app.css';
import './reference-accessibility.css';
import './reference-pages.css';
import './reference-refinement.css';
import './feature-enhancements.css';
import './juling-refinements.css';
import { createServiceApi, isAuthenticationError } from './service-auth.mjs';
import { readServiceUrl } from './service-url.mjs';
import { createSelectionControls, checkboxMarkup } from './selection-controls.mjs';

const ASR_LANGUAGES = new Map([
  ['Chinese', '普通话'], ['Cantonese', '粤语'], ['English', '英语'],
  ['Japanese', '日语'], ['Korean', '韩语'], ['French', '法语'],
  ['German', '德语'], ['Spanish', '西班牙语'], ['Italian', '意大利语'],
  ['Portuguese', '葡萄牙语'], ['Russian', '俄语'],
]);
const storedAsrLanguage = localStorage.getItem('duanju.asrLanguage');
const ICONS = { AudioLines, BookOpen, Captions, CheckCircle2, ChevronDown, ChevronRight, ClipboardCheck, Copy, Download, FileText, Folder, FolderPlus, Gauge, History, House, Layers3, ListChecks, LoaderCircle, LogIn, Maximize2, Menu, Mic2, Minus, Play, RefreshCw, RotateCcw, ScanLine, Scissors, Search, Settings2, SlidersHorizontal, Sparkles, SquareDashed, Subtitles, Upload, Video, Volume2, X };
const state = { route: location.protocol === 'file:' ? (location.hash.slice(1) || '/home') : location.pathname, scripts: [], episodes: [], selectedProject: null, selectedEpisode: null, timelines: [], selectedTimelines: new Set(), initEpisodes: [], selectedInitEpisodes: new Set(), initIssues: [], operations: new Set(['scene-cuts', 'normalize', 'tail-frame']), subtitleMode: 'length', subtitleRows: [], subtitleBusy: false, subtitleMaximum: 9, asrOutputDirectory: localStorage.getItem('duanju.asrOutputDir') || '', subtitlePreset: localStorage.getItem('duanju.subtitlePreset') || '', subtitlePresets: [], subtitlePresetsStatus: 'idle', subtitlePresetsError: '', subtitlePresetsTimelineIndex: 0 };
Object.assign(state, {
  asrSelection: new Set(),
  asrLanguage: ASR_LANGUAGES.has(storedAsrLanguage) ? storedAsrLanguage : 'Chinese',
  asrMaximum: '',
  asrSubmitting: false,
  asrCancelRequested: false,
  asrSubmitProgress: { done: 0, total: 0, message: '' },
  asrBatchErrors: [],
});
const selectionControls = createSelectionControls(state);
document.addEventListener('change', event => {
  const input = event.target;
  if (!input.matches('[data-selection-scope]')) return;
  event.stopImmediatePropagation();
  if (selectionControls.change(input)) render();
}, true);
function storedUser() {
  try { return JSON.parse(localStorage.getItem('duanju.user') || 'null'); }
  catch { localStorage.removeItem('duanju.user'); return null; }
}
const service = {
  url: readServiceUrl(localStorage),
  token: localStorage.getItem('duanju.token') || '',
  user: storedUser(),
};
const icon = (name, cls = '') => `<i class="${cls}" data-lucide="${name}"></i>`;
const escapeHtml = (value = '') => String(value).replace(/[&<>'"]/g, char => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', "'": '&#039;', '"': '&quot;' })[char]);

let serviceSessionExpired = false;
const api = createServiceApi({
  service,
  getBridge: () => window.subtitleQc,
  onSessionExpired: expireServiceSession,
});

function expireServiceSession() {
  if (serviceSessionExpired) return;
  serviceSessionExpired = true;
  service.token = '';
  service.user = null;
  localStorage.removeItem('duanju.token');
  localStorage.removeItem('duanju.user');
  taskMonitor.stop();
  Object.assign(state, {
    jobs: [], scripts: [], episodes: [], pendingScripts: [],
    selectedProject: null, selectedEpisode: null,
    voiceProfiles: [],
  });
  render();
  loginDialog();
  toast('登录已过期，请重新连接本地服务。', true);
}
function toast(message, error = false) { document.querySelector('.toast')?.remove(); const node = document.createElement('div'); node.className = 'toast'; node.style.borderColor = error ? 'rgba(255,98,93,.72)' : ''; node.textContent = message; document.body.append(node); setTimeout(() => node.remove(), 4200); }
function bindIcons() { createIcons({ icons: ICONS, attrs: { 'stroke-width': 1.8, 'aria-hidden': 'true' } }); }
function navLink(path, label, name, active = false) { return `<a class="nav-link ${active ? 'active' : ''}" href="#${path}">${icon(name)}${label}</a>`; }
function navGroup(label, name, items) {
  const active = items.some(item => state.route === item.path);
  const destination = items.find(item => state.route === item.path)?.path || items[0]?.path || '/home';
  return `<div class="nav-group"><a class="nav-group-trigger ${active ? 'active' : ''}" href="#${destination}" aria-label="打开${escapeHtml(label)}">${icon(name)}<span>${escapeHtml(label)}</span>${icon('chevron-right', 'nav-group-arrow')}</a>${items.map(item => `<a class="nav-sub ${state.route === item.path ? 'active' : ''}" href="#${item.path}">${item.label}</a>`).join('')}</div>`;
}
function layout(content) {
  const subtitleRoutes = [{ path: '/asr', label: '自动上字幕' }, { path: '/subtitle-qc', label: '字幕质检' }, { path: '/subtitle-export', label: '字幕导出' }];
  const audioRoutes = [{ path: '/voice-clone', label: '音色克隆' }, { path: '/tts', label: '文本转语音' }, { path: '/voice-separation', label: '人声分离' }];
  const qualityRoutes = [{ path: '/picture-qc', label: '画面质检' }, { path: '/black-frame', label: '黑帧检测' }];
  return `<div class="ref-app"><aside class="ref-sidebar"><div class="ref-brand"><span class="brand-mark"><i></i><i></i><i></i><i></i></span><div><b>ShortDrama QC</b><small>DaVinci Resolve 插件</small></div></div><nav class="ref-nav">${navLink('/home', '首页', 'house', state.route === '/home')}${navLink('/project-init', '项目初始化', 'folder-plus', state.route === '/project-init')}${navLink('/batch-process', '批量处理', 'layers-3', state.route === '/batch-process')}<div class="nav-label">创作</div>${navGroup('字幕处理', 'captions', subtitleRoutes)}${navLink('/script-manager', '剧本管理', 'file-text', state.route === '/script-manager')}${navGroup('音频处理', 'volume-2', audioRoutes)}<div class="nav-label">质检</div>${navGroup('画面质检', 'scan-line', qualityRoutes)}${navLink('/task-center', '任务中心', 'list-checks', state.route === '/task-center')}</nav><button class="ref-account" data-action="login"><span class="account-avatar">登</span><span><b>${service.token ? '已连接本地服务' : '连接本地服务'}</b><small>${service.token ? service.url : '点击登录后使用在线能力'}</small></span></button><div class="ref-version"><span>v1.0.0</span><span>v1.0.0</span></div></aside><main class="ref-main"><header class="ref-topbar"><span><i class="connection-dot"></i>Resolve ${window.subtitleQc ? '已连接' : '预览模式'}</span></header>${content}</main></div>`;
}
function pageHead(title, description, actions = '') { return `<header class="page-head"><h1>${title}</h1><p>${description}</p>${actions ? `<div class="page-head-actions">${actions}</div>` : ''}</header>`; }
function emptyState(title, description) { return `<div class="empty-state"><strong>${escapeHtml(title)}</strong><span>${escapeHtml(description)}</span></div>`; }
function button(label, action, kind = '', iconName = '') { if (label === '使用指南' || action === 'guide') return ''; const busy = (action === 'subtitle-export-run' && state.subtitleExportBusy) || (action.startsWith('picture-qc-run-') && state.pictureBusy) || (action === 'voice-create' && state.voiceCreateBusy)
    || (['init-preflight', 'init-run-refined'].includes(action) && state.initBusy)
    || (['batch-load', 'batch-run', 'batch-clear'].includes(action) && state.batchBusy)
    || (['subtitle-export-browse', 'subtitle-export-run-refined'].includes(action) && state.subtitleExportBusy)
    || (action === 'separation-submit' && state.separationSubmitting); return `<button type="button" class="ui-button ${kind}" data-action="${action}" ${busy ? 'disabled' : ''}>${iconName ? icon(iconName) : ''}${label}</button>`; }

function home() {
  const cards = [{ title: '项目初始化', description: '创建空白模板，统一参数配置', route: '/project-init', icon: 'sliders-horizontal' }, { title: '批量处理', description: '批量导入素材，一键应用流程', route: '/batch-process', icon: 'layers-3', color: 'green' }, { title: '剧本管理', description: '编写与管理剧本内容', route: '/script-manager', icon: 'file-text', color: 'cyan' }, { title: '自动上字幕', description: '识别时间线中的语音并写入字幕轨道', route: '/asr', icon: 'captions', color: 'cyan' }, { title: '音色克隆', description: '克隆音色，定制专属声线', route: '/voice-clone', icon: 'mic-2', color: 'cyan' }, { title: '人声分离', description: '分离人声与背景音轨', route: '/voice-separation', icon: 'volume-2' }, { title: '字幕质检', description: '智能检查字幕问题', route: '/subtitle-qc', icon: 'clipboard-check' }, { title: '黑帧检测', description: '检测中间黑帧片段', route: '/black-frame', icon: 'scan-line', color: 'orange' }];
  const group = (title, subset, wide = false) => `<section class="home-section"><h2><i></i>${title}</h2><div class="home-grid ${wide ? 'two' : ''}">${subset.map(item => `<a class="feature-card" href="#${item.route}"><span class="feature-icon ${item.color || ''}">${icon(item.icon)}</span><span><b>${item.title}</b><small>${item.description}</small></span>${icon('chevron-right')}</a>`).join('')}</div></section>`;
  return layout(`<section class="ref-page ref-home"><div class="home-hero"><h1>功能工作台</h1><p>选择一项功能开始处理</p></div>${group('准备', cards.slice(0, 2), true)}${group('创作', cards.slice(2, 6))}${group('质检', cards.slice(6))}</section>`);
}
function projectInit() {
  const timelines = state.timelines;
  const episodes = state.initEpisodes;
  const selectableEpisodes = episodes.filter(item => item.eligible && !item.hasConflict);
  const selectedCount = state.selectedInitEpisodes.size;
  return layout(`<section class="ref-page">${pageHead('项目初始化', '检测媒体池“素材”媒体夹，预创建时间线并可选执行后处理', `${button('使用指南', 'guide', '', 'book-open')}${button('历史记录', 'history', '', 'history')}`)}<div class="init-layout"><section class="panel init-card"><div class="step-title"><h2>1. 检测媒体池素材</h2><span class="success">${icon('check-circle-2')} 检测完成</span></div><p>自动读取 Resolve 媒体池中“素材”媒体夹下的分集文件夹。</p>${button('重新检测', 'init-preflight', '', 'refresh-cw')}<div class="metric-row"><div class="metric-card">${icon('folder')}<b>${episodes.length || '—'}</b><small>检测到的媒体夹</small></div><div class="metric-card">${icon('video')}<b>${selectableEpisodes.length || '—'}</b><small>可预创建时间线</small></div></div></section><section class="panel"><div class="panel-title"><h2>2. 预创建时间线名称</h2><small>已选择 ${selectedCount} / ${selectableEpisodes.length} 个</small></div><div class="timeline-picker"><div class="timeline-head init-timeline-head"><input class="check" type="checkbox" data-action="init-select-all" aria-label="全选预创建时间线" ${selectableEpisodes.length && selectedCount === selectableEpisodes.length ? 'checked' : ''}><span>素材媒体夹</span><span>时间线名称</span></div><div class="timeline-list">${episodes.length ? episodes.map(item => `<div class="data-row init-timeline-row ${item.eligible && !item.hasConflict ? '' : 'is-unavailable'}"><input class="check init-episode-check" type="checkbox" value="${escapeHtml(item.name)}" aria-label="选择 ${escapeHtml(item.name)}" ${state.selectedInitEpisodes.has(item.name) ? 'checked' : ''} ${item.eligible && !item.hasConflict ? '' : 'disabled'}><span>${escapeHtml(item.name)}</span><span>${item.timelineName ? escapeHtml(item.timelineName) : '未识别集数'}</span></div>`).join('') : '<p class="empty">未检测到“素材”媒体夹下可预创建时间线的媒体夹。点击“重新检测”读取当前 Resolve 项目。</p>'}</div><div class="picker-actions">${button('全选', 'init-select-all')}${button('取消全选', 'init-clear-selection')}${button('重新检测', 'init-preflight')}</div></div></section></div><div class="init-bottom"><section class="panel compact-panel"><h2>3. 选择模板时间线</h2><p>选择用于复制的模板时间线设置。</p><select id="init-template"><option value="">选择当前项目的模板时间线</option>${timelines.map(item => `<option value="${item.index}">${escapeHtml(item.name)}</option>`).join('')}</select><p>${icon('circle-alert')} 模板将决定创建时间线的分辨率、时间格式等参数。</p></section><section class="panel compact-panel"><h2>4. 选择后处理选项 <small>（可选）</small></h2><div class="option-grid"><label class="option-tile"><input type="checkbox" value="scene-cuts" checked> ${icon('scissors')}<span><b>探测场景切点</b><small>自动探测并添加场景切点标记</small></span></label><label class="option-tile"><input type="checkbox" value="normalize" checked> ${icon('volume-2')}<span><b>音频归一化至 0</b><small>对时间线音频执行归一化处理</small></span></label><label class="option-tile"><input type="checkbox" value="tail-frame" checked> ${icon('history')}<span><b>自动制作 2 秒尾帧</b><small>冻结最后一帧并延长为 2 秒</small></span></label></div></section></div><footer class="panel bottom-action"><div>${icon('circle-alert')}<p>将根据以上设置，在当前项目中创建 ${selectedCount} 条时间线<small>操作仅会使用“素材”中已选择的媒体夹。</small></p></div>${button('提交创建', 'init-run', 'primary', 'play')}</footer></section>`);
}
function batch() {
  const rows = state.timelines;
  const operations = [{ id: 'scene-cuts', title: '探测场景切点', description: '智能分析画面内容，自动识别场景切换点，生成切点标记列表。', output: '切点列表、切点标记、预览帧截图', icon: 'scissors' }, { id: 'normalize', title: '音频归一化', description: '统一音频响度，提升整体听感，符合平台播放标准。', output: '处理后音频、响度报告', icon: 'volume-2', color: 'green' }, { id: 'tail-frame', title: '制作尾帧（2秒）', description: '为每条时间线自动生成 2 秒转场尾帧，满足预览和归档需求。', output: '转场视频片段（2秒）', icon: 'layers-3', color: 'orange' }];
  return layout(`<section class="ref-page">${pageHead('批量处理', '选择多个时间线并直接执行批量操作')}<div class="batch-layout"><section class="panel batch-main"><div class="panel-title"><h2>选择时间线</h2>${button('刷新', 'batch-load', '', 'refresh-cw')}</div><div class="selection-bar"><span><input class="check" type="checkbox" data-action="select-all" ${rows.length && state.selectedTimelines.size === rows.length ? 'checked' : ''}> 已选择 <em>${state.selectedTimelines.size}</em> 条时间线　<small>（共 ${rows.length} 条）</small></span><button class="jump" data-action="clear-selection">清除选择</button></div><table class="data-table"><thead><tr><th></th><th>时间线名称</th><th>分辨率</th><th>帧率</th><th>时长</th><th>操作</th></tr></thead><tbody>${rows.length ? rows.map(item => `<tr><td><input class="check timeline-check" type="checkbox" value="${item.index}" ${state.selectedTimelines.has(item.index) ? 'checked' : ''}></td><td>${escapeHtml(item.name)}</td><td>—</td><td>${escapeHtml(item.fps || '—')} fps</td><td>—</td><td>${button('查看', 'timeline-preview', '', '')}</td></tr>`).join('') : '<tr><td colspan="6" class="empty">尚未加载真实时间线。点击刷新读取当前 Resolve 项目。</td></tr>'}</tbody></table><div class="pagination">${button('‹', 'page-prev')}${button('1', 'page-one', 'primary')}${button('2', 'page-two')}${button('3', 'page-three')}${button('›', 'page-next')}</div></section><aside class="panel"><div class="panel-title"><h2>选择操作</h2><small>可选择多个操作</small></div><div class="operation-list">${operations.map(item => `<article class="operation-card"><label class="toggle"><input type="checkbox" value="${item.id}" ${state.operations.has(item.id) ? 'checked' : ''}><i></i></label><span class="op-icon ${item.color || ''}">${icon(item.icon)}</span><h3>${item.title}</h3><p>${item.description}</p><small>输出内容</small><b>${item.output}</b></article>`).join('')}</div><div class="selection-bar"><span>${icon('check-circle-2')} 已选 <em>${state.selectedTimelines.size}</em> 条时间线 · 已选 ${state.operations.size} 项操作</span></div><div class="batch-footer">${button('取消', 'clear-selection')}${button('提交处理', 'batch-run', 'primary', 'play')}</div></aside></div></section>`);
}
function scripts() {
  const selected = state.selectedProject;
  return layout(`<section class="ref-page">${pageHead('剧本管理', '管理您的短剧剧本，快速定位集数内容，提升质检与制作效率')}<div class="script-layout"><section class="panel script-panel"><div class="panel-title"><h2>剧本列表</h2>${button('上传剧本', 'upload-script', 'primary', 'upload')}</div><div class="script-items">${state.scripts.length ? state.scripts.map(project => `<button class="script-item ${selected?.id === project.id ? 'active' : ''}" data-project-id="${project.id}">${icon('file-text')}<span><b>${escapeHtml(project.title || project.name || '未命名剧本')}</b><small>${project.episode_count || 0} 集｜${escapeHtml(project.display_mode || '—')}｜${escapeHtml(project.created_at || project.updated_at || '')}</small></span></button>`).join('') : '<p class="empty">尚未加载真实剧本。连接本地服务后会显示已审核的剧本。</p>'}</div></section><section class="panel script-panel"><div class="panel-title"><h2>集数列表</h2><small>${state.episodes.length} 集</small></div><div class="episode-items">${state.episodes.length ? state.episodes.map((episode, index) => `<button class="episode-item ${state.selectedEpisode?.id === episode.id ? 'active' : ''}" data-episode-id="${episode.id}"><span>${icon('play')}<b>${escapeHtml(episode.title || episode.name || `第${index + 1}集`)}</b></span><small>${escapeHtml(episode.duration || '')}</small></button>`).join('') : '<p class="empty">选择左侧剧本后加载真实分集。</p>'}</div></section><section class="panel script-panel"><div class="panel-title"><h2>剧集内容</h2><span>${button('复制内容', 'copy-episode', '', 'copy')}${button('导出 TXT', 'export-episode', '', 'file-text')}</span></div><article class="script-content">${state.selectedEpisode?.content ? escapeHtml(state.selectedEpisode.content) : '选择分集后显示真实剧本内容。'}</article></section></div></section>`);
}
function subtitleQc() {
  const isRepeat = state.subtitleMode === 'repeat';
  const rows = state.subtitleRows;
  const bodyRows = rows.length ? rows.map(row => isRepeat ? `<tr class="qc-jump-row" tabindex="0" title="双击定位到时间线" data-jump-index="${row.timelineIndex ?? ''}" data-jump-frame="${row.startFrame ?? row.frame ?? ''}"><td>${escapeHtml(row.timeline || row.name || '—')}</td><td>${escapeHtml(row.start || row.timecode || '—')}</td><td>${escapeHtml(row.previousText || row.previous || '—')}/${escapeHtml(row.text || row.current || row.content || '—')}</td><td>${escapeHtml(row.overlap || '—')}</td></tr>` : `<tr><td><input class="check" type="checkbox"></td><td>${escapeHtml(row.timeline || '—')}</td><td>${escapeHtml(row.start || row.timecode || '—')}</td><td><span class="tag danger">${Number(row.count) || 0} 字</span></td><td>${escapeHtml(row.text || row.content || '—')}</td><td>上限 ${state.subtitleMaximum} 字</td></tr>`).join('') : `<tr><td colspan="${isRepeat ? 4 : 6}" class="empty">${state.subtitleBusy ? '正在读取当前 Resolve 时间线并执行真实检测…' : '尚未执行检测。请选择模式后点击“开始质检”。'}</td></tr>`;
  return layout(`<section class="ref-page">${pageHead('字幕质检', '检测项目中所有可见的字幕，找出字数和相邻内容重复的问题', button('质检设置', 'qc-settings', '', 'settings-2'))}<div class="qc-tabs"><button class="qc-tab ${!isRepeat ? 'active' : ''}" data-action="qc-length">${icon('captions')} 字幕字数检测</button><button class="qc-tab ${isRepeat ? 'active' : ''}" data-action="qc-repeat">${icon('copy')} 相邻字幕重复检测</button></div><div class="qc-body"><p class="qc-mode-desc">${isRepeat ? '双击任意结果即可定位到对应时间线位置。' : '检测时间线中的字幕字数；字数上限可按当前项目需要调整。'}</p><div class="qc-toolbar"><label>选择时间线<select id="qc-timeline"><option value="all">全部时间线</option>${state.timelines.map(item => `<option value="${item.index}">${escapeHtml(item.name)}</option>`).join('')}</select></label>${isRepeat ? '<label>相似度阈值<input id="qc-threshold" type="number" min="0" max="100" value="90"></label>' : `<label>字数上限<input id="qc-max-chars" type="number" min="1" max="50" value="${state.subtitleMaximum}"></label>`}${button('开始质检', 'qc-run', 'primary', 'play')}</div><div class="qc-layout"><section class="panel qc-results"><div class="panel-title"><h2>${rows.length ? `共 ${rows.length} 条结果` : '检测结果'}</h2>${isRepeat ? '<small>双击结果行定位</small>' : ''}</div><table class="data-table"><thead>${isRepeat ? '<tr><th>时间线</th><th>时间码</th><th>相邻字幕内容</th><th>重复内容</th></tr>' : '<tr><th></th><th>时间线</th><th>时间码</th><th>字数</th><th>字幕内容</th><th>字数上限</th></tr>'}</thead><tbody>${bodyRows}</tbody></table></section><aside class="qc-side">${isRepeat ? `<section class="panel side-card"><h3>检测规则</h3><p class="rule-line">相似度阈值：90%</p><p class="rule-line">最小字符数：3 字</p>${button('编辑规则', 'qc-settings', '', 'settings-2')}</section><section class="panel side-card"><h3>统计概览</h3><div class="stat-list"><span>总时间线<b>${state.timelines.length || '—'}</b></span><span>重复字幕对<b>${rows.length || '—'}</b></span><span>涉及字幕条数<b>${rows.length ? rows.length * 2 : '—'}</b></span></div></section>` : `<section class="panel side-card"><h3>检测说明</h3><p class="rule-line">仅使用当前 Resolve 项目中可见字幕轨道。</p><p class="rule-line">当前字数上限：${state.subtitleMaximum} 字。</p></section>`}</aside></div><footer class="panel bottom-action"><div>${icon('circle-alert')}<p>${rows.length ? `扫描完成，共 ${rows.length} 条问题` : '结果将来自 Resolve 的真实扫描，不展示静态示例数据。'}</p></div>${button(isRepeat ? '提交检测' : '重新检测', 'qc-run', 'primary', 'refresh-cw')}</footer></div></section>`);
}
// Page overrides keep the original reference renderer compact while ensuring the
// production routes consume Resolve and local-service data rather than examples.
Object.assign(state, { voiceProjects: [], voiceProfiles: [], selectedVoiceProject: null });
pictureQc = function pictureQcWithoutTail() {
  const timelines = state.timelines;
  const selected = state.pictureSelection;
  const results = state.pictureRows || [];
  const typeClass = (type) => type === '一帧片段' ? 'purple' : 'warning';
  return layout(`<section class="ref-page picture-qc-page unified-picture-page">${pageHead('画面质检', '只检查一帧片段和黑帧/空画面')}
    <div class="picture-check-grid">
      <article><span>${icon('square-dashed')}</span><div><b>一帧片段检测</b><small>扫描所有视频轨，定位持续 1 帧的异常片段。</small></div><em>已启用</em></article>
      <article><span>${icon('scan-line')}</span><div><b>画面与轨道覆盖检测</b><small>分别检查一帧片段和全轨无素材空档。</small></div><em>已启用</em></article>
    </div>
    <section class="panel picture-select-panel"><div class="export-step-head"><h2>选择时间线</h2><span>已选择 <b>${selected.size}</b> / ${timelines.length}</span></div>
      <div class="table-scroll"><table class="data-table picture-timeline-table"><thead><tr><th class="select-column">选择</th><th>时间线名称</th><th>视频轨</th><th>时长</th><th>帧率</th><th>分辨率</th></tr></thead><tbody>${timelines.map(item => `<tr><td class="select-column"><span class="select-cell"><input class="check picture-qc-check" type="checkbox" value="${item.index}" aria-label="选择 ${escapeHtml(item.name)}" ${selected.has(item.index) ? 'checked' : ''}></span></td><td>${escapeHtml(item.name)}</td><td>${Number(item.videoTracks) || 0}</td><td>${escapeHtml(item.duration || '—')}</td><td>${item.fps || '—'} fps</td><td>${escapeHtml(item.resolution || '—')}</td></tr>`).join('') || '<tr><td colspan="6" class="empty">尚未读取 Resolve 时间线。</td></tr>'}</tbody></table></div>
      <div class="picture-select-footer"><label class="export-all-row"><span class="select-cell"><input class="check" type="checkbox" data-action="picture-qc-all" ${timelines.length && selected.size === timelines.length ? 'checked' : ''}></span>全选（${timelines.length} 条）</label>${state.pictureBusy ? button('取消', 'picture-qc-cancel') : ''}${button(state.pictureBusy ? '正在执行两项检测…' : '执行一帧与黑帧检测', 'picture-qc-run', 'primary', state.pictureBusy ? 'loader-circle' : 'scan-line')}</div>
    </section>
    ${state.pictureBlackError ? `<p class="picture-warning" role="alert">${escapeHtml(state.pictureBlackError)}</p>` : ''}
    <section class="picture-result-section"><section class="panel picture-result-panel"><div class="panel-title"><h2>检测结果 <em>${state.pictureScanned ? `共 ${results.length} 个问题` : '尚未检测'}</em></h2>${results.length ? button('导出列表', 'picture-export', '', 'download') : ''}</div><div class="table-scroll"><table class="data-table"><thead><tr><th>序号</th><th>类型</th><th>时间线</th><th>时间码 / 范围</th><th>轨道</th><th>片段 / 条件</th><th>持续帧</th></tr></thead><tbody>${results.length ? results.map((row, index) => `<tr class="qc-jump-row" tabindex="0" data-jump-index="${row.timelineIndex}" data-jump-frame="${row.startFrame}"><td>${index + 1}</td><td><span class="picture-tag ${typeClass(row.type)}">${escapeHtml(row.type)}</span></td><td>${escapeHtml(row.timeline || '')}</td><td>${escapeHtml(row.start || '')}${row.end ? ` ～ ${escapeHtml(row.end)}` : ''}</td><td>${escapeHtml(row.track || '')}</td><td>${escapeHtml(row.text || '—')}</td><td>${Number(row.duration) || 0}</td></tr>`).join('') : `<tr><td colspan="7" class="empty">${state.pictureScanned ? '未发现一帧片段、空画面或黑帧。' : '选择时间线并开始检测。'}</td></tr>`}</tbody></table></div><p class="picture-hint">双击结果可切换到对应时间线并定位问题起始帧。</p></section></section>
  </section>`);
};

const pictureCheckMeta = {
  'one-frame': {
    title: '一帧片段',
    type: '一帧片段',
    action: 'picture-qc-run-one-frame',
    icon: 'square-dashed',
    description: '读取视频片段时长，定位持续 1 帧的夹帧风险。',
    render: false,
    tagClass: 'purple',
  },
  'track-empty': {
    title: '轨道空素材',
    type: '轨道空素材',
    action: 'picture-qc-run-track-empty',
    icon: 'layers',
    description: '读取视频轨覆盖范围，找出全轨无素材的空档。',
    render: false,
    tagClass: 'warning',
  },
};
const pictureCheckOrder = ['one-frame', 'track-empty'];

function pictureRowsFor(mode) {
  const report = state.pictureReports?.[mode];
  const meta = pictureCheckMeta[mode];
  return (report?.rows || []).map((row) => ({ ...row, type: meta.type }));
}

function allPictureRows() {
  return pictureCheckOrder.flatMap((mode) => pictureRowsFor(mode));
}

function pictureCheckStatus(mode) {
  const report = state.pictureReports?.[mode];
  if (state.pictureBusyKind === mode) return state.pictureCancelRequested ? `正在取消…` : `正在检测…`;
  if (!report) return state.pictureErrors?.[mode] ? `检测失败` : `尚未检测`;
  if (report.cancelled) return `已取消 · ${pictureRowsFor(mode).length} 项`;
  if (state.pictureErrors?.[mode]) return `部分完成 · ${pictureRowsFor(mode).length} 项`;
  return `已完成 · ${pictureRowsFor(mode).length} 项`;
}

function pictureCheckTable(mode) {
  const meta = pictureCheckMeta[mode];
  const rows = pictureRowsFor(mode);
  const fallback = state.pictureErrors?.[mode] || (state.pictureReports?.[mode] ? `未发现符合条件的问题。` : `尚未执行此项检测。`);
  const body = rows.length
    ? rows.map((row, index) => `<tr class="qc-jump-row" tabindex="0" title="双击定位到时间线" data-jump-index="${row.timelineIndex}" data-jump-frame="${row.startFrame}"><td>${index + 1}</td><td><span class="picture-tag ${meta.tagClass}">${escapeHtml(meta.type)}</span></td><td>${escapeHtml(row.timeline || '')}</td><td>${escapeHtml(row.start || '')}${row.end ? ` ～ ${escapeHtml(row.end)}` : ''}</td><td>${escapeHtml(row.track || (mode === 'track-empty' ? '所有视频轨' : ''))}</td><td>${escapeHtml(row.text || '—')}</td><td>${Number(row.duration) || 0}</td></tr>`).join('')
    : `<tr><td colspan="7" class="empty">${escapeHtml(fallback)}</td></tr>`;
  return `<div class="table-scroll"><table class="data-table"><thead><tr><th>序号</th><th>类型</th><th>时间线</th><th>时间码 / 范围</th><th>轨道</th><th>片段 / 条件</th><th>持续帧</th></tr></thead><tbody>${body}</tbody></table></div><p class="picture-hint">双击结果可切换到对应时间线并定位问题起始帧。</p>`;
}

function pictureReportSection(mode) {
  const meta = pictureCheckMeta[mode];
  const rows = pictureRowsFor(mode);
  const error = state.pictureErrors?.[mode];
  return `<section class="panel picture-result-panel"><div class="panel-title"><h2>${meta.title}结果 <em>${rows.length} 个问题</em></h2><small>${pictureCheckStatus(mode)}</small></div>${error ? `<p class="picture-warning" role="alert">${escapeHtml(error)}</p>` : ''}${pictureCheckTable(mode)}</section>`;
}

pictureQc = function pictureQcSplitChecks() {
  const timelines = state.timelines;
  const selected = state.pictureSelection;
  const reportModes = pictureCheckOrder.filter((mode) => state.pictureReports?.[mode] || state.pictureErrors?.[mode]);
  const cards = pictureCheckOrder.map((mode) => {
    const meta = pictureCheckMeta[mode];
    const busy = state.pictureBusy;
    const cardState = state.pictureBusy
      ? (state.pictureBusyKind === mode ? pictureCheckStatus(mode) : `等待当前检测结束`)
      : pictureCheckStatus(mode);
    return `<article class="picture-check-card ${meta.render ? 'requires-render' : 'metadata-only'}"><span>${icon(meta.icon)}</span><div class="picture-card-copy"><b>${meta.title}</b><small>${meta.description}</small><em class="picture-card-badge">${meta.render ? '需要渲染' : '无需渲染'}</em><strong class="picture-card-state">${cardState}</strong></div>${busy ? `<span class="picture-card-action">${cardState}</span>` : button('开始检测', meta.action, 'secondary', 'play')}</article>`;
  }).join('');
  const reports = reportModes.length ? reportModes.map(pictureReportSection).join('') : emptyState('还没有检测报告', '请选择时间线后，从上方选择一项检测。');
  return layout(`<section class="ref-page picture-qc-page unified-picture-page">${pageHead('画面质检', '检查时间线中的一帧片段与轨道空素材。')}<div class="picture-check-grid">${cards}</div><section class="panel picture-select-panel"><div class="export-step-head"><h2>选择时间线</h2>${selectionControls.count('picture')}</div><p class="picture-scan-note">这两项检查只读取 Resolve 时间线与轨道数据，不会渲染视频。</p><div class="table-scroll"><table class="data-table picture-timeline-table"><thead><tr><th class="select-column">${selectionControls.master('picture')}</th><th>时间线名称</th><th>视频轨</th><th>时长</th><th>帧率</th><th>分辨率</th></tr></thead><tbody>${timelines.map((item) => `<tr><td class="select-column">${selectionControls.row('picture', item, { className: 'picture-qc-check' })}</td><td>${escapeHtml(item.name)}</td><td>${Number(item.videoTracks) || 0}</td><td>${escapeHtml(item.duration || '—')}</td><td>${item.fps || '—'} fps</td><td>${escapeHtml(item.resolution || '—')}</td></tr>`).join('') || '<tr><td colspan="6" class="empty">尚未读取 Resolve 时间线。</td></tr>'}</tbody></table></div>${state.pictureBusy ? `<div class="picture-select-footer">${button('取消当前检测', 'picture-qc-cancel', 'secondary', 'x')}</div>` : ''}</section><section class="picture-report-stack">${reports}</section>${allPictureRows().length ? button('导出全部结果', 'picture-export', '', 'download') : ''}</section>`);
};

Object.assign(state, {
  subtitleExportSelection: new Set(),
  subtitleExportDirectory: '',
  subtitleExportBusy: false,
  subtitleExportResult: null,
  pictureSelection: new Set(),
  pictureRows: [],
  pictureReports: { 'one-frame': null, 'track-empty': null },
  pictureErrors: {},
  pictureBusy: false,
  pictureBusyKind: '',
  pictureCancelRequested: false,
  pictureScanned: false,
});


function subtitleExport() {
  const rows = state.timelines;
  const selected = state.subtitleExportSelection;
  const result = state.subtitleExportResult;
  return layout(`<section class="ref-page subtitle-export-page">${pageHead('字幕导出', '将时间线中的原生字幕轨直接导出为标准 SRT 文件', button('使用指南', 'guide', '', 'book-open'))}<section class="panel export-step"><div class="export-step-head"><h2>1. 选择时间线</h2><span>已选择 <b>${selected.size}</b> / ${rows.length} 条时间线</span></div><p>支持多选。每条时间线会读取所有原生字幕轨；如需合并输出，可在下一步开启合并。</p><div class="table-scroll"><table class="data-table export-timeline-table"><thead><tr><th class="select-column"><span class="select-cell"><input class="check" type="checkbox" data-action="subtitle-export-all" aria-label="全选时间线" ${rows.length && selected.size === rows.length ? 'checked' : ''}></span></th><th>时间线名称</th><th>时长</th><th>帧率</th><th>分辨率</th><th>视频轨道</th></tr></thead><tbody>${rows.length ? rows.map(item => `<tr><td class="select-column"><span class="select-cell"><input class="check subtitle-export-check" type="checkbox" value="${item.index}" aria-label="选择 ${escapeHtml(item.name)}" ${selected.has(item.index) ? 'checked' : ''}></span></td><td>${escapeHtml(item.name)}</td><td>${escapeHtml(item.duration || '—')}</td><td>${escapeHtml(item.fps || '—')} fps</td><td>${escapeHtml(item.resolution || '—')}</td><td>${Number(item.videoTracks) || 0}</td></tr>`).join('') : '<tr><td colspan="6" class="empty">尚未读取时间线。请在 DaVinci Resolve 中打开项目后刷新此页面。</td></tr>'}</tbody></table></div><label class="export-all-row"><span class="select-cell"><input class="check" type="checkbox" data-action="subtitle-export-all" ${rows.length && selected.size === rows.length ? 'checked' : ''}></span>全选（${rows.length} 条）</label></section><section class="panel export-step export-options"><h2>2. 导出选项</h2><label class="switch-row">合并为单个文件<input id="subtitle-export-merge" type="checkbox"><i></i></label><p>开启后按所选时间线的顺序合并为一个 SRT 文件，并在每条时间线之间预留 1 秒。</p></section><section class="panel export-step export-directory"><h2>3. 导出路径</h2><label>保存路径<input id="subtitle-export-directory" value="${escapeHtml(state.subtitleExportDirectory)}" placeholder="请选择输出文件夹" readonly></label>${button('浏览', 'subtitle-export-browse', '', 'folder')}${state.subtitleExportDirectory ? `<small>将导出到：${escapeHtml(state.subtitleExportDirectory)}</small>` : ''}</section>${result ? `<section class="panel export-result"><h2>${icon('check-circle-2')} 导出完成</h2><p>共写入 ${result.totalSubtitles} 条字幕，生成 ${result.files.length} 个 SRT 文件。</p>${result.files.map(file => `<div><b>${escapeHtml(file.timeline)}</b><small>${escapeHtml(file.filePath)} · ${file.subtitles} 条</small></div>`).join('')}</section>` : ''}<footer class="export-action">${button(state.subtitleExportBusy ? '正在导出…' : `开始导出（已选择 ${selected.size} 条时间线）`, 'subtitle-export-run', 'primary', state.subtitleExportBusy ? 'loader-circle' : 'download')}</footer></section>`);
}

function pictureQc() {
  const rows = state.timelines;
  const selected = state.pictureSelection;
  const results = state.pictureRows;
  const typeClass = (type) => type === '一帧片段' ? 'purple' : 'warning';
  return layout(`<section class="ref-page picture-qc-page">${pageHead('画面质检', '检测时间线中的一帧片段与无素材画面区间，结果支持双击精确定位', button('使用指南', 'guide', '', 'book-open'))}${state.pictureScanned ? `<section class="picture-result-section"><div class="picture-collapse"><b>1. 已选择时间线</b><span>${selected.size} 条 · 点击重新选择</span></div><section class="panel picture-result-panel"><div class="panel-title"><h2>2. 检测结果 <em>共 ${results.length} 个问题</em></h2>${button('导出列表', 'picture-export', '', 'download')}</div><div class="table-scroll"><table class="data-table"><thead><tr><th>序号</th><th>类型</th><th>时间码 / 时间范围</th><th>轨道</th><th>片段名称 / 区域</th><th>持续时间</th></tr></thead><tbody>${results.length ? results.map((row, index) => `<tr class="qc-jump-row" tabindex="0" title="双击定位到时间线" data-jump-index="${row.timelineIndex}" data-jump-frame="${row.startFrame}"><td>${index + 1}</td><td><span class="picture-tag ${typeClass(row.type)}">${row.type}</span></td><td>${escapeHtml(row.start)}${row.end ? ` ～ ${escapeHtml(row.end)}` : ''}</td><td>${escapeHtml(row.track || 'V1 - V' + (row.videoTracks || 1))}</td><td>${escapeHtml(row.text || '无素材区域')}</td><td>${row.duration} 帧</td></tr>`).join('') : '<tr><td colspan="6" class="empty">未发现一帧片段或无素材画面区间。</td></tr>'}</tbody></table></div><p class="picture-hint">双击结果行可切换到对应时间线并定位到问题起始帧。</p></section></section>` : `<section class="panel picture-select-panel"><div class="export-step-head"><h2>1. 选择时间线</h2><span>已选择 <b>${selected.size}</b> / ${rows.length} 条时间线</span></div><p>请选择要检测的时间线（默认选择所有时间线）。检测会直接读取 Resolve 时间线，不渲染视频。</p><div class="table-scroll"><table class="data-table picture-timeline-table"><thead><tr><th class="select-column"><span class="select-cell"><input class="check" type="checkbox" data-action="picture-qc-all" aria-label="全选时间线" ${rows.length && selected.size === rows.length ? 'checked' : ''}></span></th><th>时间线名称</th><th>轨道数</th><th>时长</th><th>帧率</th><th>分辨率</th></tr></thead><tbody>${rows.length ? rows.map(item => `<tr><td class="select-column"><span class="select-cell"><input class="check picture-qc-check" type="checkbox" value="${item.index}" aria-label="选择 ${escapeHtml(item.name)}" ${selected.has(item.index) ? 'checked' : ''}></span></td><td>${escapeHtml(item.name)}</td><td>${Number(item.videoTracks) || 0}（V${Number(item.videoTracks) || 0}）</td><td>${escapeHtml(item.duration || '—')}</td><td>${escapeHtml(item.fps || '—')} fps</td><td>${escapeHtml(item.resolution || '—')}</td></tr>`).join('') : '<tr><td colspan="6" class="empty">尚未读取时间线。请在 DaVinci Resolve 中打开项目后刷新此页面。</td></tr>'}</tbody></table></div><div class="picture-select-footer"><label class="export-all-row"><span class="select-cell"><input class="check" type="checkbox" data-action="picture-qc-all" ${rows.length && selected.size === rows.length ? 'checked' : ''}></span>全选（${rows.length} 条）</label>${button(state.pictureBusy ? '正在检测…' : '开始检测', 'picture-qc-run', 'primary', state.pictureBusy ? 'loader-circle' : 'scan-line')}</div></section>`}</section>`);
}

projectInit = function projectInitProduction() {
  const timelines = state.timelines;
  const episodes = state.initEpisodes;
  const selectable = episodes.filter(item => item.eligible && !item.hasConflict);
  const selected = state.selectedInitEpisodes.size;
  return layout(`<section class="ref-page">${pageHead('项目初始化', '检测媒体池“素材”媒体夹，预创建时间线并可选执行后处理', `${button('使用指南', 'guide', '', 'book-open')}${button('历史记录', 'history', '', 'history')}`)}<div class="init-layout"><section class="panel init-card"><div class="step-title"><h2>1. 检测媒体池素材</h2><span class="success">${icon('check-circle-2')} 检测完成</span></div><p>自动读取 Resolve 媒体池中“素材”媒体夹下的分集文件夹。</p>${button('重新检测', 'init-preflight', '', 'refresh-cw')}<div class="metric-row"><div class="metric-card">${icon('folder')}<b>${episodes.length || '—'}</b><small>检测到的媒体夹</small></div><div class="metric-card">${icon('video')}<b>${selectable.length || '—'}</b><small>可预创建时间线</small></div></div></section><section class="panel"><div class="panel-title"><h2>2. 预创建时间线名称</h2><small>已选择 ${selected} / ${selectable.length} 个</small></div><div class="timeline-picker"><div class="timeline-head init-timeline-head"><span class="select-cell"><input class="check" type="checkbox" data-action="init-select-all" aria-label="全选预创建时间线" ${selectable.length && selected === selectable.length ? 'checked' : ''}></span><span>素材媒体夹</span><span>时间线名称</span></div><div class="timeline-list">${episodes.length ? episodes.map(item => `<div class="data-row init-timeline-row ${item.eligible && !item.hasConflict ? '' : 'is-unavailable'}"><span class="select-cell"><input class="check init-episode-check" type="checkbox" value="${escapeHtml(item.name)}" aria-label="选择 ${escapeHtml(item.name)}" ${state.selectedInitEpisodes.has(item.name) ? 'checked' : ''} ${item.eligible && !item.hasConflict ? '' : 'disabled'}></span><span>${escapeHtml(item.name)}</span><span>${item.timelineName ? escapeHtml(item.timelineName) : '未识别集数'}</span></div>`).join('') : '<p class="empty">未检测到“素材”媒体夹下可预创建时间线的媒体夹。点击“重新检测”读取当前 Resolve 项目。</p>'}</div><div class="picker-actions">${button('全选', 'init-select-all')}${button('取消全选', 'init-clear-selection')}${button('重新检测', 'init-preflight')}</div></div></section></div><div class="init-bottom"><section class="panel compact-panel"><h2>3. 模板时间线</h2><p>将自动使用与当前画面方向匹配的模板时间线；帧率沿用模板，不再强制覆盖。</p><select id="init-template" disabled><option>${timelines.length ? '由 Resolve 预检自动选择模板' : '等待读取项目时间线'}</option></select></section><section class="panel compact-panel"><h2>4. 选择后处理选项 <small>（可选）</small></h2><div class="option-grid"><label class="option-tile"><input type="checkbox" value="scene-cuts" checked> ${icon('scissors')}<span><b>探测场景切点</b><small>自动探测并添加场景切点标记</small></span></label><label class="option-tile"><input type="checkbox" value="normalize" checked> ${icon('volume-2')}<span><b>音频归一化至 0</b><small>对时间线音频执行归一化处理</small></span></label><label class="option-tile"><input type="checkbox" value="tail-frame" checked> ${icon('history')}<span><b>自动制作 2 秒尾帧</b><small>冻结最后一帧并延长为 2 秒</small></span></label></div></section></div><footer class="panel bottom-action"><div>${icon('circle-alert')}<p>将根据以上设置，在当前项目中创建 ${selected} 条时间线<small>操作仅会使用“素材”中已选择的媒体夹。</small></p></div>${button('提交创建', 'init-run', 'primary', 'play')}</footer></section>`);
};

batch = function batchProduction() {
  const rows = state.timelines;
  const operations = [{ id: 'scene-cuts', title: '探测场景切点', description: '智能分析画面内容，自动识别场景切换点，生成切点标记列表。', output: '切点列表、切点标记、预览帧截图', icon: 'scissors' }, { id: 'normalize', title: '音频归一化', description: '统一音频响度，提升整体听感，符合平台播放标准。', output: '处理后音频、响度报告', icon: 'volume-2', color: 'green' }, { id: 'tail-frame', title: '制作尾帧（2秒）', description: '为每条时间线自动生成 2 秒转场尾帧，满足预览和归档需求。', output: '转场视频片段（2秒）', icon: 'layers-3', color: 'orange' }];
  return layout(`<section class="ref-page">${pageHead('批量处理', '选择多个时间线并直接执行批量操作')}<div class="batch-layout"><section class="panel batch-main"><div class="panel-title"><h2>选择时间线</h2>${button('刷新', 'batch-load', '', 'refresh-cw')}</div><div class="selection-bar"><span><span class="select-cell inline-select"><input class="check" type="checkbox" data-action="select-all" aria-label="全选时间线" ${rows.length && state.selectedTimelines.size === rows.length ? 'checked' : ''}></span> 已选择 <em>${state.selectedTimelines.size}</em> 条时间线　<small>（共 ${rows.length} 条）</small></span><button class="jump" data-action="clear-selection">清除选择</button></div><table class="data-table batch-timeline-table"><thead><tr><th class="select-column"><span class="select-cell"><input class="check" type="checkbox" data-action="select-all" aria-label="全选时间线" ${rows.length && state.selectedTimelines.size === rows.length ? 'checked' : ''}></span></th><th>时间线名称</th><th>分辨率</th><th>帧率</th><th>时长</th></tr></thead><tbody>${rows.length ? rows.map(item => `<tr><td class="select-column"><span class="select-cell"><input class="check timeline-check" type="checkbox" value="${item.index}" aria-label="选择 ${escapeHtml(item.name)}" ${state.selectedTimelines.has(item.index) ? 'checked' : ''}></span></td><td>${escapeHtml(item.name)}</td><td>${escapeHtml(item.resolution || '—')}</td><td>${escapeHtml(item.fps || '—')} fps</td><td>${escapeHtml(item.duration || '—')}</td></tr>`).join('') : '<tr><td colspan="5" class="empty">尚未加载真实时间线。点击刷新读取当前 Resolve 项目。</td></tr>'}</tbody></table><div class="pagination">${button('‹', 'page-prev')}${button('1', 'page-one', 'primary')}${button('›', 'page-next')}</div></section><aside class="panel"><div class="panel-title"><h2>选择操作</h2><small>可选择多个操作</small></div><div class="operation-list">${operations.map(item => `<article class="operation-card"><label class="toggle"><input type="checkbox" value="${item.id}" ${state.operations.has(item.id) ? 'checked' : ''}><i></i></label><span class="op-icon ${item.color || ''}">${icon(item.icon)}</span><h3>${item.title}</h3><p>${item.description}</p><small>输出内容</small><b>${item.output}</b></article>`).join('')}</div><div class="selection-bar"><span>${icon('check-circle-2')} 已选 <em>${state.selectedTimelines.size}</em> 条时间线 · 已选 ${state.operations.size} 项操作</span></div><div class="batch-footer">${button('取消', 'clear-selection')}${button('提交处理', 'batch-run', 'primary', 'play')}</div></aside></div></section>`);
};

subtitleQc = function subtitleQcProduction() {
  const isRepeat = state.subtitleMode === 'repeat';
  const rows = state.subtitleRows;
  const bodyRows = rows.length ? rows.map(row => `<tr class="qc-jump-row" tabindex="0" title="双击定位到时间线" data-jump-index="${row.timelineIndex ?? ''}" data-jump-frame="${row.startFrame ?? row.frame ?? ''}"><td>${escapeHtml(row.timeline || row.name || '—')}</td><td>${escapeHtml(row.start || row.timecode || '—')}</td>${isRepeat ? `<td>${escapeHtml(row.previousText || row.previous || '—')}/${escapeHtml(row.text || row.current || row.content || '—')}</td><td>${escapeHtml(row.overlap || '—')}</td>` : `<td><span class="tag danger">${Number(row.count) || 0} 字</span></td><td>${escapeHtml(row.text || row.content || '—')}</td>`}</tr>`).join('') : `<tr><td colspan="${isRepeat ? 4 : 4}" class="empty">${state.subtitleBusy ? '正在读取当前 Resolve 时间线并执行真实检测…' : '尚未执行检测。请选择模式后点击“开始质检”。'}</td></tr>`;
  return layout(`<section class="ref-page">${pageHead('字幕质检', '检测项目中所有可见的字幕，找出字数和相邻内容重复的问题', button('质检设置', 'qc-settings', '', 'settings-2'))}<div class="qc-tabs"><button class="qc-tab ${!isRepeat ? 'active' : ''}" data-action="qc-length">${icon('captions')} 字幕字数检测</button><button class="qc-tab ${isRepeat ? 'active' : ''}" data-action="qc-repeat">${icon('copy')} 相邻字幕重复检测</button></div><div class="qc-body"><p class="qc-mode-desc">${isRepeat ? '双击任意结果即可定位到对应时间线位置。' : '检测时间线中的字幕字数；字数上限可按当前项目需要调整，双击结果可定位。'}</p><div class="qc-toolbar"><label>选择时间线<select id="qc-timeline"><option value="all">全部时间线</option>${state.timelines.map(item => `<option value="${item.index}">${escapeHtml(item.name)}</option>`).join('')}</select></label>${isRepeat ? '<label>相似度阈值<input id="qc-threshold" type="number" min="0" max="100" value="90"></label>' : `<label>字数上限<input id="qc-max-chars" type="number" min="1" max="50" value="${state.subtitleMaximum}"></label>`}${button('开始质检', 'qc-run', 'primary', 'play')}</div><div class="qc-layout"><section class="panel qc-results"><div class="panel-title"><h2>${rows.length ? `共 ${rows.length} 条结果` : '检测结果'}</h2><small>双击结果行定位</small></div><table class="data-table"><thead>${isRepeat ? '<tr><th>时间线</th><th>时间码</th><th>相邻字幕内容</th><th>重复内容</th></tr>' : '<tr><th>时间线</th><th>时间码</th><th>字数</th><th>字幕内容</th></tr>'}</thead><tbody>${bodyRows}</tbody></table></section><aside class="qc-side"><section class="panel side-card"><h3>检测说明</h3><p class="rule-line">仅使用当前 Resolve 项目中可见字幕轨道。</p><p class="rule-line">${isRepeat ? '双击行即可精确定位到字幕位置。' : `当前字数上限：${state.subtitleMaximum} 字。`}</p></section></aside></div><footer class="panel bottom-action"><div>${icon('circle-alert')}<p>${rows.length ? `扫描完成，共 ${rows.length} 条问题` : '结果将来自 Resolve 的真实扫描，不展示静态示例数据。'}</p></div>${button(isRepeat ? '提交检测' : '重新检测', 'qc-run', 'primary', 'refresh-cw')}</footer></div></section>`);
};

function voiceClone() {
  const projects = state.voiceProjects;
  const profiles = state.voiceProfiles;
  return layout(`<section class="ref-page audio-page">${pageHead('音色克隆', '上传参考音频，克隆专属角色音色，用于后续配音生成', `${button('使用指南', 'guide', '', 'book-open')}${button('历史记录', 'history', '', 'history')}`)}<div class="voice-reference-layout"><main class="voice-reference-main"><section class="panel audio-step"><h2>1. 角色名称</h2><input id="voice-character-name" maxlength="80" placeholder="请输入角色名称" aria-label="角色名称"></section><section class="panel audio-step"><h2>2. 上传参考音频</h2><p>请上传清晰、安静的参考音频，建议 10 秒以上。</p><label class="audio-dropzone" for="voice-reference-file">${icon('upload')}<b>点击上传或拖拽音频文件到此处</b><small>支持 WAV / MP3 / M4A / FLAC，文件大小不超过 100MB</small></label><input id="voice-reference-file" type="file" accept="audio/wav,audio/mpeg,audio/mp4,audio/flac" hidden><p class="selected-file">${document.querySelector('#voice-reference-file')?.files?.[0]?.name || '尚未选择参考音频'}</p></section><section class="panel audio-step"><h2>3. 使用模型</h2><div class="model-card selected"><b>Qwen3-TTS（相似度优先）</b><small>本地生成，使用已校对的参考文字稿保持角色音色一致。</small></div></section><section class="panel audio-step"><h2>4. 存储设置</h2><label class="switch-row">生成完成后自动导入 DaVinci Resolve 媒体池<input id="voice-import-media" type="checkbox" checked><i></i></label><label>目标剧本<select id="voice-project">${projects.length ? projects.map(item => `<option value="${item.id}" ${String(item.id) === String(state.selectedVoiceProject) ? 'selected' : ''}>${escapeHtml(item.title || item.name)}</option>`).join('') : '<option value="">请先连接本地服务并创建已审核剧本</option>'}</select></label></section><section class="panel audio-cta"><div><h2>5. 创建音色</h2><p>创建后可在音色库和配音工作流中使用。</p></div>${button('开始克隆', 'voice-create', 'primary', 'audio-lines')}</section></main><aside class="voice-library panel"><div class="panel-title"><h2>我的音色库 <small>(${profiles.length})</small></h2>${button('刷新', 'voice-refresh', '', 'refresh-cw')}</div><label class="voice-search">${icon('search')}<input placeholder="搜索角色名称" aria-label="搜索角色名称"></label><div class="voice-profile-list">${profiles.length ? profiles.map(profile => `<article><span class="voice-avatar">${escapeHtml((profile.character_name || profile.name || '?')[0])}</span><p><b>${escapeHtml(profile.character_name || profile.name || '未命名音色')}</b><small>${escapeHtml(profile.created_at || '')}</small></p><button type="button" aria-label="试听 ${escapeHtml(profile.character_name || profile.name || '')}">${icon('play')}</button></article>`).join('') : '<p class="empty">暂无真实音色档案。创建后将在这里显示。</p>'}</div><section class="voice-tips"><h3>使用提示</h3><p>参考音频应为目标角色的清晰单人声音；避免背景音乐、多人对话和环境噪音。</p></section></aside></div></section>`);
};

function vocalSeparation() {
  return layout(`<section class="ref-page audio-page">${pageHead('人声分离', '将时间线中的人声与伴奏、背景音分离，支持导入媒体池和时间线', `${button('使用指南', 'guide', '', 'book-open')}${button('历史记录', 'history', '', 'history')}`)}<div class="separation-layout"><main><section class="panel audio-step"><h2>1. 选择时间线</h2><label>待处理时间线<select id="separation-timeline">${state.timelines.length ? state.timelines.map(item => `<option value="${item.index}">${escapeHtml(item.name)} · ${escapeHtml(item.duration || '—')}</option>`).join('') : '<option value="">等待 Resolve 时间线数据</option>'}</select></label><p class="muted-copy">将从选择的时间线渲染真实音频后提交分离任务。</p></section><section class="panel audio-step"><h2>2. 分离选项</h2><div class="model-grid three"><label class="model-card selected"><input type="radio" name="separation-mode" value="full_split" checked><b>人声 + 伴奏</b><small>输出人声和伴奏两条音轨。</small></label><label class="model-card"><input type="radio" name="separation-mode" value="karaoke"><b>人声 + 鼓组 + 贝斯 + 其他</b><small>适合需要独立编辑各类声音的场景。</small></label><label class="model-card"><input type="radio" name="separation-mode" value="vocals"><b>仅人声</b><small>只输出对白或歌声。</small></label></div><div class="audio-select-grid"><label>分离模型<select id="separation-model"><option value="htdemucs_ft">HTDemucs FT</option><option value="htdemucs">HTDemucs</option><option value="htdemucs_6s">HTDemucs 6s</option></select></label><label>输出格式<select disabled><option>WAV（无损）</option></select></label></div></section><section class="panel audio-step"><h2>3. 导入设置</h2><label class="switch-row">完成后导入 DaVinci Resolve 媒体池<input id="separation-import-media" type="checkbox" checked><i></i></label><p class="muted-copy">分离后的文件将由任务中心提供下载与导入操作。</p></section><section class="panel audio-cta"><div><h2>4. 开始分离</h2><p>长音频的处理时间可能较长，提交后可在任务中心追踪。</p></div>${button('开始分离', 'separation-start', 'primary', 'audio-lines')}</section></main><aside><section class="panel side-card"><h3>使用提示</h3><p class="rule-line">选择包含清晰人声的时间线可获得更好的分离效果。</p><p class="rule-line">分离任务会使用当前本地服务账号的额度与任务队列。</p></section><section class="panel side-card"><h3>导入说明</h3><p class="rule-line">任务完成后，可将人声或伴奏结果导入媒体池，并选择插入的音频轨道。</p></section></aside></div></section>`);
};

loadProjectInitPreflight = async function loadProjectInitPreflightProduction() {
  if (!window.subtitleQc?.projectInitPreflight) throw new Error('请在 DaVinci Resolve 内打开插件后检测媒体池“素材”媒体夹。');
  const preflight = await window.subtitleQc.projectInitPreflight({ orientation: 'landscape', conflictMode: 'skip' });
  state.initEpisodes = preflight.episodes || [];
  state.initIssues = preflight.issues || [];
  state.selectedInitEpisodes = new Set(state.initEpisodes.filter(item => item.eligible && !item.hasConflict).map(item => item.name));
};

async function loadVoiceCloneData(projectId, profileId = null) {
  if (!service.token) {
    state.voiceProjects = [];
    state.voiceProfiles = [];
    state.selectedVoiceProject = null;
    state.selectedVoiceProfile = null;
    return;
  }
  const data = await api('/api/scripts');
  state.voiceProjects = data.projects || [];
  const previousProject = state.selectedVoiceProject;
  const nextProject = projectId || state.selectedVoiceProject || state.voiceProjects[0]?.id || null;
  const projectChanged = String(previousProject ?? '') !== String(nextProject ?? '');
  state.selectedVoiceProject = nextProject;
  state.voiceProfiles = nextProject ? ((await api(`/api/voice-clone/profiles?project_id=${encodeURIComponent(nextProject)}`)).profiles || []) : [];
  const requestedProfile = profileId || (projectChanged ? null : state.selectedVoiceProfile);
  state.selectedVoiceProfile = state.voiceProfiles.find((profile) => String(profile.id) === String(requestedProfile))?.id || state.voiceProfiles[0]?.id || null;
}

async function createVoiceProfileFromForm() {
  const file = state.voiceReferenceFile || document.querySelector('#voice-reference-file')?.files?.[0];
  const characterName = document.querySelector('#voice-character-name')?.value.trim();
  const projectId = document.querySelector('#voice-project')?.value || state.selectedVoiceProject;
  if (!file || !characterName || !projectId) throw new Error('请填写角色名称、选择已审核剧本并上传参考音频。');
  if (!window.subtitleQc?.uploadVoiceProfile) throw new Error('Resolve IPC 不可用，无法上传参考音频。');

  state.voiceReferenceFile = file;
  state.voiceReferenceFileName = file.name || '';
  state.voiceCreateBusy = true;
  state.voiceCreateStatus = '正在上传参考音频…';
  render();
  try {
    const task = await window.subtitleQc.uploadVoiceProfile({
      url: service.url,
      token: service.token,
      projectId,
      characterName,
      fileName: file.name,
      bytes: [...new Uint8Array(await file.arrayBuffer())],
    });
    const jobId = task.job_id || task.id;
    if (jobId) {
      state.voiceCreateStatus = '参考音频已上传，正在创建音色档案…';
      render();
      const job = await waitForJob(jobId, (status) => {
        state.voiceCreateStatus = `正在创建音色档案… ${Math.round((status.progress || 0) * 100)}%`;
        render();
      });
      await loadVoiceCloneData(projectId, job.result?.profile?.id || null);
    } else {
      await loadVoiceCloneData(projectId);
    }
    state.voiceReferenceFile = null;
    state.voiceReferenceFileName = '';
    state.voiceCreateStatus = '创建完成，右侧音色库已刷新。';
    toast('音色已创建，音色库已刷新。');
  } catch (error) {
    state.voiceCreateStatus = `创建失败：${error.message || error}`;
    throw error;
  } finally {
    state.voiceCreateBusy = false;
    render();
  }
}


home = function homeProduction() {
  const cards = [
    ['项目初始化', '创建空白模板，统一参数配置', '/project-init', 'sliders-horizontal'], ['批量处理', '批量导入素材，一键应用流程', '/batch-process', 'layers-3', 'green'],
    ['剧本管理', '编写与管理剧本内容', '/script-manager', 'file-text', 'cyan'], ['自动上字幕', '识别时间线中的语音并写入字幕轨道', '/asr', 'captions', 'cyan'],
    ['音色克隆', '克隆音色，定制专属声线', '/voice-clone', 'mic-2', 'cyan'], ['人声分离', '分离人声与背景音轨', '/voice-separation', 'volume-2'],
    ['字幕质检', '智能检查字幕问题', '/subtitle-qc', 'clipboard-check'], ['字幕导出', '从原生字幕轨导出 SRT', '/subtitle-export', 'download', 'green'],
    ['画面质检', '检测一帧片段与无素材画面', '/picture-qc', 'scan-line', 'orange'],
  ];
  const group = (title, list) => `<section class="home-section"><h2><i></i>${title}</h2><div class="home-grid">${list.map(([title, description, route, iconName, color]) => `<a class="feature-card" href="#${route}"><span class="feature-icon ${color || ''}">${icon(iconName)}</span><span><b>${title}</b><small>${description}</small></span>${icon('chevron-right')}</a>`).join('')}</div></section>`;
  return layout(`<section class="ref-page ref-home"><div class="home-hero"><h1>功能工作台</h1><p>选择一项功能开始处理</p></div>${group('准备', cards.slice(0, 2))}${group('创作', cards.slice(2, 6))}${group('质检与交付', cards.slice(6))}</section>`);
};

render = function renderProduction() { const pages = { '/home': home, '/project-init': projectInit, '/batch-process': batch, '/script-manager': scripts, '/subtitle-qc': subtitleQc, '/asr': videoToSrt, '/subtitle-export': subtitleExport, '/picture-qc': pictureQc, '/voice-clone': voiceClone, '/voice-separation': vocalSeparation }; document.getElementById('app').innerHTML = (pages[state.route] || unsupported)(); bindIcons(); };

document.addEventListener('click', async event => {
  const actionTarget = event.target.closest('[data-action]');
  if (!actionTarget) return;
  const action = actionTarget.dataset.action;
  if (!['init-preflight', 'init-run', 'voice-refresh', 'voice-create', 'separation-start'].includes(action)) return;
  event.preventDefault(); event.stopImmediatePropagation();
  try {
    if (action === 'init-preflight') { await loadTimelines({ force: true }); await loadProjectInitPreflight(); render(); return; }
    if (action === 'init-run') { if (!state.selectedInitEpisodes.size) throw new Error('请至少选择一个“素材”媒体夹。'); const result = await window.subtitleQc.projectInitRun({ orientation: 'landscape', conflictMode: 'stop', sceneCuts: true, normalize: true, tailFrame: true, materialFolderNames: [...state.selectedInitEpisodes] }); toast(`创建完成：${result.created?.length || 0} 条时间线。`); return; }
    if (action === 'voice-refresh') { await loadVoiceCloneData(); render(); return; }
    if (action === 'voice-create') { await createVoiceProfileFromForm(); return; }
    if (action === 'separation-start') { const timelineIndex = Number(document.querySelector('#separation-timeline')?.value); if (!timelineIndex) throw new Error('请选择要分离的时间线。'); if (!window.subtitleQc?.submitVocalSeparation) throw new Error('Resolve IPC 不可用，无法提交人声分离。'); const task = await window.subtitleQc.submitVocalSeparation({ timelineIndex, url: service.url, token: service.token, model: document.querySelector('#separation-model')?.value || 'htdemucs_ft', mode: document.querySelector('input[name="separation-mode"]:checked')?.value || 'full_split' }); toast(`人声分离任务已提交：${task.job_id || task.id || '已进入任务队列'}。`); }
  } catch (error) { toast(error.message || String(error), true); }
}, true);

document.addEventListener('change', event => { if (event.target.id === 'voice-project') loadVoiceCloneData(event.target.value).then(render).catch(error => toast(error.message || String(error), true)); if (event.target.id === 'voice-reference-file') { const fileName = event.target.files?.[0]?.name || '尚未选择参考音频'; const status = document.querySelector('.selected-file'); if (status) status.textContent = fileName; } });

document.addEventListener('change', event => {
  const checkbox = event.target;
  if (checkbox.classList.contains('subtitle-export-check')) {
    const index = Number(checkbox.value); checkbox.checked ? state.subtitleExportSelection.add(index) : state.subtitleExportSelection.delete(index); render();
  }
  if (checkbox.classList.contains('picture-qc-check')) {
    const index = Number(checkbox.value); checkbox.checked ? state.pictureSelection.add(index) : state.pictureSelection.delete(index); render();
  }
});

function isPictureCancellation(error) {
  return state.pictureCancelRequested || /cancel|取消|操作已取消/i.test(String(error?.message || error));
}

function normalizePictureReport(mode, result, timelineCount) {
  return {
    ...(result || {}),
    type: mode,
    timelineCount,
    rows: Array.isArray(result?.rows) ? result.rows : [],
    warnings: Array.isArray(result?.warnings) ? result.warnings : [],
    cancelled: Boolean(result?.cancelled),
  };
}

async function runPictureCheck(mode) {
  const timelineIndexes = [...state.pictureSelection];
  const meta = pictureCheckMeta[mode];
  if (!timelineIndexes.length) throw new Error('请至少选择一条时间线。');
  if (mode === 'one-frame' && !window.subtitleQc?.scanOneFrame) throw new Error('一帧片段检测接口不可用。');
  if (mode === 'track-empty' && !window.subtitleQc?.scanEmptyFrames) throw new Error('轨道空素材检测接口不可用。');

  state.pictureBusy = true;
  state.pictureBusyKind = mode;
  state.pictureCancelRequested = false;
  state.pictureErrors[mode] = '';
  render();

  try {
    let report;
    if (mode === 'one-frame') {
      report = normalizePictureReport(mode, await window.subtitleQc.scanOneFrame({ timelineIndexes }), timelineIndexes.length);
    } else if (mode === 'track-empty') {
      report = normalizePictureReport(mode, await window.subtitleQc.scanEmptyFrames({ timelineIndexes }), timelineIndexes.length);
    } else {
      throw new Error('未知的画面质检类型。');
    }
    state.pictureReports[mode] = report;
    state.pictureErrors[mode] = (report.warnings || []).join('；');
    state.pictureScanned = true;
    if (!report.cancelled) toast(`${meta.title}检测完成：发现 ${report.rows.length} 个问题`);
  } catch (error) {
    if (isPictureCancellation(error)) {
      state.pictureReports[mode] = { type: mode, timelineCount: timelineIndexes.length, total: 0, rows: [], warnings: [], cancelled: true };
      state.pictureErrors[mode] = '检测已取消。';
    } else {
      state.pictureErrors[mode] = error.message || String(error);
    }
  } finally {
    state.pictureRows = allPictureRows();
    state.pictureBusy = false;
    state.pictureBusyKind = '';
    state.pictureCancelRequested = false;
    state.pictureScanned = true;
    render();
  }
}

document.addEventListener('click', event => {
  if (!event.target.closest('.picture-collapse')) return;
  state.pictureScanned = false; render();
}, true);

document.addEventListener('click', async event => {
  const target = event.target.closest('[data-action]');
  if (!target) return;
  const action = target.dataset.action;
  if (!['asr-output-browse', 'asr-output-clear', 'subtitle-export-all', 'subtitle-export-browse', 'subtitle-export-run', 'picture-qc-all', 'picture-qc-run-one-frame', 'picture-qc-run-track-empty', 'picture-qc-cancel', 'picture-export'].includes(action)) return;
  event.preventDefault(); event.stopImmediatePropagation();
  try {
    if (action === 'subtitle-export-all') {
      state.subtitleExportSelection = state.subtitleExportSelection.size === state.timelines.length ? new Set() : new Set(state.timelines.map(item => item.index)); render(); return;
    }
    if (action === 'subtitle-export-browse') {
      if (!window.subtitleQc?.selectOutputDirectory) throw new Error('请在 DaVinci Resolve 中选择导出目录。');
      const directory = await window.subtitleQc.selectOutputDirectory({ title: '选择字幕 SRT 导出目录' });
      if (directory) { state.subtitleExportDirectory = directory; render(); }
      return;
    }
    if (action === 'asr-output-browse') {
      if (!window.subtitleQc?.selectOutputDirectory) throw new Error('请在 DaVinci Resolve 中选择音频输出目录。');
      const directory = await window.subtitleQc.selectOutputDirectory({ title: '选择音频渲染输出目录' });
      if (directory) { state.asrOutputDirectory = directory; localStorage.setItem('duanju.asrOutputDir', directory); render(); }
      return;
    }
    if (action === 'asr-output-clear') {
      state.asrOutputDirectory = '';
      localStorage.removeItem('duanju.asrOutputDir');
      render();
      return;
    }
    if (action === 'subtitle-export-run') {
      if (!state.subtitleExportSelection.size) throw new Error('请至少选择一条时间线。');
      if (!state.subtitleExportDirectory) throw new Error('请先选择字幕导出目录。');
      if (!window.subtitleQc?.exportSubtitles) throw new Error('Resolve 字幕导出接口不可用。');
      const merge = Boolean(document.querySelector('#subtitle-export-merge')?.checked);
      state.subtitleExportBusy = true; render();
      state.subtitleExportResult = await window.subtitleQc.exportSubtitles({ timelineIndexes: [...state.subtitleExportSelection], outputDirectory: state.subtitleExportDirectory, merge });
      state.subtitleExportBusy = false; render(); toast(`字幕导出完成：${state.subtitleExportResult.files.length} 个文件`); return;
    }
    if (action === 'picture-qc-all') {
      state.pictureSelection = state.pictureSelection.size === state.timelines.length ? new Set() : new Set(state.timelines.map(item => item.index)); render(); return;
    }
    if (action === 'picture-qc-cancel') {
      if (!state.pictureBusy) return;
      state.pictureCancelRequested = true;
      if (window.subtitleQc?.cancelOperation) await window.subtitleQc.cancelOperation();
      if (window.subtitleQc?.cancel) await window.subtitleQc.cancel();
      render(); return;
    }
    if (action === 'picture-qc-run-one-frame') return await runPictureCheck('one-frame');
    if (action === 'picture-qc-run-track-empty') return await runPictureCheck('track-empty');
    if (action === 'picture-export') {
      if (!window.subtitleQc?.saveReport) throw new Error('无法导出质检列表。');
      const contents = ['类型,时间线,时间码,轨道,片段名称或区域,持续帧数', ...allPictureRows().map(row => [row.type, row.timeline, row.start, row.track || '', row.text || '', row.duration].map(value => `"${String(value).replaceAll('"', '""')}"`).join(','))].join('\n');
      const filePath = await window.subtitleQc.saveReport(contents);
      if (filePath) toast(`质检列表已导出：${filePath}`); return;
    }
  } catch (error) {
    state.subtitleExportBusy = false; state.pictureBusy = false; render(); toast(error.message || String(error), true);
  }
}, true);

async function hydrateAudioReferenceRoute(route = state.route) {
  if (route === '/voice-clone') { await loadVoiceCloneData(); render(); }
  if (route === '/voice-separation') { try { await loadTimelines(); } catch (error) { if (window.subtitleQc) throw error; } render(); }
}
async function hydrateNewReferenceRoute(route = state.route) {
  if (!['/asr', '/subtitle-export', '/picture-qc'].includes(route)) return;
  try { await loadTimelines(); } catch (error) { if (window.subtitleQc) throw error; }
  
  
  render();
}
// Route loading is centralized at the end of this module.  Keeping these old
// listeners active made one navigation issue several duplicate Resolve calls.

function unsupported() { return layout(`<section class="ref-page">${pageHead('功能开发中', '该功能将沿用当前参考图的视觉体系接入真实 Resolve 与本地服务流程')}<p class="empty">请从左侧导航选择已完成的参考页面。</p></section>`); }
function render() { const pages = { '/home': home, '/project-init': projectInit, '/batch-process': batch, '/script-manager': scripts, '/subtitle-qc': subtitleQc }; document.getElementById('app').innerHTML = (pages[state.route] || unsupported)(); bindIcons(); }

async function loadTimelines() {
  if (!window.subtitleQc?.listTimelines) throw new Error('请在 DaVinci Resolve 内打开插件后读取时间线。');
  state.timelines = await window.subtitleQc.listTimelines();
  selectionControls.scopes.filter(scope => scope !== 'init').forEach(scope => selectionControls.reconcile(scope));
}
async function loadProjectInitPreflight() {
  if (!window.subtitleQc?.projectInitPreflight) throw new Error('请在 DaVinci Resolve 内打开插件后检测媒体池“素材”媒体夹。');
  const preflight = await window.subtitleQc.projectInitPreflight({ orientation: 'landscape', fps: 25, conflictMode: 'skip' });
  state.initEpisodes = preflight.episodes || [];
  state.initIssues = preflight.issues || [];
  state.selectedInitEpisodes = new Set(state.initEpisodes.filter(item => item.eligible && !item.hasConflict).map(item => item.name));
}
async function loadScripts() { const data = await api('/api/scripts'); state.scripts = data.projects || []; if (!state.selectedProject && state.scripts.length) await selectProject(state.scripts[0].id); }
async function selectProject(id) { state.selectedProject = state.scripts.find(item => String(item.id) === String(id)) || null; state.selectedEpisode = null; state.episodes = []; if (!state.selectedProject) return; const data = await api(`/api/scripts/${encodeURIComponent(id)}/episodes`); state.episodes = data.episodes || []; if (state.episodes.length) await selectEpisode(state.episodes[0].id); }
async function selectEpisode(id) { const listItem = state.episodes.find(item => String(item.id) === String(id)); if (!listItem) return; const data = await api(`/api/scripts/episodes/${encodeURIComponent(id)}`); state.selectedEpisode = { ...listItem, ...(data.episode || {}) }; }
async function runSubtitleQc() { if (!window.subtitleQc) throw new Error('请在 DaVinci Resolve 内打开插件后执行字幕质检。'); const chosen = document.querySelector('#qc-timeline')?.value; const maximum = Math.max(1, Number(document.querySelector('#qc-max-chars')?.value || state.subtitleMaximum)); state.subtitleMaximum = maximum; state.subtitleBusy = true; render(); const timelineIndexes = chosen && chosen !== 'all' ? [Number(chosen)] : state.timelines.map(item => item.index); const output = state.subtitleMode === 'repeat' ? await window.subtitleQc.scanSubtitleBoundaryRepeats({ timelineIndexes, threshold: Number(document.querySelector('#qc-threshold')?.value || 90) / 100 }) : await window.subtitleQc.scan({ timelineIndexes, maximum, ignorePunctuation: true }); state.subtitleRows = output.rows || output.issues || []; state.subtitleBusy = false; render(); }
async function runBatch() { if (!state.selectedTimelines.size) throw new Error('请至少选择一条时间线。'); if (!state.operations.size) throw new Error('请至少选择一项操作。'); state.batchBusy = true; render(); try { for (const operation of state.operations) await window.subtitleQc.batchProcessTimelines(operation, [...state.selectedTimelines]); toast(`已提交 ${state.selectedTimelines.size} 条时间线的 ${state.operations.size} 项真实处理。`); } finally { state.batchBusy = false; render(); } }
function loginDialog() { const dialog = document.createElement('div'); dialog.className = 'dialog'; dialog.innerHTML = `<form class="dialog-card" id="login-form"><h2>连接本地服务</h2><p>登录后可读取剧本、音色和任务等后端数据。</p><label>服务地址<input id="login-url" value="${escapeHtml(service.url)}"></label><label>用户名<input id="login-username" autocomplete="username"></label><label>密码<input id="login-password" type="password" autocomplete="current-password"></label><div class="dialog-actions">${button('取消', 'dialog-cancel')}${button('登录并连接', 'dialog-submit', 'primary')}</div></form>`; document.body.append(dialog); }

document.addEventListener('change', event => { if (event.target.classList.contains('timeline-check')) { const id = Number(event.target.value); event.target.checked ? state.selectedTimelines.add(id) : state.selectedTimelines.delete(id); render(); } if (event.target.classList.contains('init-episode-check')) { const name = event.target.value; event.target.checked ? state.selectedInitEpisodes.add(name) : state.selectedInitEpisodes.delete(name); render(); } if (event.target.closest('.operation-card')) { const id = event.target.value; event.target.checked ? state.operations.add(id) : state.operations.delete(id); render(); } });
document.addEventListener('click', event => { if (event.target.closest('.qc-jump-row')) event.stopImmediatePropagation(); }, true);
document.addEventListener('dblclick', async event => { const row = event.target.closest('.qc-jump-row'); if (!row || !window.subtitleQc?.jump) return; try { await window.subtitleQc.jump(Number(row.dataset.jumpIndex), Number(row.dataset.jumpFrame)); } catch (error) { toast(error.message || String(error), true); } });
document.addEventListener('click', async event => { const target = event.target.closest('[data-action], [data-project-id], [data-episode-id], [data-jump-index]'); if (!target) return; try { if (target.dataset.projectId) { await selectProject(target.dataset.projectId); render(); return; } if (target.dataset.episodeId) { await selectEpisode(target.dataset.episodeId); render(); return; } if (target.dataset.jumpIndex !== undefined) { if (window.subtitleQc?.jump) await window.subtitleQc.jump(Number(target.dataset.jumpIndex), Number(target.dataset.jumpFrame)); return; } const action = target.dataset.action; if (action === 'login') return loginDialog(); if (action === 'dialog-cancel') return target.closest('.dialog').remove(); if (action === 'dialog-submit') { const form = target.closest('.dialog'); const url = form.querySelector('#login-url').value.trim().replace(/\/$/, ''); const login = await fetch(`${url}/api/auth/login`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ username: form.querySelector('#login-username').value.trim(), password: form.querySelector('#login-password').value }) }); if (!login.ok) throw new Error((await login.json().catch(() => ({}))).detail || '登录失败'); const data = await login.json(); service.url = url; service.token = data.token; localStorage.setItem('duanju.apiUrl', url); localStorage.setItem('duanju.token', data.token); form.remove(); render(); await hydrate(); toast('本地服务已连接。'); return; } if (action === 'init-preflight') { await loadTimelines({ force: true }); await loadProjectInitPreflight(); render(); return; } if (action === 'batch-load') { await loadTimelines({ force: true }); render(); return; } if (action === 'init-select-all') { state.selectedInitEpisodes = new Set(state.initEpisodes.filter(item => item.eligible && !item.hasConflict).map(item => item.name)); render(); return; } if (action === 'init-clear-selection') { state.selectedInitEpisodes.clear(); render(); return; } if (action === 'select-all') { state.selectedTimelines = new Set(state.timelines.map(item => item.index)); render(); return; } if (action === 'clear-selection') { state.selectedTimelines.clear(); render(); return; } if (action === 'init-run') { if (!state.selectedInitEpisodes.size) throw new Error('请至少选择一个“素材”媒体夹。'); const result = await window.subtitleQc.projectInitRun({ orientation: 'landscape', fps: 25, conflictMode: 'stop', sceneCuts: true, normalize: true, tailFrame: true, materialFolderNames: [...state.selectedInitEpisodes] }); toast(`创建完成：${result.created?.length || 0} 条时间线。`); return; } if (action === 'batch-run') return runBatch(); if (action === 'batch-cancel') { if (window.subtitleQc?.cancelOperation) await window.subtitleQc.cancelOperation(); state.batchBusy = false; render(); return; } if (action === 'qc-length') { state.subtitleMode = 'length'; state.subtitleRows = []; render(); return; } if (action === 'qc-repeat') { state.subtitleMode = 'repeat'; state.subtitleRows = []; render(); return; } if (action === 'qc-run') return runSubtitleQc(); if (action === 'qc-cancel') { if (window.subtitleQc?.cancel) await window.subtitleQc.cancel(); state.subtitleBusy = false; render(); return; } if (action === 'copy-episode') { await navigator.clipboard.writeText(state.selectedEpisode?.content || ''); toast('已复制剧本内容。'); return; } if (action === 'export-episode') { const blob = new Blob([state.selectedEpisode?.content || ''], { type: 'text/plain;charset=utf-8' }); const link = document.createElement('a'); link.href = URL.createObjectURL(blob); link.download = state.selectedEpisode?.filename || '剧本.txt'; link.click(); URL.revokeObjectURL(link.href); return; } } catch (error) { state.subtitleBusy = false; render(); toast(error.message || String(error), true); } });
async function hydrate() { if (state.route === '/project-init' || state.route === '/batch-process' || state.route === '/subtitle-qc') { try { await loadTimelines(); if (state.route === '/project-init') await loadProjectInitPreflight(); } catch (error) { if (window.subtitleQc) throw error; } } if (state.route === '/script-manager' && service.token) await loadScripts(); render(); }
render();

// Authentication and script-library integration.  The backend remains the
// authority for permissions; the renderer also removes review controls for
// non-admin users so unauthorized actions are not presented in the UI.
Object.assign(state, {
  pendingScripts: [],
  scriptUploading: false,
  scriptDisplayMode: 'portrait',
});

async function restoreServiceUser() {
  if (!service.token) { service.user = null; return null; }
  try {
    const data = await api('/api/auth/me');
    service.user = data.user || null;
    localStorage.setItem('duanju.user', JSON.stringify(service.user));
    return service.user;
  } catch (error) {
    if (isAuthenticationError(error)) return null;
    throw error;
  }
}

loadScripts = async function loadScriptsWithPermissions() {
  const data = await api('/api/scripts');
  state.scripts = data.projects || [];
  state.pendingScripts = [];
  if (service.user?.role === 'admin') {
    const pending = await api('/api/scripts/pending');
    state.pendingScripts = pending.projects || [];
  }
  if (state.selectedProject && !state.scripts.some(item => String(item.id) === String(state.selectedProject.id))) {
    state.selectedProject = null;
    state.selectedEpisode = null;
    state.episodes = [];
  }
  const firstReadable = state.scripts.find(item => service.user?.role === 'admin' || item.status === 'approved');
  if (!state.selectedProject && firstReadable) await selectProject(firstReadable.id);
};

scripts = function scriptsWithUploadAndReview() {
  const selected = state.selectedProject;
  const admin = service.user?.role === 'admin';
  const projectRows = state.scripts.map(project => {
    const status = project.status || 'approved';
    return `<article class="script-project-row ${selected?.id === project.id ? 'active' : ''}">
      <button class="script-item" data-project-id="${project.id}">
        ${icon('file-text')}
        <span><b>${escapeHtml(project.title || project.name || '未命名剧本')}</b><small>${project.episode_count || 0} 集 · ${project.display_mode === 'landscape' ? '横屏' : '竖屏'} · ${escapeHtml(project.created_by || '')}</small></span>
        <em class="script-status ${status}">${status === 'pending' ? '待审核' : status === 'rejected' ? '已拒绝' : '已通过'}</em>
      </button>
      ${admin && status === 'pending' ? `<div class="script-review-actions">${button('通过', 'script-approve', 'primary', 'check-circle-2').replace('data-action=', `data-project-review="${project.id}" data-action=`)}${button('拒绝', 'script-reject').replace('data-action=', `data-project-review="${project.id}" data-action=`)}</div>` : ''}
    </article>`;
  }).join('');
  const pendingSummary = admin ? `<span class="admin-review-badge">${state.pendingScripts.length} 个待审核</span>` : '';
  return layout(`<section class="ref-page script-manager-page">${pageHead('剧本管理', '上传并管理短剧剧本，剧本会按集自动拆分', pendingSummary)}
    <section class="panel script-upload-bar">
      <div><h2>${icon('upload')} 上传剧本</h2><p>支持 TXT、DOCX 等文本剧本；上传后由管理员审核。</p></div>
      <label>画面方向<select id="script-display-mode"><option value="portrait" ${state.scriptDisplayMode === 'portrait' ? 'selected' : ''}>竖屏</option><option value="landscape" ${state.scriptDisplayMode === 'landscape' ? 'selected' : ''}>横屏</option></select></label>
      <input id="script-upload-file" type="file" accept=".txt,.docx,.docm,.md,.rtf" hidden>
      ${button(state.scriptUploading ? '正在上传…' : '选择剧本', 'upload-script-real', 'primary', 'upload')}
    </section>
    ${admin ? `<section class="admin-permission-note">${icon('check-circle-2')} 当前以管理员身份登录，可审核待审剧本。普通用户不会看到审核入口。</section>` : ''}
    <div class="script-layout"><section class="panel script-panel"><div class="panel-title"><h2>剧本列表</h2><small>${state.scripts.length} 个项目</small></div><div class="script-items">${projectRows || `<p class="empty">${service.token ? '暂无可访问的剧本。' : '请先登录本地服务。'}</p>`}</div></section>
    <section class="panel script-panel"><div class="panel-title"><h2>集数列表</h2><small>${state.episodes.length} 集</small></div><div class="episode-items">${state.episodes.length ? state.episodes.map((episode, index) => `<button class="episode-item ${state.selectedEpisode?.id === episode.id ? 'active' : ''}" data-episode-id="${episode.id}"><span>${icon('play')}<b>${escapeHtml(episode.title || episode.name || `第${index + 1}集`)}</b></span></button>`).join('') : '<p class="empty">选择已审核剧本后加载分集。</p>'}</div></section>
    <section class="panel script-panel"><div class="panel-title"><h2>剧集内容</h2><span>${button('复制内容', 'copy-episode', '', 'copy')}${button('导出 TXT', 'export-episode', '', 'file-text')}</span></div><article class="script-content">${state.selectedEpisode?.content ? escapeHtml(state.selectedEpisode.content) : '选择分集后显示真实剧本内容。'}</article></section></div>
  </section>`);
};

async function uploadSelectedScript(file) {
  if (!service.token) throw new Error('请先登录本地服务。');
  if (!file) return;
  state.scriptUploading = true; render();
  try {
    const bytes = Array.from(new Uint8Array(await file.arrayBuffer()));
    if (!window.subtitleQc?.uploadScript) throw new Error('当前插件版本不支持剧本上传，请重新安装。');
    const result = await window.subtitleQc.uploadScript({
      url: service.url,
      token: service.token,
      fileName: file.name,
      bytes,
      displayMode: state.scriptDisplayMode,
    });
    await loadScripts();
    if (result.project) state.selectedProject = result.project;
    toast(`剧本上传成功，已拆分 ${result.total || 0} 集${service.user?.role === 'admin' ? '。' : '，等待管理员审核。'}`);
  } finally {
    state.scriptUploading = false;
    render();
  }
}

document.addEventListener('change', event => {
  if (event.target.id === 'script-display-mode') {
    state.scriptDisplayMode = event.target.value === 'landscape' ? 'landscape' : 'portrait';
  }
  if (event.target.id === 'script-upload-file') {
    uploadSelectedScript(event.target.files?.[0]).catch(error => {
      state.scriptUploading = false; render(); toast(error.message || String(error), true);
    });
  }
}, true);

document.addEventListener('click', async event => {
  const target = event.target.closest('[data-action]');
  const action = target?.dataset.action;
  if (action === 'dialog-submit') {
    event.preventDefault(); event.stopImmediatePropagation();
    try {
      const form = target.closest('.dialog');
      const url = form.querySelector('#login-url').value.trim().replace(/\/$/, '');
      const response = await fetch(`${url}/api/auth/login`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          username: form.querySelector('#login-username').value.trim(),
          password: form.querySelector('#login-password').value,
        }),
      });
      if (!response.ok) throw new Error((await response.json().catch(() => ({}))).detail || '登录失败');
      const data = await response.json();
      service.url = url;
      service.token = data.token;
      service.user = data.user || null;
      serviceSessionExpired = false;
      localStorage.setItem('duanju.apiUrl', url);
      localStorage.setItem('duanju.token', data.token);
      localStorage.setItem('duanju.user', JSON.stringify(service.user));
      state.serviceStatus = 'online';
      form.remove();
      if (state.route === '/script-manager') await loadScripts();
      taskMonitor.start();
      render();
      toast(service.user?.role === 'admin' ? '管理员账户已登录。' : '本地服务已连接。');
    } catch (error) { toast(error.message || String(error), true); }
    return;
  }
  if (action === 'upload-script-real') {
    event.preventDefault(); event.stopImmediatePropagation();
    document.getElementById('script-upload-file')?.click();
    return;
  }
  if (!['script-approve', 'script-reject'].includes(action)) return;
  event.preventDefault(); event.stopImmediatePropagation();
  try {
    if (service.user?.role !== 'admin') throw new Error('需要管理员权限。');
    const projectId = target.dataset.projectReview;
    await api(`/api/scripts/${encodeURIComponent(projectId)}/${action === 'script-approve' ? 'review' : 'reject'}`, { method: 'POST', body: {} });
    await loadScripts();
    render();
    toast(action === 'script-approve' ? '剧本已通过审核。' : '剧本已拒绝。');
  } catch (error) { toast(error.message || String(error), true); }
}, true);

restoreServiceUser()
  .then(async () => {
    if (state.route === '/script-manager' && service.token) await loadScripts();
    taskMonitor.start();
    render();
  })
  .catch(() => render());

// Final refinement: keep only production routes and make selection / service state explicit.
Object.assign(state, { initTemplate: '24p-横屏', serviceStatus: 'pending', batchBusy: false, initBusy: false, voiceMediaFolder: '音色克隆', separationMediaFolder: '人声分离媒体', separationSelection: new Set(), separationSubmitting: false, voiceResult: '', voiceCreateBusy: false, voiceCreateStatus: '', voiceReferenceFile: null, voiceReferenceFileName: '', voiceCharacterName: '', selectedVoiceProfile: null });

layout = function refinedLayout(content) {
  const subtitleRoutes = [{ path: '/asr', label: '自动上字幕' }, { path: '/subtitle-qc', label: '字幕质检' }, { path: '/subtitle-export', label: '字幕导出' }];
  const audioRoutes = [{ path: '/voice-clone', label: '音色克隆' }, { path: '/voice-separation', label: '人声分离' }];
  const qualityRoutes = [{ path: '/picture-qc', label: '画面质检' }];
  const connected = state.serviceStatus === 'online'; const label = connected ? 'API 服务已连接' : state.serviceStatus === 'pending' ? '正在检查 API 服务' : 'API 服务未连接';
  const accountLabel = service.user ? `${service.user.username}${service.user.role === 'admin' ? ' · 管理员' : ''}` : connected ? '已连接本地服务' : '连接本地服务';
  return `<div class="ref-app"><aside class="ref-sidebar"><div class="ref-brand"><span class="brand-mark"><i></i><i></i><i></i><i></i></span><div><b>ShortDrama QC</b><small>DaVinci Resolve 插件</small></div></div><nav class="ref-nav">${navLink('/home', '首页', 'house', state.route === '/home')}${navLink('/project-init', '项目初始化', 'folder-plus', state.route === '/project-init')}${navLink('/batch-process', '批量处理', 'layers-3', state.route === '/batch-process')}<div class="nav-label">创作</div>${navGroup('字幕处理', 'captions', subtitleRoutes)}${navLink('/script-manager', '剧本管理', 'file-text', state.route === '/script-manager')}${navGroup('音频处理', 'volume-2', audioRoutes)}<div class="nav-label">质检</div>${navGroup('画面质检', 'scan-line', qualityRoutes)}${navLink('/task-center', '任务中心', 'list-checks', state.route === '/task-center')}</nav><button class="ref-account api-account" data-action="login"><span class="account-avatar">${service.user ? escapeHtml(service.user.username.slice(0, 1).toUpperCase()) : 'API'}</span><span><b>${escapeHtml(accountLabel)}</b><small>${escapeHtml(service.url)}</small></span><span class="ref-account-action">${icon('settings-2')}</span></button><div class="ref-version"><span>v1.0.0</span><span>Resolve 工作流</span></div></aside><main class="ref-main"><header class="ref-topbar"><span class="api-status ${connected ? '' : state.serviceStatus}"><i class="connection-dot"></i>${label}<small>${escapeHtml(service.url)}</small></span></header>${content}</main></div>`;
};

function selectBox(id, checked, label, action = '') { return checkboxMarkup({ id, checked, label, attributes: action ? `data-action="${escapeHtml(action)}"` : '' }); }
function selectedAll(set) { return state.timelines.length > 0 && set.size === state.timelines.length; }

projectInit = function projectInitRefined() {
  const selectable = state.initEpisodes.filter(item => item.eligible && !item.hasConflict); const chosen = selectionControls.summary('init').selected;
  return layout(`<section class="ref-page">${pageHead('项目初始化', '检测媒体池“素材”中的媒体夹，并按所选 24p 模板预创建时间线')}<div class="init-layout"><section class="panel init-card"><div class="step-title"><h2>1. 检测素材媒体夹</h2>${button('重新检测', 'init-preflight', '', 'refresh-cw')}</div><p>每个媒体夹会预创建一条同名时间线；素材保持在原始媒体池结构中。</p><div class="metric-row"><div class="metric-card">${icon('folder')}<b>${state.initEpisodes.length}</b><small>检测到的媒体夹</small></div><div class="metric-card">${icon('video')}<b>${selectable.length}</b><small>可创建时间线</small></div></div></section><section class="panel"><div class="panel-title"><h2>2. 预创建时间线</h2>${selectionControls.count('init')}</div><div class="timeline-picker"><div class="timeline-head init-timeline-head"><span>${selectionControls.master('init')}</span><span>素材媒体夹</span><span>时间线名称</span></div><div class="timeline-list">${state.initEpisodes.length ? state.initEpisodes.map(item => `<div class="data-row init-timeline-row ${item.eligible && !item.hasConflict ? '' : 'is-unavailable'}"><span>${selectionControls.row('init', item)}</span><span>${escapeHtml(item.name)}</span><span>${escapeHtml(item.timelineName || '未识别集数')}</span></div>`).join('') : '<p class="empty">请在 Resolve 项目中点击重新检测。</p>'}</div></div></section></div><div class="init-bottom"><section class="panel compact-panel"><h2>3. 模板时间线</h2><p>仅使用项目中以下两条 24p 模板时间线。</p><div class="template-choice"><label><input type="radio" name="init-template" value="24p-横屏" ${state.initTemplate === '24p-横屏' ? 'checked' : ''}><span><b>24p-横屏</b><small>1920 × 1080 · 24 fps</small></span></label><label><input type="radio" name="init-template" value="24p-竖屏" ${state.initTemplate === '24p-竖屏' ? 'checked' : ''}><span><b>24p-竖屏</b><small>1080 × 1920 · 24 fps</small></span></label></div></section><section class="panel compact-panel"><h2>4. 后处理选项 <small>（可选）</small></h2><div class="option-grid"><label class="option-tile"><input type="checkbox" value="scene-cuts" checked>${icon('scissors')}<span><b>探测场景切点</b><small>创建后自动生成切点标记</small></span></label><label class="option-tile"><input type="checkbox" value="normalize" checked>${icon('volume-2')}<span><b>音频归一化</b><small>统一到项目交付响度</small></span></label><label class="option-tile"><input type="checkbox" value="tail-frame" checked>${icon('history')}<span><b>制作尾帧</b><small>生成 2 秒冻结尾帧</small></span></label></div></section></div><footer class="panel bottom-action"><div>${icon('check-circle-2')}<p>将使用 <b>${state.initTemplate}</b> 创建 ${chosen} 条时间线。</p></div>${state.initBusy ? button('取消', 'init-cancel-refined') : ''}${button(state.initBusy ? '正在创建…' : '提交创建', 'init-run-refined', 'primary', state.initBusy ? 'loader-circle' : 'play')}</footer></section>`);
};

batch = function batchRefined() {
  const rows = state.timelines; const all = selectedAll(state.selectedTimelines);
  return layout(`<section class="ref-page">${pageHead('批量处理', '选择多条时间线并一次性执行多个处理操作')}<div class="batch-layout"><section class="panel batch-main"><div class="panel-title"><h2>选择时间线</h2>${button('刷新', 'batch-load', '', 'refresh-cw')}</div><div class="selection-toolbar">${selectionControls.count('batch')}<button type="button" class="jump" data-action="batch-clear" ${state.batchBusy ? 'disabled' : ''}>清空选择</button></div><table class="data-table batch-selection-table"><thead><tr><th class="select-column">${selectionControls.master('batch')}</th><th>时间线名称</th><th>分辨率</th><th>帧率</th><th>时长</th></tr></thead><tbody>${rows.length ? rows.map(item => `<tr><td>${selectionControls.row('batch', item)}</td><td>${escapeHtml(item.name)}</td><td>${escapeHtml(item.resolution || '—')}</td><td>${item.fps || '—'} fps</td><td>${escapeHtml(item.duration || '—')}</td></tr>`).join('') : '<tr><td colspan="5" class="empty">尚未读取 Resolve 时间线。</td></tr>'}</tbody></table></section><aside class="panel"><div class="panel-title"><h2>选择操作</h2><small>可多选</small></div><div class="operation-list">${[['scene-cuts','探测场景切点','scissors'],['normalize','音频归一化','volume-2'],['tail-frame','制作尾帧（2秒）','history']].map(([id,title,iconName]) => `<article class="operation-card"><label class="toggle"><input type="checkbox" value="${id}" ${state.operations.has(id) ? 'checked' : ''}><i></i></label><span class="op-icon">${icon(iconName)}</span><h3>${title}</h3><p>将对已选择的真实时间线执行该操作。</p></article>`).join('')}</div><div class="batch-footer">${state.batchBusy ? button('取消处理', 'batch-cancel') : ''}${button(state.batchBusy ? '正在处理…' : '提交处理', 'batch-run', 'primary', state.batchBusy ? 'loader-circle' : 'play')}</div></aside></div></section>`);
};

subtitleQc = function subtitleQcRefined() {
  const repeat = state.subtitleMode === 'repeat'; const rows = state.subtitleRows;
  const body = rows.length ? rows.map(row => `<tr class="qc-jump-row" tabindex="0" data-jump-index="${row.timelineIndex}" data-jump-frame="${row.startFrame || row.frame}"><td>${escapeHtml(row.timeline || '')}</td><td>${escapeHtml(row.start || row.timecode || '')}</td>${repeat ? `<td>${escapeHtml(row.previousText || row.previous || '')}/${escapeHtml(row.text || row.content || '')}</td><td>${escapeHtml(row.overlap || '')}</td>` : `<td>${Number(row.count) || 0} 字</td><td>${escapeHtml(row.text || row.content || '')}</td>`}</tr>`).join('') : `<tr><td colspan="4" class="empty">${state.subtitleBusy ? '正在扫描…' : '选择模式后开始质检。'}</td></tr>`;
  return layout(`<section class="ref-page">${pageHead('字幕质检', '扫描原生字幕轨；双击任意结果可定位到时间线')}<div class="qc-tabs"><button class="qc-tab ${!repeat ? 'active' : ''}" data-action="qc-length">${icon('captions')} 字数检测</button><button class="qc-tab ${repeat ? 'active' : ''}" data-action="qc-repeat">${icon('copy')} 相邻字幕检测</button></div><div class="qc-body"><div class="qc-toolbar"><label>时间线<select id="qc-timeline"><option value="all">全部时间线</option>${state.timelines.map(item => `<option value="${item.index}">${escapeHtml(item.name)}</option>`).join('')}</select></label>${repeat ? '<label>相似度<input id="qc-threshold" type="number" value="90" min="0" max="100"></label>' : `<label>字数上限<input id="qc-max-chars" type="number" value="${state.subtitleMaximum}" min="1" max="50"></label>`}${state.subtitleBusy ? button('取消', 'qc-cancel') : ''}${button(state.subtitleBusy ? '正在质检…' : '开始质检', 'qc-run', 'primary', state.subtitleBusy ? 'loader-circle' : 'play')}</div><section class="panel qc-results qc-solo-results"><div class="panel-title"><h2>${rows.length ? `检测结果 · ${rows.length} 条` : '检测结果'}</h2><small>双击结果定位</small></div><table class="data-table"><thead>${repeat ? '<tr><th>时间线</th><th>时间码</th><th>相邻字幕内容</th><th>重复内容</th></tr>' : '<tr><th>时间线</th><th>时间码</th><th>字数</th><th>字幕内容</th></tr>'}</thead><tbody>${body}</tbody></table></section></div></section>`);
};

subtitleExport = function subtitleExportRefined() {
  const rows = state.timelines; const selected = state.subtitleExportSelection;
  return layout(`<section class="ref-page subtitle-export-page">${pageHead('字幕导出', '从 Resolve 原生字幕轨生成标准 SRT 文件')}<section class="panel export-step"><div class="export-step-head"><h2>1. 选择时间线</h2>${selectionControls.count('export')}</div><div class="table-scroll"><table class="data-table export-timeline-table"><thead><tr><th class="select-column">${selectionControls.master('export')}</th><th>时间线名称</th><th>时长</th><th>帧率</th><th>分辨率</th></tr></thead><tbody>${rows.map(item => `<tr><td class="select-column">${selectionControls.row('export', item)}</td><td>${escapeHtml(item.name)}</td><td>${escapeHtml(item.duration || '—')}</td><td>${item.fps || '—'} fps</td><td>${escapeHtml(item.resolution || '—')}</td></tr>`).join('') || '<tr><td colspan="5" class="empty">尚未读取时间线。</td></tr>'}</tbody></table></div></section><section class="panel export-step"><h2>2. 导出方式</h2><div class="export-mode-grid"><label class="export-mode-card"><input type="radio" name="subtitle-export-mode" value="separate" checked><b>分别导出</b><small>为每条时间线生成独立 SRT，文件名沿用时间线名称。</small></label><label class="export-mode-card"><input type="radio" name="subtitle-export-mode" value="merge"><b>合并导出</b><small>按当前选择顺序写入同一个 SRT，并自动预留时间间隔。</small></label></div></section><section class="panel export-step export-directory"><h2>3. 保存位置</h2><label>导出目录<input id="subtitle-export-directory" value="${escapeHtml(state.subtitleExportDirectory)}" placeholder="选择 SRT 保存文件夹" readonly></label>${button('选择目录', 'subtitle-export-browse', '', 'folder')}</section>${state.subtitleExportResult ? `<section class="panel export-result"><h2>${icon('check-circle-2')} 导出完成</h2><p>共导出 ${state.subtitleExportResult.totalSubtitles} 条字幕。</p>${state.subtitleExportResult.files.map(file => `<div><b>${escapeHtml(file.timeline)}</b><small>${escapeHtml(file.filePath)}</small></div>`).join('')}</section>` : ''}<footer class="export-action">${state.subtitleExportBusy ? button('取消', 'subtitle-export-cancel') : ''}${button(state.subtitleExportBusy ? '正在导出…' : `开始导出（${selected.size} 条时间线）`, 'subtitle-export-run-refined', 'primary', state.subtitleExportBusy ? 'loader-circle' : 'download')}</footer></section>`);
};

voiceClone = function voiceCloneRefined() {
  const profiles = state.voiceProfiles; const projects = state.voiceProjects;
  return layout(`<section class="ref-page audio-page">${pageHead('音色克隆', '创建音色档案，并将生成的语音导入指定 Resolve 媒体池文件夹')}<div class="voice-reference-layout"><main class="voice-reference-main"><section class="panel audio-step"><h2>1. 创建音色档案</h2><label>角色名称<input id="voice-character-name" placeholder="例如：女主角 · 苏晚"></label><label class="audio-dropzone" for="voice-reference-file">${icon('upload')}<b>上传参考音频</b><small>WAV / MP3 / M4A / FLAC，建议干净单人声</small></label><input id="voice-reference-file" type="file" accept="audio/*" hidden><label>目标剧本<select id="voice-project">${projects.map(item => `<option value="${item.id}">${escapeHtml(item.title || item.name)}</option>`).join('') || '<option value="">请先连接并选择剧本</option>'}</select></label>${button('创建音色', 'voice-create', 'primary', 'audio-lines')}</section><section class="panel audio-step"><h2>2. 生成并导入媒体池</h2><label>选择音色<select id="voice-profile">${profiles.map(profile => `<option value="${profile.id}">${escapeHtml(profile.character_name || profile.name)}</option>`).join('') || '<option value="">暂无可用音色</option>'}</select></label><label>生成文本<textarea id="voice-generate-text" rows="4" placeholder="输入要生成的对白或旁白"></textarea></label><label class="media-folder-field">导入媒体夹名称<input id="voice-media-folder" value="${escapeHtml(state.voiceMediaFolder)}" placeholder="例如：角色配音"><small>媒体池根目录下不存在该文件夹时会自动创建。</small></label>${button('生成并导入', 'voice-generate', 'primary', 'play')}${state.voiceResult ? `<p class="audio-result">${escapeHtml(state.voiceResult)}</p>` : ''}</section></main><aside class="voice-library panel"><div class="panel-title"><h2>我的音色库</h2>${button('刷新', 'voice-refresh', '', 'refresh-cw')}</div><div class="voice-profile-list">${profiles.length ? profiles.map(profile => `<article><span class="voice-avatar">${escapeHtml((profile.character_name || '?')[0])}</span><p><b>${escapeHtml(profile.character_name || profile.name)}</b><small>${escapeHtml(profile.created_at || '可用于生成')}</small></p></article>`).join('') : '<p class="empty">创建完成的真实音色会显示在这里。</p>'}</div></aside></div></section>`);
};

vocalSeparation = function vocalSeparationRefined() {
  const selected = state.separationSelection;
  return layout(`<section class="ref-page audio-page separation-batch-page">${pageHead('批量人声分离', '选择多条时间线依次导出音频，GPU 任务在本地服务中受控排队')}
    <div class="separation-batch-layout"><main>
      <section class="panel audio-step"><div class="panel-title"><h2>1. 选择时间线</h2>${selectionControls.count('separation')}</div>
        <table class="data-table batch-selection-table"><thead><tr><th class="select-column">${selectionControls.master('separation')}</th><th>时间线</th><th>时长</th><th>帧率</th></tr></thead><tbody>${state.timelines.map(item => `<tr><td>${selectionControls.row('separation', item)}</td><td>${escapeHtml(item.name)}</td><td>${escapeHtml(item.duration || '—')}</td><td>${item.fps || '—'} fps</td></tr>`).join('') || '<tr><td colspan="4" class="empty">尚未读取 Resolve 时间线。</td></tr>'}</tbody></table>
        
      </section>
      <section class="panel audio-step"><h2>2. 分离与导入设置</h2><div class="audio-select-grid"><label>模型<select id="separation-model"><option value="htdemucs_ft">HTDemucs FT（推荐）</option><option value="htdemucs">HTDemucs</option></select></label><label>分离方式<select id="separation-mode"><option value="full_split">人声 + 伴奏</option><option value="vocals">仅人声</option></select></label></div><div class="audio-select-grid"><label>人声音轨<select id="separation-vocals-track"><option value="1">A1</option><option value="2">A2</option></select></label><label>伴奏音轨<select id="separation-music-track"><option value="2">A2</option><option value="3">A3</option></select></label></div><label class="media-folder-field">导入媒体夹名称<input id="separation-media-folder" value="${escapeHtml(state.separationMediaFolder)}"><small>结果准备好后，可在任务中心逐条下载并插入目标音轨。</small></label></section>
      <section class="panel audio-cta"><div><h2>3. 提交批量任务</h2><p>提交后可离开页面，任务中心会持续同步每条时间线的状态。</p></div>${button(state.separationSubmitting ? '正在逐条提交…' : `提交 ${selected.size} 条时间线`, 'separation-submit', 'primary', 'audio-lines')}</section>
    </main><aside><section class="panel separation-queue-card"><h3>队列策略</h3><p>Resolve 音频导出按顺序执行。</p><p>后端 GPU 队列控制并发，避免显存竞争。</p><p>下载与插入操作由任务中心明确触发。</p></section></aside></div>
  </section>`);
};



loadProjectInitPreflight = async function refinedPreflight() {
  if (!window.subtitleQc?.projectInitPreflight) throw new Error('请在 DaVinci Resolve 中打开插件后读取项目。');
  const preflight = await window.subtitleQc.projectInitPreflight({ templateName: state.initTemplate, conflictMode: 'skip' });
  state.initEpisodes = preflight.episodes || []; state.initIssues = preflight.issues || [];
  selectionControls.reconcile('init');
};

async function refreshServiceStatus() {
  state.serviceStatus = 'pending'; render();
  try { const response = await fetch(`${service.url.replace(/\/$/, '')}/openapi.json`, { method: 'GET' }); state.serviceStatus = response.ok ? 'online' : 'offline'; }
  catch (_) { state.serviceStatus = 'offline'; }
  render();
}
const JOB_POLL_MAX_WAIT_MS = 12 * 60 * 60 * 1000;
async function waitForJob(jobId, onUpdate) {
  const startedAt = Date.now();
  let consecutiveErrors = 0;
  while (Date.now() - startedAt < JOB_POLL_MAX_WAIT_MS) {
    let job;
    try {
      job = await api(`/api/qc/jobs/${encodeURIComponent(jobId)}`);
      consecutiveErrors = 0;
    } catch (error) {
      if (isAuthenticationError(error)) throw error;
      consecutiveErrors += 1;
      if (consecutiveErrors >= 10) throw new Error(`连续 10 次无法读取后台任务：${error.message || error}`);
      await new Promise(resolve => setTimeout(resolve, 1500));
      continue;
    }
    onUpdate(job);
    if (job.status === 'completed') return job;
    if (job.status === 'failed' || job.status === 'cancelled') throw new Error(job.error || '任务未完成。');
    await new Promise(resolve => setTimeout(resolve, 1200));
  }
  throw new Error('后台任务运行超过 12 小时，请在任务中心检查状态。');
}

async function startVoiceGeneration() {
  const profileId = document.querySelector('#voice-profile')?.value || state.selectedVoiceProfile; const text = document.querySelector('#voice-generate-text')?.value.trim();
  state.voiceMediaFolder = document.querySelector('#voice-media-folder')?.value.trim() || '音色克隆';
  if (!profileId || !text) throw new Error('请选择音色并输入生成文本。');
  state.selectedVoiceProfile = profileId;
  state.voiceResult = '正在提交音色生成任务…'; render();
  const task = await api('/api/voice-clone/generate', { method: 'POST', body: { profile_id: profileId, text } });
  registerBackgroundTask(task.job_id, { kind: 'voice-clone', name: text.slice(0, 48), folderName: state.voiceMediaFolder });
  const job = await waitForJob(task.job_id, status => { state.voiceResult = `正在生成语音… ${Math.round((status.progress || 0) * 100)}%`; render(); });
  const filePath = await window.subtitleQc.downloadVoiceAudio({ url: service.url, token: service.token, jobId: task.job_id });
  const imported = await window.subtitleQc.importVoiceAudio({ filePath, name: text.slice(0, 48), folderName: state.voiceMediaFolder });
  state.voiceResult = `生成完成，已导入媒体池「${imported.folder}」。`; render();
}

voiceClone = function voiceCloneWithStableSelection() {
  const projects = state.voiceProjects;
  const profiles = state.voiceProfiles;
  const selectedProject = state.selectedVoiceProject;
  const selectedProfile = state.selectedVoiceProfile;
  const projectOptions = projects.length
    ? projects.map((item) => `<option value="${item.id}" ${String(item.id) === String(selectedProject) ? 'selected' : ''}>${escapeHtml(item.title || item.name)}</option>`).join('')
    : '<option value="">请先连接并选择已审核剧本</option>';
  const profileOptions = profiles.length
    ? profiles.map((profile) => `<option value="${profile.id}" ${String(profile.id) === String(selectedProfile) ? 'selected' : ''}>${escapeHtml(profile.character_name || profile.name || '未命名音色')}</option>`).join('')
    : '<option value="">暂无可用音色</option>';
  const createStatus = state.voiceCreateStatus ? `<p class="audio-result voice-create-status ${state.voiceCreateStatus.startsWith('创建失败') ? 'error' : ''}">${escapeHtml(state.voiceCreateStatus)}</p>` : '';
  return layout(`<section class="ref-page audio-page">${pageHead('音色克隆', '先选择剧本并创建角色音色，再从音色库选择目标音色进行生成')}<div class="voice-reference-layout"><main class="voice-reference-main"><section class="panel audio-step"><h2>1. 填写角色名称</h2><label>角色名称<input id="voice-character-name" value="${escapeHtml(state.voiceCharacterName || '')}" placeholder="例如：女主角 · 苏晚" maxlength="80"></label></section><section class="panel audio-step"><h2>2. 选择剧本</h2><label>目标剧本<select id="voice-project">${projectOptions}</select></label></section><section class="panel audio-step"><h2>3. 上传参考音频</h2><p>请上传清晰、安静的单人参考音频，建议 10 秒以上。</p><label class="audio-dropzone" for="voice-reference-file">${icon('upload')}<b>点击上传或拖拽音频文件到此处</b><small>支持 WAV / MP3 / M4A / FLAC，文件大小不超过 100MB</small></label><input id="voice-reference-file" type="file" accept="audio/*" hidden><p class="selected-file">${escapeHtml(state.voiceReferenceFileName || '尚未选择参考音频')}</p></section><section class="panel audio-cta"><div><h2>4. 创建音色</h2><p>创建完成后，右侧音色库会自动刷新。</p>${createStatus}</div>${button(state.voiceCreateBusy ? '正在创建…' : '创建音色', 'voice-create', 'primary', state.voiceCreateBusy ? 'loader-circle' : 'audio-lines')}</section><section class="panel audio-step"><h2>5. 克隆音色</h2><label>选择音色<select id="voice-profile">${profileOptions}</select></label><label>生成文本<textarea id="voice-generate-text" rows="4" placeholder="输入要生成的对白或旁白"></textarea></label><label class="media-folder-field">导入媒体夹名称<input id="voice-media-folder" value="${escapeHtml(state.voiceMediaFolder)}" placeholder="例如：角色配音"><small>媒体池根目录下不存在该文件夹时会自动创建。</small></label>${button('生成并导入', 'voice-generate', 'primary', 'play')}${state.voiceResult ? `<p class="audio-result">${escapeHtml(state.voiceResult)}</p>` : ''}</section></main><aside class="voice-library panel"><div class="panel-title"><h2>我的音色库 <small>（${profiles.length}）</small></h2>${button('刷新', 'voice-refresh', '', 'refresh-cw')}</div><label class="voice-search">${icon('search')}<input placeholder="搜索角色名称" aria-label="搜索角色名称"></label><div class="voice-profile-list">${profiles.length ? profiles.map((profile) => `<article class="${String(profile.id) === String(selectedProfile) ? 'selected' : ''}"><span class="voice-avatar">${escapeHtml((profile.character_name || profile.name || '?')[0])}</span><p><b>${escapeHtml(profile.character_name || profile.name || '未命名音色')}</b><small>${escapeHtml(profile.created_at || '可用于生成')}</small></p></article>`).join('') : '<p class="empty">创建完成的真实音色会显示在这里。</p>'}</div><section class="voice-tips"><h3>使用提示</h3><p>生成时会严格使用上方选择的音色，不会强制回退到第一个音色。</p></section></aside></div></section>`);
};

async function startSeparation() {
  const timelineIndexes = [...state.separationSelection]; const mode = document.querySelector('#separation-mode')?.value || 'full_split'; const model = document.querySelector('#separation-model')?.value || 'htdemucs_ft';
  const vocalsTrack = Number(document.querySelector('#separation-vocals-track')?.value || 1); const musicTrack = Number(document.querySelector('#separation-music-track')?.value || 2);
  state.separationMediaFolder = document.querySelector('#separation-media-folder')?.value.trim() || '人声分离媒体';
  if (!timelineIndexes.length) throw new Error('请至少选择一条时间线。');
  state.separationSubmitting = true; render();
  const submitted = []; const failures = [];
  for (const timelineIndex of timelineIndexes) {
    const timeline = state.timelines.find(item => Number(item.index) === Number(timelineIndex));
    try {
      const task = await window.subtitleQc.submitVocalSeparation({ timelineIndex, url: service.url, token: service.token, model, mode });
      registerBackgroundTask(task.job_id, { kind: 'vocal-separation', timelineIndex, timelineName: timeline?.name || `#${timelineIndex}`, mode, model, vocalsTrack, musicTrack, folderName: state.separationMediaFolder });
      submitted.push(task.job_id);
    } catch (error) { failures.push(`${timeline?.name || `#${timelineIndex}`}：${error.message || error}`); }
  }
  state.separationSubmitting = false;
  if (!submitted.length) { render(); throw new Error(failures[0] || '没有任务提交成功。'); }
  location.hash = '#/task-center';
  toast(`已提交 ${submitted.length} 条人声分离任务${failures.length ? `，${failures.length} 条失败` : ''}。`);
  return { submitted, failures };
}

const TASK_META_STORAGE_KEY = 'duanju.taskMeta.v1';
Object.assign(state, {
  jobs: [],
  taskFilter: 'all',
  taskCenterLoading: false,
  taskActionMessage: {},
});

function loadTaskMetadata() {
  try { return JSON.parse(localStorage.getItem(TASK_META_STORAGE_KEY) || '{}'); }
  catch (_) { return {}; }
}

const taskMetadata = loadTaskMetadata();
function saveTaskMetadata() { localStorage.setItem(TASK_META_STORAGE_KEY, JSON.stringify(taskMetadata)); }
function registerBackgroundTask(jobId, metadata = {}) {
  if (!jobId) return;
  taskMetadata[jobId] = { ...(taskMetadata[jobId] || {}), ...metadata, registeredAt: Date.now() };
  saveTaskMetadata();
  taskMonitor.start();
}

function inferTaskKind(job) {
  if (taskMetadata[job.job_id]?.kind) return taskMetadata[job.job_id].kind;
  const text = `${job.name || ''} ${(job.steps || []).map(step => step.name).join(' ')}`.toLowerCase();
  if (text.includes('人声分离') || text.includes('separat')) return 'vocal-separation';
  if (text.includes('音色') || text.includes('voice')) return 'voice-clone';
  if (text.includes('asr') || text.includes('字幕识别') || text.includes('视频转 srt')) return 'asr';
  if (text.includes('字幕') || job.result?.corrected_srt) return 'subtitle';
  return 'other';
}

function taskKindLabel(kind) {
  return {
    'vocal-separation': '人声分离',
    'voice-clone': '音色克隆',
    asr: '语音识别字幕',
    subtitle: '字幕任务',
    other: '其他任务',
  }[kind] || '其他任务';
}

function taskStatusLabel(status) {
  return { pending: '排队中', running: '处理中', completed: '已完成', failed: '失败', cancelled: '已取消' }[status] || status;
}

function taskResultSummary(job) {
  if (job.status === 'failed') return job.error || '任务执行失败。';
  if (job.status === 'cancelled') return '任务已取消。';
  if (job.status !== 'completed') {
    const active = (job.steps || []).find(step => step.status === 'running');
    return active?.message || active?.name || '等待后台处理。';
  }
  const result = job.result || {};
  if (result.files) return `已生成 ${Object.values(result.files).filter(Boolean).length} 个音频结果。`;
  if (result.corrected_srt || result.srt_path) {
    const aiChanges = Number(result.ai_corrections || result.corrections || 0);
    return aiChanges ? `字幕结果已生成，AI 校正 ${aiChanges} 处。` : '字幕识别结果已生成。';
  }
  if (result.summary) return Object.entries(result.summary).filter(([, value]) => value !== false && value !== null).slice(0, 4).map(([key, value]) => `${key}: ${value}`).join(' · ');
  return '后台结果已就绪。';
}

function taskActionMarkup(job) {
  const kind = inferTaskKind(job);
  const meta = taskMetadata[job.job_id] || {};
  if (job.status === 'pending' || job.status === 'running') return button('取消', 'task-cancel').replace('data-action=', `data-job-id="${job.job_id}" data-action=`);
  if (job.status === 'failed' || job.status === 'cancelled') return button('重试', 'task-retry', '', 'refresh-cw').replace('data-action=', `data-job-id="${job.job_id}" data-action=`);
  if (job.status !== 'completed') return '';
  if (kind === 'asr') {
    if (!meta.autoImport) return button(meta.applied ? '已下载 SRT' : '下载 SRT', 'task-result', meta.applied ? '' : 'primary', 'download').replace('data-action=', `data-job-id="${job.job_id}" data-action=`);
    if (meta.applied) return button('已自动导入', 'task-result', '', 'check-circle-2').replace('data-action=', `data-job-id="${job.job_id}" data-action=`);
    if (meta.importing) return `<button class="ui-button" type="button" disabled>${icon('loader-circle')}正在自动导入</button>`;
    if (meta.deliveryError) return button('重试导入', 'task-result', 'primary', 'refresh-cw').replace('data-action=', `data-job-id="${job.job_id}" data-action=`);
    return `<button class="ui-button" type="button" disabled>${icon('loader-circle')}等待自动导入</button>`;
  }
  if (kind === 'vocal-separation') return button(meta.applied ? '已导入音轨' : '下载并导入', 'task-result', meta.applied ? '' : 'primary', 'download').replace('data-action=', `data-job-id="${job.job_id}" data-action=`);
  if (kind === 'voice-clone') return button(meta.applied ? '已导入媒体池' : '下载并导入', 'task-result', meta.applied ? '' : 'primary', 'download').replace('data-action=', `data-job-id="${job.job_id}" data-action=`);
  return button('查看结果', 'task-result', '', 'file-text').replace('data-action=', `data-job-id="${job.job_id}" data-action=`);
}

function taskCenter() {
  const jobs = state.jobs.filter(job => state.taskFilter === 'all' || (state.taskFilter === 'running' ? ['pending', 'running'].includes(job.status) : job.status === state.taskFilter));
  const counts = state.jobs.reduce((result, job) => ({ ...result, [job.status]: (result[job.status] || 0) + 1 }), {});
  return layout(`<section class="ref-page task-center-page">${pageHead('任务中心', '统一查看后台任务进度，并在任务完成后下载、导入或确认替换结果', button('刷新', 'task-refresh', '', 'refresh-cw'))}
    <div class="task-metrics">
      <article><small>全部任务</small><b>${state.jobs.length}</b></article>
      <article><small>处理中</small><b>${(counts.pending || 0) + (counts.running || 0)}</b></article>
      <article><small>已完成</small><b>${counts.completed || 0}</b></article>
      <article><small>失败 / 取消</small><b>${(counts.failed || 0) + (counts.cancelled || 0)}</b></article>
    </div>
    <section class="panel task-center-panel">
      <div class="task-center-toolbar"><div class="qc-tabs">${[['all','全部'],['running','处理中'],['completed','已完成'],['failed','失败']].map(([value, label]) => `<button class="qc-tab ${state.taskFilter === value ? 'active' : ''}" data-action="task-filter" data-task-filter="${value}">${label}</button>`).join('')}</div><small>${state.taskCenterLoading ? '正在同步后台状态…' : '页面切换后任务仍会在后台运行'}</small></div>
      <div class="task-list">${jobs.length ? jobs.map(job => {
        const kind = inferTaskKind(job); const progress = Math.round((Number(job.progress) || 0) * 100); const meta = taskMetadata[job.job_id] || {};
        const context = [meta.timelineName, ASR_LANGUAGES.get(meta.language) || meta.episodeTitle].filter(Boolean).join(' · ');
        const taskContext = kind === 'asr' && context ? `<small class="task-context">${escapeHtml(context)}</small>` : '';
        return `<article class="task-row ${job.status}">
          <span class="task-kind-icon">${icon(kind === 'vocal-separation' ? 'audio-lines' : kind === 'voice-clone' ? 'mic-2' : 'file-text')}</span>
          <div class="task-row-main"><div><b>${escapeHtml(job.name || taskKindLabel(kind))}</b><span class="task-kind">${taskKindLabel(kind)}</span><span class="task-status ${job.status}">${taskStatusLabel(job.status)}</span></div>${taskContext}<p>${escapeHtml(state.taskActionMessage[job.job_id] || taskResultSummary(job))}</p><progress value="${progress}" max="100" aria-label="${escapeHtml(job.name || '任务')}进度"></progress><small>${progress}% · ${new Date((job.updated_at || job.created_at || 0) * 1000).toLocaleString()}</small></div>
          <div class="task-row-actions">${taskActionMarkup(job)}</div>
        </article>`;
      }).join('') : `<p class="empty">${service.token ? '暂无符合筛选条件的任务。' : '登录后可加载当前账户的任务。'}</p>`}</div>
    </section>
  </section>`);
}

const taskMonitor = {
  timer: null,
  inFlight: null,
  running: false,
  generation: 0,
  async refresh({ rerender = true } = {}) {
    if (!service.token) { state.jobs = []; this.stop(); if (rerender && state.route === '/task-center') render(); return []; }
    if (this.inFlight) return this.inFlight;
    const requestToken = service.token;
    state.taskCenterLoading = true;
    this.inFlight = api('/api/qc/jobs')
      .then(data => {
        if (service.token !== requestToken) return [];
        state.jobs = (data.jobs || []).sort((left, right) => Number(right.updated_at || right.created_at || 0) - Number(left.updated_at || left.created_at || 0));
        void processAutoSubtitleDeliveries(state.jobs);
        return state.jobs;
      })
      .finally(() => {
        state.taskCenterLoading = false;
        this.inFlight = null;
        if (rerender && state.route === '/task-center') render();
      });
    return this.inFlight;
  },
  stop() {
    this.running = false;
    this.generation += 1;
    if (this.timer) clearTimeout(this.timer);
    this.timer = null;
  },
  start() {
    if (this.running || !service.token) return;
    this.running = true;
    const generation = ++this.generation;
    const tick = async () => {
      if (!this.running || generation !== this.generation || !service.token) return this.stop();
      this.timer = null;
      try { await this.refresh({ rerender: true }); }
      catch (error) {
        if (isAuthenticationError(error) && !service.token) return this.stop();
      }
      if (!this.running || generation !== this.generation || !service.token) return this.stop();
      this.timer = setTimeout(tick, state.jobs.some(job => ['pending', 'running'].includes(job.status)) ? 1800 : 5000);
    };
    void tick();
  },
};

async function applyTaskResult(job, options = {}) {
  const kind = inferTaskKind(job);
  const meta = taskMetadata[job.job_id] || {};
  if (kind === 'asr') {
    // A failed automatic import already has a local SRT. Manual retry should
    // only re-enter Resolve and import that file.
    const filePath = meta.resultPath || await window.subtitleQc.downloadSrt({ url: service.url, token: service.token, jobId: job.job_id });
    meta.resultPath = filePath;
    if (meta.autoImport) {
      if (state.asrSubmitting) throw new Error('正在提交字幕任务，请在提交结束后重试导入。');
      if (!meta.timelineIndex) throw new Error('该任务缺少目标时间线信息，无法自动导入。');
      const imported = await window.subtitleQc.importCorrectedSrt({
        timelineIndex: meta.timelineIndex,
        timelineName: meta.timelineName,
        timelineUniqueId: meta.timelineUniqueId,
        directTranscription: Boolean(meta.language),
        filePath,
        subtitlePreset: meta.subtitlePreset || '',
        restoreOriginalTimeline: options.restoreOriginalTimeline !== false,
      });
      meta.applied = true;
      meta.importing = false;
      meta.deliveryError = '';
      meta.importResult = imported;
      const presetMessage = imported.subtitlePreset ? `，已应用预设「${imported.subtitlePreset}」` : '';
      state.taskActionMessage[job.job_id] = `已自动覆盖「${meta.timelineName}」字幕轨道并校验 ${imported.subtitleCount || imported.importedCueCount || imported.cueCount || '全部'} 条字幕${presetMessage}。`;
    } else {
      meta.applied = true;
      state.taskActionMessage[job.job_id] = `SRT 已下载到 ${filePath}`;
    }
  } else if (kind === 'vocal-separation') {
    if (!meta.timelineIndex) throw new Error('该历史任务缺少目标时间线信息，请从人声分离页面重新提交。');
    const vocals = await window.subtitleQc.downloadSeparatedStem({ url: service.url, token: service.token, jobId: job.job_id, stem: 'vocals' });
    await window.subtitleQc.insertSeparatedAudio({ timelineIndex: meta.timelineIndex, filePath: vocals, trackIndex: meta.vocalsTrack || 1, folderName: meta.folderName || '人声分离媒体' });
    if (meta.mode !== 'vocals') {
      const music = await window.subtitleQc.downloadSeparatedStem({ url: service.url, token: service.token, jobId: job.job_id, stem: 'no_vocals' });
      await window.subtitleQc.insertSeparatedAudio({ timelineIndex: meta.timelineIndex, filePath: music, trackIndex: meta.musicTrack || 2, folderName: meta.folderName || '人声分离媒体' });
    }
    meta.applied = true; state.taskActionMessage[job.job_id] = '分离结果已下载、导入媒体池并插入目标音轨。';
  } else if (kind === 'voice-clone') {
    const audio = await window.subtitleQc.downloadVoiceAudio({ url: service.url, token: service.token, jobId: job.job_id });
    const imported = await window.subtitleQc.importVoiceAudio({ filePath: audio, name: meta.name || job.name, folderName: meta.folderName || '音色克隆' });
    meta.applied = true; state.taskActionMessage[job.job_id] = `语音已导入媒体池「${imported.folder}」。`;
  } else {
    state.taskActionMessage[job.job_id] = taskResultSummary(job);
  }
  taskMetadata[job.job_id] = meta;
  saveTaskMetadata();
  render();
}

let autoSubtitleDeliveryRunning = false;
async function processAutoSubtitleDeliveries(jobs) {
  if (state.asrSubmitting || autoSubtitleDeliveryRunning || !window.subtitleQc?.importCorrectedSrt || !window.subtitleQc?.downloadSrt) return;
  const ready = (jobs || []).filter(job => {
    const meta = taskMetadata[job.job_id] || {};
    return job.status === 'completed' && inferTaskKind(job) === 'asr' && meta.autoImport && !meta.applied && !meta.importing && !meta.deliveryError;
  });
  if (!ready.length) return;
  autoSubtitleDeliveryRunning = true;
  try {
    for (const job of ready) {
      const meta = taskMetadata[job.job_id] || {};
      meta.importing = true;
      taskMetadata[job.job_id] = meta;
      state.taskActionMessage[job.job_id] = `正在下载并写入「${meta.timelineName || '目标时间线'}」…`;
      saveTaskMetadata();
      if (state.route === '/task-center') render();
      try {
        await applyTaskResult(job);
      } catch (error) {
        meta.importing = false;
        meta.deliveryError = error.message || String(error);
        taskMetadata[job.job_id] = meta;
        state.taskActionMessage[job.job_id] = `自动导入失败：${meta.deliveryError}`;
        saveTaskMetadata();
        if (state.route === '/task-center') render();
      }
    }
  } finally {
    autoSubtitleDeliveryRunning = false;
  }
}

document.addEventListener('click', async event => {
  const target = event.target.closest('[data-action]');
  const action = target?.dataset.action;
  if (!['task-refresh', 'task-filter', 'task-cancel', 'task-retry', 'task-result'].includes(action)) return;
  event.preventDefault(); event.stopImmediatePropagation();
  try {
    if (action === 'task-refresh') { await taskMonitor.refresh({ rerender: true }); return; }
    if (action === 'task-filter') { state.taskFilter = target.dataset.taskFilter || 'all'; render(); return; }
    const jobId = target.dataset.jobId;
    const job = state.jobs.find(item => item.job_id === jobId);
    if (!job) throw new Error('任务不存在或尚未同步。');
    if (action === 'task-cancel') {
      await api(`/api/qc/jobs/${encodeURIComponent(jobId)}/cancel`, { method: 'POST', body: {} });
      await taskMonitor.refresh({ rerender: true });
      return;
    }
    if (action === 'task-retry') {
      const result = await api(`/api/qc/jobs/${encodeURIComponent(jobId)}/retry`, { method: 'POST', body: {} });
      if (result.job_id && taskMetadata[jobId]) {
        registerBackgroundTask(result.job_id, {
          ...taskMetadata[jobId],
          applied: false,
          importing: false,
          deliveryError: '',
          resultPath: '',
        });
      }
      await taskMonitor.refresh({ rerender: true });
      return;
    }
    const meta = taskMetadata[jobId] || {};
    if (meta.applied) {
      state.taskActionMessage[jobId] = inferTaskKind(job) === 'asr' && meta.autoImport
        ? `已自动写入「${meta.timelineName || '目标时间线'}」。`
        : taskResultSummary(job);
      render();
      return;
    }
    const isSubtitleImportRetry = action === 'task-result'
      && Boolean(meta.deliveryError)
      && inferTaskKind(job) === 'asr'
      && meta.autoImport;
    meta.deliveryError = '';
    meta.importing = false;
    taskMetadata[jobId] = meta;
    saveTaskMetadata();
    await applyTaskResult(job, { restoreOriginalTimeline: !isSubtitleImportRetry });
  } catch (error) {
    const message = error.message || String(error);
    const failedJobId = target?.dataset.jobId;
    const failedJob = state.jobs.find(item => item.job_id === failedJobId);
    const failedMeta = failedJobId ? (taskMetadata[failedJobId] || {}) : {};
    if (failedJob && inferTaskKind(failedJob) === 'asr' && failedMeta.autoImport) {
      failedMeta.importing = false;
      failedMeta.deliveryError = message;
      taskMetadata[failedJobId] = failedMeta;
      state.taskActionMessage[failedJobId] = `字幕重试导入失败：${message}`;
      saveTaskMetadata();
      render();
    }
    toast(message, true);
  }
}, true);

document.addEventListener('change', event => {
  const node = event.target;
  if (node.id === 'voice-project') {
    event.stopImmediatePropagation();
    state.selectedVoiceProject = node.value;
    loadVoiceCloneData(node.value).then(render).catch(error => toast(error.message || String(error), true));
    return;
  }
  if (node.id === 'voice-profile') {
    event.stopImmediatePropagation();
    state.selectedVoiceProfile = node.value;
    return;
  }
  if (node.id === 'voice-reference-file') {
    event.stopImmediatePropagation();
    state.voiceReferenceFile = node.files?.[0] || null;
    state.voiceReferenceFileName = state.voiceReferenceFile?.name || '';
    const status = document.querySelector('.selected-file');
    if (status) status.textContent = state.voiceReferenceFileName || '尚未选择参考音频';
    return;
  }
  if (node.name === 'init-template') { state.initTemplate = node.value; loadProjectInitPreflight().then(render).catch(error => toast(error.message, true)); return; }
}, true);

document.addEventListener('input', event => {
  if (event.target.id === 'voice-character-name') state.voiceCharacterName = event.target.value;
}, true);

document.addEventListener('click', async event => {
  const target = event.target.closest('[data-action]'); if (!target) return; const action = target.dataset.action;
  if (!['init-toggle-all','init-invert','init-run-refined','init-cancel-refined','batch-toggle-all','batch-clear','export-toggle-all','subtitle-export-run-refined','subtitle-export-cancel','voice-generate','separation-toggle-all','separation-submit'].includes(action)) return;
  event.preventDefault(); event.stopImmediatePropagation();
  try {
    if (action === 'init-toggle-all') { const selectable = state.initEpisodes.filter(item => item.eligible && !item.hasConflict); state.selectedInitEpisodes = state.selectedInitEpisodes.size === selectable.length ? new Set() : new Set(selectable.map(item => item.name)); render(); return; }
    if (action === 'init-invert') { const selectable = state.initEpisodes.filter(item => item.eligible && !item.hasConflict); state.selectedInitEpisodes = new Set(selectable.filter(item => !state.selectedInitEpisodes.has(item.name)).map(item => item.name)); render(); return; }
    if (action === 'init-run-refined') { if (!state.selectedInitEpisodes.size) throw new Error('请至少选择一个素材媒体夹。'); state.initBusy = true; render(); try { const result = await window.subtitleQc.projectInitRun({ templateName: state.initTemplate, conflictMode: 'stop', sceneCuts: true, normalize: true, tailFrame: true, materialFolderNames: [...state.selectedInitEpisodes] }); toast(`创建完成：${result.created?.length || 0} 条时间线。`); } finally { state.initBusy = false; render(); } return; }
    if (action === 'init-cancel-refined') { if (window.subtitleQc?.cancelOperation) await window.subtitleQc.cancelOperation(); state.initBusy = false; render(); return; }
    if (action === 'batch-toggle-all') { state.selectedTimelines = selectedAll(state.selectedTimelines) ? new Set() : new Set(state.timelines.map(item => item.index)); render(); return; }
    if (action === 'batch-clear') { state.selectedTimelines.clear(); render(); return; }
    if (action === 'export-toggle-all') { state.subtitleExportSelection = selectedAll(state.subtitleExportSelection) ? new Set() : new Set(state.timelines.map(item => item.index)); render(); return; }
    if (action === 'subtitle-export-run-refined') { if (!state.subtitleExportSelection.size || !state.subtitleExportDirectory) throw new Error('请先选择时间线和导出目录。'); const mode = document.querySelector('input[name="subtitle-export-mode"]:checked')?.value || 'separate'; state.subtitleExportBusy = true; render(); try { state.subtitleExportResult = await window.subtitleQc.exportSubtitles({ timelineIndexes: [...state.subtitleExportSelection], outputDirectory: state.subtitleExportDirectory, merge: mode === 'merge' }); toast('字幕导出完成。'); } finally { state.subtitleExportBusy = false; render(); } return; }
    if (action === 'subtitle-export-cancel') { if (window.subtitleQc?.cancelOperation) await window.subtitleQc.cancelOperation(); state.subtitleExportBusy = false; render(); return; }
    if (action === 'voice-generate') return startVoiceGeneration();
    if (action === 'separation-toggle-all') { state.separationSelection = selectedAll(state.separationSelection) ? new Set() : new Set(state.timelines.map(item => item.index)); render(); return; }
    if (action === 'separation-submit') return startSeparation();
  } catch (error) { state.subtitleExportBusy = false; render(); toast(error.message || String(error), true); }
}, true);

render = function refinedRender() { const pages = { '/home': home, '/project-init': projectInit, '/batch-process': batch, '/script-manager': scripts, '/subtitle-qc': subtitleQc, '/asr': videoToSrt, '/subtitle-export': subtitleExport, '/picture-qc': pictureQc, '/black-frame': pictureQc, '/voice-clone': voiceClone, '/voice-separation': vocalSeparation, '/task-center': taskCenter }; document.getElementById('app').innerHTML = (pages[state.route] || unsupported)(); bindIcons(); };
// `routeController` below owns initial hydration and every hash change.
render();


let subtitlePresetPromise = null;
function subtitlePresetTargetTimeline() {
  const selected = state.timelines.filter(item => state.asrSelection?.has(item.index));
  return selected.find(item => Number(item.subtitleItems || 0) > 0)
    || state.timelines.find(item => Number(item.subtitleItems || 0) > 0)
    || selected[0]
    || state.timelines[0];
}

async function loadSubtitlePresets({ force = false } = {}) {
  if (!window.subtitleQc?.listSubtitlePresets) {
    state.subtitlePresetsStatus = 'unsupported';
    state.subtitlePresetsError = '请在 DaVinci Resolve 内打开插件后读取字幕预设。';
    return [];
  }
  const target = subtitlePresetTargetTimeline();
  if (!target) {
    state.subtitlePresetsStatus = 'no-timeline';
    state.subtitlePresetsError = '当前 Resolve 项目没有可读取的时间线。';
    return [];
  }
  if (!force && state.subtitlePresetsTimelineIndex === target.index && ['ready', 'empty', 'no-subtitle'].includes(state.subtitlePresetsStatus)) return state.subtitlePresets;
  if (subtitlePresetPromise) return subtitlePresetPromise;
  state.subtitlePresetsTimelineIndex = target.index;
  state.subtitlePresetsStatus = 'loading';
  state.subtitlePresetsError = '';
  subtitlePresetPromise = window.subtitleQc.listSubtitlePresets({ timelineIndex: target.index, timelineName: target.name })
    .then(result => {
      state.subtitlePresets = (Array.isArray(result) ? result : result?.presets || [])
        .map(preset => String(preset || '').trim())
        .filter(Boolean);
      if (result?.availability === 'no_subtitle_item') {
        state.subtitlePresetsStatus = 'no-subtitle';
        state.subtitlePresetsError = '目标时间线暂时没有字幕条目，无法打开字幕预设菜单。';
      } else if (state.subtitlePresets.length) {
        state.subtitlePresetsStatus = 'ready';
        state.subtitlePresetsError = '';
        if (state.subtitlePreset && !state.subtitlePresets.includes(state.subtitlePreset)) state.subtitlePreset = '';
      } else {
        state.subtitlePresetsStatus = 'empty';
        state.subtitlePresetsError = 'Resolve 当前没有已保存的字幕预设。';
      }
      return state.subtitlePresets;
    })
    .catch(error => {
      state.subtitlePresets = [];
      state.subtitlePresetsStatus = 'error';
      state.subtitlePresetsError = error.message || String(error);
      return [];
    })
    .finally(() => { subtitlePresetPromise = null; });
  return subtitlePresetPromise;
}

function asrDefaultMaximum(language) {
  return ['Chinese', 'Cantonese', 'Japanese'].includes(language) ? 9 : 30;
}

function videoToSrt() {
  const { selected } = selectionControls.summary('asr');
  const busy = state.asrSubmitting;
  const progress = state.asrSubmitProgress;
  const languageOptions = [...ASR_LANGUAGES].map(([value, label]) =>
    `<option value="${value}" ${value === state.asrLanguage ? 'selected' : ''}>${label}</option>`).join('');
  const presetOptions = state.subtitlePresets.map(preset => `<option value="${escapeHtml(preset)}" ${preset === state.subtitlePreset ? 'selected' : ''}>${escapeHtml(preset)}</option>`).join('');
  const savedPreset = state.subtitlePreset && !state.subtitlePresets.includes(state.subtitlePreset)
    ? `<option value="${escapeHtml(state.subtitlePreset)}" selected>${escapeHtml(state.subtitlePreset)}</option>` : '';
  const rows = state.timelines.map(timeline => {
    const subtitleCount = Number(timeline.subtitleItems) || 0;
    return `<tr class="${state.asrSelection.has(timeline.index) ? 'is-selected' : ''}">
      <td class="select-column">${selectionControls.row('asr', timeline, { className: 'asr-timeline-check' })}</td>
      <td><b>${escapeHtml(timeline.name)}</b></td>
      <td>${escapeHtml(timeline.duration || '—')}</td>
      <td><span class="asr-track-state ${subtitleCount ? 'warning' : 'ready'}">${subtitleCount ? `备份并替换 ${subtitleCount} 条` : '直接写入'}</span></td>
    </tr>`;
  }).join('');

  return layout(`<section class="ref-page video-to-srt-page asr-batch-page">
    ${pageHead('自动上字幕', '识别所选时间线中的语音，完成后自动写入 Resolve 字幕轨道。')}
    <section class="panel asr-mapping-panel">
      <div class="asr-mapping-tools">
        <div class="asr-timeline-heading"><h2>选择时间线</h2>${selectionControls.count('asr')}</div>
        <label for="asr-language">识别语言<select id="asr-language" ${busy ? 'disabled' : ''}>${languageOptions}</select></label>
        <button class="ui-button primary" type="button" data-action="asr-batch-submit" ${service.token && selected && !busy ? '' : 'disabled'}>
          ${icon(busy ? 'loader-circle' : 'play')}${busy ? '正在提交…' : '开始识别'}
        </button>
      </div>
      ${!service.token ? '<p class="asr-login-note">请先登录本地服务。<button class="ui-button" type="button" data-action="login">连接服务</button></p>' : ''}
      ${busy || progress.message ? `<div class="asr-submit-progress" role="status">
        <progress aria-label="任务提交进度" value="${progress.done}" max="${Math.max(progress.total, 1)}"></progress>
        <span>${escapeHtml(progress.message)}</span>
        ${busy ? `<button class="ui-button" type="button" data-action="asr-batch-cancel" ${state.asrCancelRequested ? 'disabled' : ''}>取消提交</button>` : '<a class="ui-button" href="#/task-center">查看任务</a>'}
      </div>` : ''}
      <div class="asr-mapping-table-wrap"><table class="data-table asr-mapping-table">
        <thead><tr><th class="select-column">${selectionControls.master('asr')}</th><th scope="col">Resolve 时间线</th><th scope="col">时长</th><th scope="col">字幕写入方式</th></tr></thead>
        <tbody>${rows || '<tr><td colspan="4" class="empty">当前 Resolve 项目没有时间线。</td></tr>'}</tbody>
      </table></div>
    </section>
    ${state.asrBatchErrors.length ? `<section class="panel asr-batch-errors" role="alert"><h3>时间线提交失败</h3>${state.asrBatchErrors.map(item => `<p><b>${escapeHtml(item.timelineName)}</b><span>${escapeHtml(item.message)}</span></p>`).join('')}</section>` : ''}
    <section class="panel asr-delivery-card">
      <div><h2>字幕设置</h2><p>按识别语言自动设置字幕长度，可按需要调整。</p></div>
      <label>单条字幕字符上限<input id="asr-maximum" type="number" min="2" max="30" value="${escapeHtml(state.asrMaximum)}" placeholder="自动（${asrDefaultMaximum(state.asrLanguage)}）" ${busy ? 'disabled' : ''}></label>
      <label class="asr-subtitle-preset-field">字幕预设<select id="asr-subtitle-preset" ${busy ? 'disabled' : ''}><option value="">沿用当前轨道样式</option>${savedPreset}${presetOptions}</select></label>
      <div class="asr-subtitle-preset-tools"><button class="ui-button" type="button" data-action="asr-subtitle-presets-refresh" ${busy || state.subtitlePresetsStatus === 'loading' ? 'disabled' : ''}>${icon('refresh-cw')}读取预设</button><small role="status">${escapeHtml(state.subtitlePresetsStatus === 'loading' ? '正在读取…' : state.subtitlePresetsError || (state.subtitlePresets.length ? `已读取 ${state.subtitlePresets.length} 个预设` : ''))}</small></div>
      <label>音频输出目录<input id="asr-output-directory" value="${escapeHtml(state.asrOutputDirectory)}" placeholder="自动" readonly></label>
      <div class="asr-output-dir-actions">
        <button class="ui-button" type="button" data-action="asr-output-browse" ${busy ? 'disabled' : ''}>${icon('folder')}浏览</button>
        ${state.asrOutputDirectory ? `<button class="ui-button" type="button" data-action="asr-output-clear" ${busy ? 'disabled' : ''}>恢复默认</button>` : ''}
      </div>
    </section>
  </section>`);
}

async function submitAsrBatch() {
  if (state.asrSubmitting) return;
  if (autoSubtitleDeliveryRunning || subtitlePresetPromise) throw new Error('Resolve 正在写入字幕或读取预设，请稍后再试。');
  if (!service.token) throw new Error('请先登录本地服务。');
  if (!window.subtitleQc?.asrCurrentTimeline) throw new Error('请在 DaVinci Resolve 内打开插件后提交任务。');
  const selected = state.timelines.filter(item => state.asrSelection.has(item.index) && item.selectable !== false && !item.disabled);
  if (!selected.length) throw new Error('请至少选择一条时间线。');
  const language = state.asrLanguage;
  const maximum = state.asrMaximum === '' ? asrDefaultMaximum(language) : Number(state.asrMaximum);
  if (!Number.isInteger(maximum) || maximum < 2 || maximum > 30) throw new Error('字幕字符上限须为 2 到 30 的整数。');
  const subtitlePreset = state.subtitlePreset;
  const outputDir = state.asrOutputDirectory.trim() || undefined;
  const total = selected.length;
  let succeeded = 0;
  state.asrSubmitting = true;
  state.asrCancelRequested = false;
  state.asrBatchErrors = [];

  try {
    for (const [done, timeline] of selected.entries()) {
      if (state.asrCancelRequested) break;
      state.asrSubmitProgress = { done, total, message: `正在导出「${timeline.name}」的音频并提交…` };
      render();
      try {
        const target = { timelineIndex: timeline.index, timelineName: timeline.name, timelineUniqueId: timeline.uniqueId || '' };
        const result = await window.subtitleQc.asrCurrentTimeline({
          ...target, url: service.url, token: service.token, maximum, language, outputDir,
        });
        if (!result?.job_id) throw new Error('服务没有返回任务编号。');
        registerBackgroundTask(result.job_id, {
          ...target, kind: 'asr', autoImport: true, language, subtitlePreset,
          applied: false, importing: false, deliveryError: '',
        });
        succeeded++;
      } catch (error) {
        const message = error.message || String(error);
        if (state.asrCancelRequested || message.includes('已取消')) {
          state.asrCancelRequested = true;
          break;
        }
        state.asrBatchErrors.push({ timelineName: timeline.name, message });
      }
    }
  } finally {
    const cancelled = state.asrCancelRequested;
    state.asrSubmitting = false;
    state.asrCancelRequested = false;
    state.asrSubmitProgress = {
      done: succeeded + state.asrBatchErrors.length, total,
      message: cancelled ? `已停止继续提交，${succeeded} 条已提交任务可在任务中心查看。` : `已提交 ${succeeded} / ${total} 条识别任务。`,
    };
    render();
  }

  if (succeeded) {
    void taskMonitor.refresh().catch(() => {});
    if (succeeded === total && state.route === '/asr') location.hash = '#/task-center';
  }
}

document.addEventListener('input', event => {
  if (event.target.id === 'asr-maximum') state.asrMaximum = event.target.value;
});

document.addEventListener('change', event => {
  const node = event.target;
  if (node.id === 'asr-language' && ASR_LANGUAGES.has(node.value)) {
    state.asrLanguage = node.value;
    localStorage.setItem('duanju.asrLanguage', node.value);
    const maximum = document.getElementById('asr-maximum');
    if (maximum) maximum.placeholder = `自动（${asrDefaultMaximum(node.value)}）`;
  }
  if (node.id === 'asr-subtitle-preset') {
    state.subtitlePreset = node.value;
    localStorage.setItem('duanju.subtitlePreset', node.value);
  }
});

document.addEventListener('click', async event => {
  const action = event.target.closest('[data-action]')?.dataset.action;
  if (!['asr-batch-submit', 'asr-batch-cancel', 'asr-subtitle-presets-refresh'].includes(action)) return;
  event.preventDefault();
  event.stopImmediatePropagation();
  try {
    if (action === 'asr-subtitle-presets-refresh') {
      if (state.asrSubmitting || autoSubtitleDeliveryRunning) throw new Error('Resolve 正在处理字幕任务，请稍后读取预设。');
      const reading = loadSubtitlePresets({ force: true });
      render();
      await reading;
      render();
    } else if (action === 'asr-batch-cancel') {
      if (!state.asrSubmitting || state.asrCancelRequested) return;
      state.asrCancelRequested = true;
      state.asrSubmitProgress.message = '正在停止提交…';
      render();
      await window.subtitleQc?.cancelOperation?.();
    } else {
      await submitAsrBatch();
    }
  } catch (error) {
    toast(error.message || String(error), true);
  }
}, true);

// One router, one hydration request.  Earlier iterations added independent
// listeners while features were introduced; each switch could consequently
// load the same Resolve data three or four times and repaint between results.
const routeController = {
  sequence: 0,
  timelinePromise: null,
  timelineLoadedAt: 0,
};
const rawLoadTimelines = loadTimelines;
loadTimelines = async function loadTimelinesCached({ force = false } = {}) {
  const now = Date.now();
  if (!force && state.timelines.length && now - routeController.timelineLoadedAt < 15000) return state.timelines;
  if (routeController.timelinePromise) return routeController.timelinePromise;
  routeController.timelinePromise = rawLoadTimelines()
    .then(() => {
      routeController.timelineLoadedAt = Date.now();
      return state.timelines;
    })
    .finally(() => { routeController.timelinePromise = null; });
  return routeController.timelinePromise;
};


const renderBeforeRouteController = render;
render = function renderResponsiveRoute() {
  renderBeforeRouteController();
  if (!state.routeLoading) return;
  const main = document.querySelector('.ref-main');
  if (main && !main.querySelector('.route-loading-indicator')) {
    main.insertAdjacentHTML('afterbegin', '<div class="route-loading-indicator" role="status">正在加载页面数据…</div>');
  }
};


async function hydrateCurrentRoute(route, sequence) {
  const needsTimelines = new Set(['/project-init', '/batch-process', '/subtitle-qc', '/subtitle-export', '/picture-qc', '/black-frame', '/voice-separation', '/asr']);
  try {
    if (needsTimelines.has(route)) await loadTimelines();
    if (sequence !== routeController.sequence) return;
    if (route === '/project-init') await loadProjectInitPreflight();
    if (route === '/script-manager' && service.token) await loadScripts();
    if (route === '/voice-clone') await loadVoiceCloneData();
    if (route === '/task-center') await taskMonitor.refresh({ rerender: false });
    if (sequence !== routeController.sequence) return;
  } catch (error) {
    if (sequence !== routeController.sequence) return;
    if (window.subtitleQc) toast(error.message || String(error), true);
  } finally {
    if (sequence === routeController.sequence) {
      state.routeLoading = false;
      render();
    }
  }
}

function navigateResponsiveRoute(route = location.hash.slice(1) || '/home') {
  const sequence = ++routeController.sequence;
  state.route = route;
  state.routeLoading = true;
  render();
  void hydrateCurrentRoute(route, sequence);
}

window.addEventListener('hashchange', () => navigateResponsiveRoute());
queueMicrotask(() => {
  navigateResponsiveRoute(state.route);
  refreshServiceStatus().catch(() => {});
});


// Final desktop shell: the Electron window is frameless, so the renderer owns
// the compact title bar and the service card is kept intentionally lightweight.
layout = function julingLayout(content) {
  const subtitleRoutes = [{ path: '/asr', label: '自动上字幕' }, { path: '/subtitle-qc', label: '字幕质检' }, { path: '/subtitle-export', label: '字幕导出' }];
  const audioRoutes = [{ path: '/voice-clone', label: '音色克隆' }, { path: '/voice-separation', label: '人声分离' }];
  const qualityRoutes = [{ path: '/picture-qc', label: '画面质检' }];
  const connected = state.serviceStatus === 'online';
  const serviceLabel = connected ? '服务已连接' : state.serviceStatus === 'pending' ? '正在检查服务' : '服务未连接';
  const accountLabel = service.user ? `${service.user.username}${service.user.role === 'admin' ? ' · 管理员' : ''}` : connected ? '本地服务' : '连接本地服务';
  return `<div class="juling-window"><header class="app-titlebar" aria-label="剧灵窗口标题栏"><div class="app-titlebar-brand"><img src="${julingLogo}" alt=""><span>剧灵</span><small>DaVinci Resolve 工作流</small></div><div class="window-controls" role="group" aria-label="窗口控制"><button type="button" class="window-control" data-window-action="minimize" aria-label="最小化窗口" title="最小化">${icon('minus')}</button><button type="button" class="window-control" data-window-action="maximize" aria-label="最大化窗口" title="最大化或还原">${icon('maximize-2')}</button><button type="button" class="window-control close" data-window-action="close" aria-label="关闭窗口" title="关闭">${icon('x')}</button></div></header><div class="ref-app"><aside class="ref-sidebar"><div class="ref-brand"><img class="brand-mark" src="${julingLogo}" alt="剧灵"><div class="brand-copy"><b>剧灵</b><small>DaVinci Resolve 工作流</small></div></div><nav class="ref-nav">${navLink('/home', '首页', 'house', state.route === '/home')}${navLink('/project-init', '项目初始化', 'folder-plus', state.route === '/project-init')}${navLink('/batch-process', '批量处理', 'layers-3', state.route === '/batch-process')}<div class="nav-label">创作</div>${navGroup('字幕处理', 'captions', subtitleRoutes)}${navLink('/script-manager', '剧本管理', 'file-text', state.route === '/script-manager')}${navGroup('音频处理', 'volume-2', audioRoutes)}<div class="nav-label">质检</div>${navGroup('画面质检', 'scan-line', qualityRoutes)}${navLink('/task-center', '任务中心', 'list-checks', state.route === '/task-center')}</nav><button class="service-card" data-action="login" title="${escapeHtml(service.url)}"><span class="service-state ${connected ? 'connected' : state.serviceStatus}" title="${serviceLabel}"><i class="connection-dot"></i></span><span class="service-copy"><b>${escapeHtml(accountLabel)}</b><small>${escapeHtml(service.url)}</small></span><span class="service-settings" aria-hidden="true">${icon('settings-2')}</span></button><div class="ref-version"><span>剧灵 v1.0.0</span><span>Resolve 插件</span></div></aside><main class="ref-main" data-route="${escapeHtml(state.route)}">${content}</main></div></div>`;
};

document.addEventListener('click', async event => {
  const target = event.target.closest('[data-window-action]');
  if (!target) return;
  event.preventDefault();
  event.stopImmediatePropagation();
  const method = { minimize: 'windowMinimize', maximize: 'windowToggleMaximize', close: 'windowClose' }[target.dataset.windowAction];
  if (!method || !window.subtitleQc?.[method]) {
    toast('窗口控制仅在 DaVinci Resolve 插件中可用。');
    return;
  }
  try {
    const maximized = await window.subtitleQc[method]();
    if (target.dataset.windowAction === 'maximize') target.setAttribute('aria-label', maximized ? '还原窗口' : '最大化窗口');
  } catch (error) { toast(error.message || String(error), true); }
}, true);

const renderWithJulingChrome = render;
render = function renderJulingChrome() {
  const focusKey = document.activeElement?.dataset.selectionFocus;
  const previousRoute = document.querySelector('.ref-main')?.dataset.route;
  const scrollSelectors = ['.ref-main', '.ref-nav', '.timeline-list', '.table-scroll', '.asr-mapping-table-wrap'];
  const scrollPositions = scrollSelectors.map(selector => ({
    selector,
    positions: [...document.querySelectorAll(selector)].map(node => ({ top: node.scrollTop, left: node.scrollLeft })),
  }));
  renderWithJulingChrome();
  const sameRoute = previousRoute === document.querySelector('.ref-main')?.dataset.route;
  scrollPositions.forEach(({ selector, positions }) => {
    if (!sameRoute && selector !== '.ref-nav') return;
    document.querySelectorAll(selector).forEach((node, index) => {
      const position = positions[index];
      if (position) { node.scrollTop = position.top; node.scrollLeft = position.left; }
    });
  });
  selectionControls.sync(document, focusKey);
};
document.title = '剧灵';
render();
