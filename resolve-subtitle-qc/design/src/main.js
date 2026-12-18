import {
  Aperture, AudioLines, AudioWaveform, BadgeCheck,
  Captions, CaseSensitive, Circle, CircleAlert, CircleCheck, CloudDownload,
  Download, FolderPlus, House, Layers3, ListTodo, Play, Rocket, RotateCw,
  ScanLine, Search, Settings, ShieldCheck, Star, Subtitles, Type,
  createIcons
} from 'lucide';
import './overrides.css';
import { readServiceUrl } from './service-url.mjs';

const routes={
 '/home':home,'/project-init':init,'/subtitle-qc':subtitle,'/black-frame':black,'/task-center':tasks,
'/batch-process':batch,'/script-manager':scripts,'/asr':asr,'/voice-clone':voiceClone,
 '/batch-process':batch,'/script-manager':scripts,'/asr':asr,'/voice-clone':voiceCloneRef,
 '/voice-separation':voiceSeparation,'/picture-qc':pictureQc,
 '/tail-frame':tailDetect,'/task-detail':taskDetail
};
const icon=(x,c='')=>{
  const names={
    'CC':'captions','!':'circle-alert','Aa':'case-sensitive',
    '⌂':'house','▣':'folder-plus','▤':'subtitles','▧':'audio-lines','▰':'layers-3',
    '▥':'audio-waveform','⊞':'scan-line','☷':'list-todo','⚙':'settings','✓':'circle-check',
    '♢':'shield-check','◴':'rotate-cw','♙':'cloud-download','T':'type','◉':'badge-check',
    '▷':'play','☆':'star','♧':'rocket','⇩':'download','⌕':'search','✦':'aperture'
  };
  return `<span class="ico ${c}"><i data-lucide="${names[x]||'circle'}"></i></span>`;
};
const panel=(content,cls='')=>`<section class="panel ${cls}">${content}</section>`;
const stat=(i,n,l,t,c='purple')=>`<div class="stat ${c}">${icon(i)}<div><small>${l}</small><strong>${n}</strong><em>${t}</em></div></div>`;
function nav(){let path=location.pathname;return `<aside class="sidebar"><div class="brand">${icon('✦','brand-icon')}<div><strong>ShortDrama QC</strong><small>DaVinci Resolve 插件</small></div></div><nav>${navitem('⌂','首页','/home',path)}${navitem('▣','项目初始化','/project-init',path)}<div class="navgroup">${navitem('▤','字幕处理','#',path,'down')}<a>ASR 识别字幕</a>${navitem('字幕质检','字幕质检','/subtitle-qc',path)}<a>字幕导出</a></div><div class="navgroup">${navitem('▧','音频处理','#',path,'down')}<a>音色克隆</a><a>文本转语音</a><a>人声分离</a></div><div class="navgroup">${navitem('⊞','画面质检','#',path,'down')}${navitem('','黑帧检测','/black-frame',path)}<a>尾帧检测</a></div>${navitem('☷','任务中心','/task-center',path)}${navitem('⚙','设置中心','#',path)} </nav><div class="account"><div class="avatar">小高</div><div><b>剪辑师-小高</b><small>本地账户</small></div></div><footer>v1.0.0　　　 v1.0.0</footer></aside>`}
function navitem(i,t,p,path,extra=''){return `<a href="${p==='#'?'#':p}" class="navitem ${path===p?'active':''}">${i?icon(i,'nav-icon'):''}${t}${extra==='badge'?'<b>12</b>':extra==='down'?'<i>⌄</i>':''}</a>`}
function shell(title,sub,body,right=''){
  const actions=title==='黑帧检测' ? `<div class="page-actions"><button>${icon('⚙','nav-icon')}检测设置</button><button>${icon('▣','nav-icon')}导入项目</button><button class="primary">${icon('▷','nav-icon')}开始检测</button></div>` : title==='字幕质检' ? `<div class="page-actions"><button>${icon('◴','nav-icon')}刷新数据</button></div>` : title==='任务中心' ? `<label class="search task-search">${icon('⌕','nav-icon')}搜索任务名称或项目… <kbd>⌘ K</kbd></label>` : '';
  return `<div class="app">${nav()}<main><header><div></div><div class="connection"><b></b>本地服务已连接　　⚙　　×</div></header><div class="workspace"><div class="stage">${panel(`<div class="pagehead"><div><h1>${title}</h1><p>${sub}</p></div>${actions}<div class="wave"></div></div>${body}`,'page')}</div>${right}</div></main></div>`
}
const cards=[['▧','项目初始化','创建项目模板，统一参数配置','purple'],['▰','批量处理','批量导入素材，一键应用流程','green'],['▤','剧本管理','编写与管理剧本内容','blue'],['CC','ASR 识别字幕','智能语音识别生成字幕','blue'],['▥','音色克隆','克隆音色，复刻专属声线','cyan'],['▥','人声分离','分离人声与背景音轨','purple'],['CC','字幕质检','智能检查字幕问题','purple'],['▥','黑帧检测','检测中间黑帧片段','red'],['▣','尾帧检测','检测尾部多余画面','green'],['▤','导出报告','生成质检报告与数据','blue'],['✓','任务中心','查看与管理所有任务','cyan']];
const featureRoute = (label) => ({ '项目初始化':'/project-init', '批量处理':'/batch-process', '剧本管理':'/script-manager', 'ASR 识别字幕':'/asr', '音色克隆':'/voice-clone', '人声分离':'/voice-separation', '字幕质检':'/subtitle-qc', '黑帧检测':'/black-frame', '尾帧检测':'/tail-frame',  '任务中心':'/task-center' })[label] || '/home';
function feature(x){return `<a class="feature" href="${featureRoute(x[1])}">${icon(x[0],x[3])}<div><b>${x[1]}</b><small>${x[2]}</small></div></a>`}
function home(){let groups=[['准备',cards.slice(0,2)],['创作',cards.slice(2,6)],['质检',cards.slice(6,10)],['交付',cards.slice(10)]];let body=`<div class="home-top"><div><h1>功能工作台</h1><p>选择一项能力开始处理</p></div></div><div class="feature-groups">${groups.map(g=>`<div class="fg"><h3>${g[0]}</h3><div class="features ${g[1].length===2?'two':''}">${g[1].map(feature).join('')}</div></div>`).join('')}</div>`;
let taskMeta=[['72%',72,'处理中','purple'],['45%',45,'处理中','purple'],['90%',90,'接近完成','green'],['等待中...',0,'排队中','orange'],['100%',100,'已完成','purple']];
let right=`<aside class="right tasks"><h3>最近任务 <small>查看全部</small></h3>${['字幕质检任务','黑帧检测任务','尾帧检测任务','导出报告任务'].map((x,i)=>`<div class="task">${icon(i===1?'▥':'CC',i===1?'red':i===2?'green':'purple')}<div><b>${x}</b><small>《闪婚总裁太难追》第${12-i}集</small><span>${taskMeta[i][0]} <i style="width:${taskMeta[i][1]}%"></i><em class="${taskMeta[i][3]}">${taskMeta[i][2]}</em></span></div></div>`).join('')}<button>打开任务中心　›</button></aside>`;return shell('','',body,right)}
function init(){let body=`<div class="steps"><b>1<br/><small>基础设置</small></b><span>2<br/><small>目录结构</small></span><span>3<br/><small>验证预览</small></span><span>4<br/><small>创建完成</small></span></div>${panel(`<h3>◉　项目配置</h3><div class="form"><label>项目名称 <i>*</i><input value="短剧_情感逆袭_第12集"/></label><label>画面方向 <div class="options"><button class="on">▣　横屏 16:9</button><button>▯　竖屏 9:16</button><button>▢　方屏 1:1</button></div></label><label>分辨率 <div class="twocol"><input value="1920 × 1080（FHD）"/><input value="比例　16:9"/></div></label><label>帧率<input value="25 fps（推荐）"/></label><label>命名规则<input value="短剧_{剧名}_EP{集数}_{镜头号}_{版本}"/></label><label>素材目录 <i>*</i><input value="./examples/episode-12"/></label></div>`,'formpanel')}<div class="threecards">${['自动建轨','自动命名','统一交付规范'].map((x,i)=>panel(`${icon(i?'T':'▰',i===1?'blue':i===2?'green':'purple')}<h3>${x}</h3><p>根据模板自动创建时间线、轨道与素材箱结构，提升效率</p><b>●</b>`)).join('')}</div><div class="actions"><button>☆　保存为模板</button><span>将当前配置保存为模板，便于后续快速复用</span><button class="primary">♧　开始初始化</button></div>`;let right=`<aside class="right initright">${panel('<h2>识别预览</h2><div class="tree">📁 短剧_情感逆袭_第12集<br/>　⌄ 📁 01_Project（工程文件）<br/>　　└　▧ 短剧_情感逆袭_EP12_v001.prpx<br/>　⌄ 📁 02_Media（素材存放）<br/>　　　📁 Video（视频）<br/>　　　📁 Audio（音频）<br/>　　　📁 Image（图片）</div>')}${panel('<h2>创建结果预估</h2><p>将创建文件夹　　8 个</p><p>将创建文件　　　15 个</p><p>预计占用空间　　~ 0.8 MB</p><strong class="success">● 配置验证通过，可安全创建</strong>')}</aside>`;return shell('项目初始化','快速创建标准化项目结构，统一命名规范与交付标准',body,right)}
function table(rows=5){return `<table><thead><tr><th>项目 / 集名称</th><th>语言</th><th>时长</th><th>字幕数</th><th>问题数</th><th>状态</th><th>操作</th></tr></thead><tbody>${Array.from({length:rows},(_,i)=>`<tr><td>都市逆袭：第一季</td><td>中文</td><td>00:28:56</td><td>2,356</td><td class="danger">${68-i*9}</td><td><mark class="ok">完成</mark></td><td>查看结果　⋮</td></tr>`).join('')}</tbody></table>`}
function subtitle(){let body=`<div class="stats">${stat('▧','128','已扫描项目','较昨日 +18','blue')}${stat('!','362','字幕问题数','较昨日 +42','purple')}${stat('Aa','127','超字数问题','占比 35.1%','orange')}${stat('▤','84','重复词问题','占比 23.2%','blue')}</div><div class="split"><div>${panel('<h3>项目 / 集列表</h3>'+table())}${panel('<h3>问题列表（共 362 条）</h3>'+table())}</div>${panel('<h3>问题类型分布</h3><div class="donut">362<small>总问题数</small></div><ul class="legend"><li>超字数问题　127 (35.1%)</li><li>重复词问题　84 (23.2%)</li><li>标点问题　63 (17.4%)</li></ul>','chart')}</div>`;let right=detail('当前问题详情','超字数问题','我觉得这件事情非常的不合理，完全不符合实际情况，而且影响也很大。');return shell('字幕质检','智能检测字幕质量问题，保障字幕准确性与规范性',body,right)}
function black(){let body=`<div class="stats">${stat('▧','128','已检测片段','个片段','purple')}${stat('▧','16','黑帧问题','个片段','red')}${stat('▧','8','中间空白段','个片段','orange')}${stat('♢','中等','风险等级','建议处理','orange')}</div><div class="blackgrid">${panel('<h3>已选择项目</h3><div class="thumb"></div><b>短剧_第12集_成片_v2.mov</b><p>分辨率　1920 × 1080</p><p>帧率　　25.00 fps</p><p>时长　　00:22:48:12</p><button>更换项目</button>')}${panel('<h3>问题时间轴概览</h3><div class="timelinebar"></div><h3>问题分布统计</h3><p>黑帧问题　 <progress value="40" max="100"></progress>　16 个（00:01:36:07）</p><p>中间空白段　<progress value="25" max="100"></progress>　8 个（00:00:52:13）</p><p>正常内容　　<progress value="70" max="100"></progress>　104 个</p>')}${panel('<h3>问题预览</h3><div class="video">▷</div><p>时间码　00:07:32:15 － 00:07:36:03</p><p>风险等级　🟠 🟠 🟠 ○ ○</p>')}</div>${panel('<h3>问题列表（共 24 项）</h3>'+table(),'wide')}`;return shell('黑帧检测','检测视频中的黑屏片段，识别拍摄或剪辑过程中的黑场内容',body)}
function tasks(){let body=`<div class="stats">${stat('CC','3','运行中任务','较昨日 +1','purple')}${stat('◴','18','今日完成','较昨日 +6','blue')}${stat('▰','5','待处理','较昨日 −2','orange')}${stat('♙','8','可下载结果','占用 2.31 GB','green')}</div><div class="tabs"><b>全部任务　28</b><span>字幕质检　9</span><span>画面质检　8</span><span>音频处理　11</span></div>${panel(`<table><thead><tr><th>任务名称</th><th>所属项目</th><th>进度</th><th>状态</th><th>操作</th></tr></thead><tbody>${Array.from({length:8},(_,i)=>`<tr><td>${icon('CC','purple')} EP${12-i}_字幕质检_第${i+1}次</td><td>《命悬悬疑之夜曲》第12集</td><td>${i?100:72}%　<progress value="${i?100:72}" max="100"></progress></td><td><mark class="${i?'ok':'run'}">${i?'已完成':'运行中'}</mark></td><td>⇩　▢　•••</td></tr>`).join('')}</tbody></table>`) }<div class="actions taskactions"><button>⟳　刷新</button><button class="primary">⇩　下载全部结果（2.31 GB）</button><button>♜　清理已完成</button></div>`;return shell('任务中心','查看与管理所有处理任务，跟踪进度并下载结果',body,detail('任务详情','EP12_字幕质检_第1次','任务已创建<br/>资源准备完成<br/><b>处理中（72%）</b><br/>结果生成<br/>任务完成'))}
function detail(title,type,text){return `<aside class="right detail">${panel(`<h3>${title}</h3><div class="detailcard">${icon('CC','purple')}<b>${type}</b><mark class="run">运行中</mark><p>任务 ID：task_20250524_0001</p></div>`)}${panel(`<h3>任务时间线</h3><div class="vertical">${text}</div>`)}${panel('<h3>输出文件（2）</h3><p>▧ EP12_字幕质检报告.html　⇩</p><p>▧ EP12_字幕问题清单.xlsx　⇩</p>')}</aside>`}
function operation(title,subtitle,kind,accent='purple'){
 const rows=['短剧_情感逆袭_第12集','都市逆袭_第08集','悬疑追踪_第15集','命运交响_第06集','长公主的复仇'];
 const body=`<div class="stats">${stat(kind,'128','已处理项目','较昨日 +18',accent)}${stat('◴','24','今日完成','运行稳定','blue')}${stat('!','6','待处理任务','可立即执行','orange')}${stat('✓','92%','成功率','较昨日 +2%', 'green')}</div>${panel(`<div class="operation-toolbar"><label class="search">${icon('⌕','nav-icon')}搜索项目或任务 <kbd>⌘ K</kbd></label><button data-action="add">${icon('▣','nav-icon')}导入项目</button><button class="primary" data-action="start">${icon('▷','nav-icon')}开始处理</button></div><table><thead><tr><th>项目名称</th><th>处理类型</th><th>创建时间</th><th>进度</th><th>状态</th><th>操作</th></tr></thead><tbody>${rows.map((x,i)=>`<tr><td>${icon(kind,accent)} ${x}</td><td>${title}</td><td>2025-05-24 14:3${i}</td><td>${i===0?'72':'100'}%　<progress value="${i===0?'72':'100'}" max="100"></progress></td><td><mark class="${i===0?'run':'ok'}">${i===0?'处理中':'已完成'}</mark></td><td><button data-action="preview">查看　›</button></td></tr>`).join('')}</tbody></table><div class="table-footer">共 128 个项目　　‹　 <b>1</b>　2　3　…　13　›</div>`) }<div class="actions"><button data-action="refresh">⟳ 刷新</button><span>所有处理均使用稳定 mock 数据，可点击操作验证状态反馈。</span><button class="primary" data-action="start">${icon('▷','nav-icon')}批量开始</button></div>`;
 return shell(title,subtitle,body,detail('任务详情',title,'资源准备完成<br/><b>处理中（72%）</b><br/>正在生成结果<br/>结果已输出'));
}
function batch(){
 const timelines=[
  ['EP12_正片_版本最终版','短剧_情感逆袭_第12集','1920 × 1080','25 fps','00:22:48:12','2025-05-24 14:32:10',true],
  ['EP12_预告片_剪辑版','短剧_情感逆袭_第12集','1920 × 1080','25 fps','00:01:15:08','2025-05-24 14:30:02',true],
  ['EP11_正片_版本v3','短剧_情感逆袭_第11集','1920 × 1080','25 fps','00:21:37:04','2025-05-23 22:18:44',true],
  ['EP11_花絮_拍摄花絮','短剧_情感逆袭_第11集','1920 × 1080','25 fps','00:03:28:16','2025-05-23 20:55:12',false],
  ['EP10_正片_无水印版','短剧_情感逆袭_第10集','1920 × 1080','25 fps','00:20:19:17','2025-05-22 18:41:33',true],
  ['EP10_预告片_30s','短剧_情感逆袭_第10集','1920 × 1080','25 fps','00:00:30:00','2025-05-22 16:22:09',false],
  ['EP09_正片_最终版','短剧_情感逆袭_第09集','1920 × 1080','25 fps','00:19:45:08','2025-05-21 21:10:55',true],
  ['EP09_竖版_60s','短剧_情感逆袭_第09集','1080 × 1920','25 fps','00:01:00:00','2025-05-21 19:05:31',false]
 ];
 const rows=timelines.map((x,i)=>`<tr><td><input class="batch-check" type="checkbox" ${x[6]?'checked':''} aria-label="选择 ${x[0]}"></td><td>${icon('▰','batch-file')} ${x[0]}</td><td>${x[1]}</td><td>${x[2]}</td><td>${x[3]}</td><td>${x[4]}</td><td>${x[5]}</td><td><button class="more" aria-label="更多操作">⋮</button></td></tr>`).join('');
 const op=(ico,title,desc,out,color)=>`<article class="batch-operation ${color}"><div>${icon(ico,color)}<label class="switch"><input type="checkbox" checked aria-label="启用${title}"><i></i></label></div><h3>${title}</h3><p>${desc}</p><small>输出内容</small><b>${out}</b></article>`;
 const body=`<div class="batch-page"><div class="batch-steps"><div class="active"><b>1</b><span>选择时间线<small>选择要处理的时间线</small></span></div><div><b>2</b><span>选择操作<small>选择并配置处理操作</small></span></div><div><b>3</b><span>执行处理<small>预览并开始批量处理</small></span></div></div><div class="batch-layout"><section class="panel timeline-panel"><div class="panel-title"><h2>选择时间线</h2></div><div class="batch-toolbar"><label class="search">${icon('⌕','nav-icon')}搜索时间线名称或所属项目…</label><button>全部项目　⌄</button><button data-action="refresh">${icon('⟳','nav-icon')}刷新</button></div><div class="selection-line"><b>已选择 <em class="selection-count">5</em> 条时间线　<small>(共 8 条)</small></b><button data-action="clear-selection">清空选择</button></div><div class="batch-table"><table><thead><tr><th><input class="batch-check-all" type="checkbox" checked aria-label="全选"></th><th>时间线名称</th><th>所属项目</th><th>分辨率</th><th>帧率</th><th>时长</th><th>更新时间</th><th></th></tr></thead><tbody>${rows}</tbody></table></div><div class="batch-pager"><button>‹</button><b>1</b><button>›</button><span>10 条/页　⌄</span></div><div class="batch-bottom"><p>总时长　01:28:20:21　 总大小　46.72 GB</p><div><button>取消</button><button class="primary" data-action="next-step">下一步：选择操作</button></div></div></section><aside class="batch-side"><div class="batch-side-head"><h2>选择操作</h2><small>可选择多个操作</small></div>${op('✣','探测场景切点','智能分析画面内容，自动识别场景切换点，生成切点标记和列表。','切点列表、切点标记、预览缩略图','purple')}${op('♫','音频归一化','统一音频响度，提升整体听感，符合平台播放标准。','处理后音频、响度报告','green')}${op('▰','制作尾帧（2秒）','为每条时间线自动生成 2 秒静帧尾帧，确保视频结尾自然完整。','尾帧视频片段（2秒）','orange')}<div class="estimate"><h3>处理预估</h3><div><p>${icon('▰','blue')}<b>8</b><small>时间线数量</small></p><p>${icon('✣','cyan')}<b class="enabled-count">3</b><small>操作步骤</small></p><p>${icon('◷','purple')}<b>约 16 分钟</b><small>预计耗时</small></p></div><small>* 预估时间仅供参考</small></div></aside></div></div>`;
 return shell('批量处理','选择多个时间线并应用操作，一次性完成高效处理',body);
}
function scripts(){
 const items=['情感逆袭 第12集','命运交响 第08集','悬疑追踪 第05集','都市逆袭 第14集','长公主的复仇','暗夜回响 第03集'];
 const body=`<div class="script-page"><div class="script-tabs"><b>剧本列表</b><span>角色管理</span><label class="search">${icon('⌕','nav-icon')}搜索剧本、角色或关键词…</label></div><div class="script-layout"><section class="panel script-list"><div class="script-tools"><button class="primary" data-action="add">${icon('＋','nav-icon')}新建剧本</button><button>全部状态　⌄</button><button>最近更新　⌄</button></div><table><thead><tr><th><input type="checkbox" aria-label="全选剧本"></th><th>剧本名称</th><th>集数</th><th>字数</th><th>更新时间</th><th>状态</th><th>操作</th></tr></thead><tbody>${items.map((x,i)=>`<tr class="${i===0?'selected':''}"><td><input type="checkbox" ${i===0?'checked':''} aria-label="选择${x}"></td><td>${icon('▤',i===0?'purple':'blue')} ${x}${i===0?' <mark class="featured">精选</mark>':''}</td><td>${i+8} 集</td><td>${(24-i*2)+'.' + (i+2)} 万</td><td>2025-05-${24-i} 14:2${i}</td><td><mark class="${i===3?'run':'ok'}">${i===3?'草稿':'已完成'}</mark></td><td><button data-action="preview">查看　›</button></td></tr>`).join('')}</tbody></table><div class="table-footer">共 24 个剧本　　‹　 <b>1</b>　2　3　…　13　›</div></section><aside class="script-detail"><div class="panel script-cover"><div class="cover-art"></div><div><h3>情感逆袭 第12集 <span>★</span></h3><p>现代都市 · 情感 · 逆袭</p><p>创建于 2025-05-24</p><button data-action="preview">${icon('▷','nav-icon')}预览剧本</button></div></div><div class="panel"><h3>剧本摘要</h3><p class="script-copy">女主在遭遇背叛后重返人生转折点，以更清醒的方式夺回属于自己的一切。每一次选择，都将改写她与命运的关系。</p><div class="script-meta"><span><b>12</b>集数</span><span><b>2.4 万</b>字数</span><span><b>8</b>角色</span></div></div><div class="panel"><h3>主要角色</h3><div class="cast"><i>苏</i><p><b>苏晚</b><small>女主角 · 坚韧果敢</small></p><i>顾</i><p><b>顾承泽</b><small>男主角 · 冷静克制</small></p><i>林</i><p><b>林薇</b><small>反派 · 野心勃勃</small></p></div></div></aside></div><button class="script-cta" data-action="start">${icon('▷','nav-icon')}生成分镜脚本</button></div>`;
 return shell('剧本管理','集中管理项目剧本、角色与内容版本，快速进入创作流程',body);
}
function asr(){const log=(time,title,info,active=false)=>`<div class="asr-task ${active?'active':''}"><span>${active?'●':'○'}</span><div><b>${title}</b><small>${info}</small></div><em>${time}</em></div>`;const body=`<div class="asr-page"><div class="asr-steps"><b>1<br/><small>选择时间线</small></b><span>2<br/><small>识别设置</small></span><b class="active">3<br/><small>ASR 识别中</small></b><span>4<br/><small>字幕校验</small></span><span>5<br/><small>导入字幕</small></span></div><div class="asr-layout"><section class="panel asr-main"><h2>任务信息</h2><div class="asr-summary"><p>项目　<b>EP12_正片_版本最终版</b></p><p>语言　<b>中文普通话</b></p><p>模型　<b>Whisper Large v3</b></p></div><div class="asr-progress"><div class="progress-ring"><b>62%</b><small>识别中</small></div><p><b>正在识别音频内容</b><small>已处理 00:13:58 / 00:22:48</small><progress value="62" max="100"></progress><em>预计剩余 3 分 42 秒</em></p></div><div class="asr-log"><h3>实时日志</h3><p>正在加载音频轨道与语言模型…</p><p>已识别 1,328 个词，置信度 96.4%</p><p>正在进行断句与时间轴对齐…</p></div><div class="asr-actions"><button>取消任务</button><button class="primary" data-action="start">下一步：字幕校验</button></div></section><aside class="panel asr-side"><h3>任务日志 <small>查看全部</small></h3>${log('14:32:10','任务已创建','已选择 1 条时间线')}${log('14:32:16','音频预处理完成','采样率 48 kHz · 双声道')}${log('14:32:32','ASR 识别进行中','Whisper Large v3',true)}${log('等待中','字幕校验','将在识别完成后开始')}<div class="asr-tip">${icon('!','purple')}<p><b>识别提示</b><small>任务可在后台继续运行，关闭当前页面不会中断识别。</small></p></div></aside></div></div>`;return shell('ASR 识别字幕','智能语音识别生成时间轴字幕，支持批量任务与人工校验',body)}
function voiceClone(){const voices=['苏晚（女主）','顾承泽（男主）','林薇（反派）','旁白 · 温柔女声','管家 · 成熟男声'];const body=`<div class="voice-page"><div class="voice-top"><h2>我的音色库 <small>共 12 个音色</small></h2><button class="primary" data-action="add">+ 创建音色</button></div><div class="voice-layout"><section class="panel voice-list"><label class="search">搜索音色名称…</label>${voices.map((x,i)=>`<article class="voice-item ${i===0?'active':''}"><i>${x[0]}</i><p><b>${x}</b><small>${i===0?'高保真克隆 · 中文普通话':'已训练 · 可直接使用'}</small></p><span>●</span></article>`).join('')}<button class="voice-new" data-action="add">+ 创建新音色</button></section><section class="panel voice-editor"><h2>苏晚（女主）</h2><p>基于 3 段录音训练的高保真音色模型</p><div class="voice-wave">⌁⌁⌁⌁⌁⌁⌁⌁⌁⌁⌁⌁⌁⌁⌁</div><div class="voice-controls"><label>音色名称<input value="苏晚（女主）"></label><label>语言<select><option>中文普通话</option></select></label><label>适用场景<div class="chips"><b>对白</b><b>旁白</b><b>情绪表达</b></div></label></div><div class="voice-settings"><h3>克隆参数</h3><p>相似度　<input type="range" value="82"> <b>82%</b></p><p>稳定性　<input type="range" value="64"> <b>64%</b></p></div><div class="voice-actions"><button data-action="preview">试听</button><button>保存修改</button><button class="primary" data-action="start">应用到时间线</button></div></section><aside class="panel voice-history"><h3>最近生成 <small>查看全部</small></h3>${['EP12_第 03 场对白','EP11_情绪独白','EP10_片尾旁白'].map((x,i)=>`<div><p><b>${x}</b><small>00:0${i+2}:1${i} · 今天</small></p><button data-action="preview">▷</button></div>`).join('')}<div class="voice-note"><p><b>使用提示</b><small>请确认拥有训练素材及生成内容的授权。</small></p></div></aside></div></div>`;return shell('音色克隆','创建、训练并应用专属音色模型，让角色声音保持一致',body)}
function voiceSeparation(){const models=['HTDemucs FT','UVR-MDX-NET','HTDemucs 6s','MVR 全频带'];const body=`<div class="separation-page"><div class="sep-steps"><b>1<br/><small>选择文件</small></b><b class="active">2<br/><small>选择模型</small></b><span>3<br/><small>输出设置</small></span><span>4<br/><small>开始处理</small></span></div><div class="sep-layout"><section class="panel sep-source"><h2>源文件</h2><div class="audio-card"><p><b>EP12_正片_版本最终版.mov</b><small>00:22:48 · 48kHz · 立体声</small></p><button>更换</button></div><h3>音轨选择</h3><label class="track-choice"><input type="radio" checked name="track"> 主音轨（中文）</label><label class="track-choice"><input type="radio" name="track"> 背景音乐轨</label><div class="sep-summary"><p><b>22:48</b><small>音频时长</small></p><p><b>48k</b><small>采样率</small></p></div></section><section class="panel sep-models"><h2>选择分离模型</h2><p>不同模型适用于不同的音频内容与质量需求</p><div class="model-grid">${models.map((m,i)=>`<label class="model ${i===0?'chosen':''}"><input type="radio" name="model" ${i===0?'checked':''}><b>${m}</b><small>${i===0?'高质量人声与伴奏分离，推荐使用':'适合常规音乐与对白处理'}</small><em>${i===0?'推荐':'可用'}</em></label>`).join('')}</div><h3>输出轨道</h3><div class="output-checks"><label><input type="checkbox" checked> 人声（Vocals）</label><label><input type="checkbox" checked> 伴奏（Instrumental）</label><label><input type="checkbox"> 鼓点（Drums）</label><label><input type="checkbox"> 贝斯（Bass）</label></div></section><aside class="panel sep-estimate"><div class="progress-ring small"><b>78%</b><small>模型匹配度</small></div><h3>处理预估</h3><p><b>约 05:32</b><small>预计处理时间</small></p><p><b>2</b><small>输出音轨</small></p><p><b>WAV</b><small>输出格式</small></p></aside></div><div class="sep-actions"><button>取消</button><button>保存为预设</button><button class="primary" data-action="start">开始分离</button></div></div>`;return shell('人声分离','从视频或音频中分离人声与背景音轨，输出可编辑的音频素材',body)}
function visualWorkbench(title,sub,type){const isTail=type==='tail';const status=isTail?'尾帧状态':'质检状态';const rows=['EP12_正片_版本最终版','EP11_正片_版本v3','EP10_正片_无水印版','EP09_正片_最终版','EP08_竖版_发布版','EP07_正片_最终版'];const cards=isTail?[[28,'已检测','purple'],[20,'正常片段','green'],[8,'异常片段','orange'],[4,'高风险','red']]:[[12,'清晰度问题','green'],[8,'曝光异常','orange'],[4,'色彩偏差','purple'],[2,'严重风险','red']];const body=`<div class="visual-page"><div class="visual-stats">${cards.map(x=>`<div class="visual-stat ${x[2]}"><b>${x[0]}</b><small>${x[1]}</small></div>`).join('')}</div><div class="visual-layout"><section class="panel visual-table"><div class="visual-toolbar"><label class="search">搜索时间线或项目名称…</label><button>全部状态　⌄</button><button data-action="refresh">刷新</button></div><table><thead><tr><th>时间线名称</th><th>所属项目</th><th>${status}</th><th>进度</th><th>更新时间</th><th>操作</th></tr></thead><tbody>${rows.map((x,i)=>`<tr class="${i===0?'selected':''}"><td>${x}</td><td>短剧_情感逆袭_第${12-i}集</td><td><mark class="${i===2?'run':'ok'}">${i===2?'需处理':i===3?'已完成':'正常'}</mark></td><td>${i===0?'72':'100'}% <progress value="${i===0?'72':'100'}" max="100"></progress></td><td>2025-05-${24-i} 14:2${i}</td><td><button data-action="preview">查看　›</button></td></tr>`).join('')}</tbody></table><div class="visual-footer">共 28 项　　‹　 <b>1</b>　2　3　…　›</div></section><aside class="panel visual-preview"><h3>预览窗口</h3><div class="video-preview"><span>▷</span><em>${isTail?'尾帧异常片段':'画面质量预览'}</em></div><div class="preview-time">00:13:22:08　/　00:22:48:12</div><div class="preview-info"><p><b>当前结果</b><small>${isTail?'检测到 2 秒黑场，建议自动裁剪':'画面亮度偏低，风险等级：中等'}</small></p><p><b>处理建议</b><small>${isTail?'保留安全帧并删除结尾空白，避免播放突兀':'可启用自动校正以统一画面曝光与色彩'}</small></p></div><button class="primary" data-action="start">${isTail?'开始处理尾帧':'开始画面质检'}</button></aside></div><div class="visual-actions"><button data-action="refresh">刷新列表</button><span>所有结果均可在任务中心继续查看、下载或重新处理。</span><button class="primary" data-action="start">批量开始处理</button></div></div>`;return shell(title,sub,body)}
function pictureQc(){return visualWorkbench('画面质检','检测画面质量、清晰度与异常风险，保障最终交付画面稳定','quality')}
function tailDetect(){return visualWorkbench('尾帧检测','检测并处理尾部多余画面与异常片段，确保成片自然收尾','tail')}
function taskDetail(){const cols=['任务概览','执行日志','处理步骤','输出文件','质量检查'];const body=`<div class="task-detail-page"><div class="task-detail-head"><div><h2>EP12_字幕质检_第 1 次</h2><p>任务 ID：task_20250524_0001　 ·　创建于 2025-05-24 14:32</p></div><mark class="run">运行中 · 72%</mark></div><div class="task-columns">${cols.map((x,i)=>`<section class="panel task-column"><h3>${x}</h3>${i===0?'<div class="task-big-progress"><b>72%</b><progress value="72" max="100"></progress><small>预计剩余 01:28</small></div><p><b>输入</b><small>EP12_正片_版本最终版</small></p><p><b>处理类型</b><small>字幕质检 · 标准模式</small></p>':i===1?'<p>14:32:10　任务创建成功</p><p>14:32:16　资源准备完成</p><p>14:32:32　开始分析字幕</p><p class="active">14:34:04　正在生成质检报告</p>':i===2?'<p>✓ 加载时间线</p><p>✓ 提取字幕轨道</p><p>✓ 规则匹配分析</p><p>◌ 生成报告与建议</p>':i===3?'<p>⌛ 字幕质检报告.html</p><p>⌛ 字幕问题清单.xlsx</p><p>⌛ 修复建议.json</p>':'<p><b>已识别 362 项问题</b></p><p>超字数 127 项</p><p>重复词 84 项</p><p>标点问题 63 项</p>'}</section>`).join('')}</div><div class="task-detail-actions"><button>取消任务</button><button data-action="refresh">刷新状态</button><button class="primary" data-action="preview">查看实时预览</button></div></div>`;return shell('任务详情','查看任务进度、日志、输出文件和处理结果',body)}
const activeRoute = location.protocol === 'file:' && location.hash.startsWith('#/') ? location.hash.slice(1) : location.pathname;
document.getElementById('app').innerHTML=(routes[activeRoute]||routes['/home'])();
createIcons({
  icons: { Aperture, AudioLines, AudioWaveform, BadgeCheck, Captions, CaseSensitive, Circle, CircleAlert, CircleCheck, CloudDownload, Download, FolderPlus, House, Layers3, ListTodo, Play, Rocket, RotateCw, ScanLine, Search, Settings, ShieldCheck, Star, Subtitles, Type },
  attrs: { 'stroke-width': 1.8, 'aria-hidden': 'true' }
});
// Keep voice creation in the library panel, so the page header stays focused
// on the selected script and profile instead of duplicating the primary action.
document.querySelector('.voice-top [data-action="add"]')?.remove();
const materialDirectory = [...document.querySelectorAll('input')].find((input) => input.value.startsWith('D:Projects'));
if (materialDirectory) { materialDirectory.value = ''; materialDirectory.placeholder = '由当前 Resolve 项目决定'; }
document.addEventListener('click',(event)=>{
  if(event.target.closest('[data-action="clear-selection"]')) { document.querySelectorAll('.batch-check').forEach(x=>x.checked=false); updateBatchSelection(); return; }
});
function updateBatchSelection(){const selected=[...document.querySelectorAll('.batch-check:checked')].length; const count=document.querySelector('.selection-count'); if(count) count.textContent=selected; const all=document.querySelector('.batch-check-all'); if(all) all.checked=selected===document.querySelectorAll('.batch-check').length;}
document.addEventListener('change',(event)=>{
 if(event.target.matches('.batch-check')) updateBatchSelection();
 if(event.target.matches('.batch-check-all')) {document.querySelectorAll('.batch-check').forEach(x=>x.checked=event.target.checked); updateBatchSelection();}
 if(event.target.matches('.switch input')) {const count=document.querySelector('.enabled-count'); if(count) count.textContent=document.querySelectorAll('.switch input:checked').length;}
});
const routeByLabel={
  '项目初始化':'/project-init','ASR 识别字幕':'/asr','字幕质检':'/subtitle-qc','剧本管理':'/script-manager',
  '音色克隆':'/voice-clone','人声分离':'/voice-separation','黑帧检测':'/black-frame',
  '尾帧检测':'/tail-frame','任务中心':'/task-center'
};
document.querySelectorAll('nav a').forEach((link)=>{
  const route=routeByLabel[link.textContent.trim().replace('12','')];
  if(route && !link.getAttribute('href')) { link.href=route; }
});
document.querySelectorAll('nav a').forEach((link) => { if (link.textContent.trim() === '设置中心') link.remove(); });
document.querySelectorAll('.sep-actions button').forEach((button) => { if (button.textContent.includes('保存为预设')) button.remove(); });
document.querySelectorAll('.table-footer, .visual-footer').forEach((footer)=>{ footer.textContent = '等待真实数据'; });
const projectNav=document.querySelector('a[href="/project-init"]');
if(projectNav && !document.querySelector('a[href="/batch-process"]')) projectNav.insertAdjacentHTML('afterend',`<a href="/batch-process" class="navitem">${icon('▰','nav-icon')}批量处理</a>`);
const subtitleNav=document.querySelector('a[href="/subtitle-qc"]');
// Resolve renders this UI from file://. Hash routes keep local links inside the
// plugin rather than navigating to a non-existent filesystem path.
if (location.protocol === 'file:') {
  document.addEventListener('click', (event) => {
    const link = event.target.closest('a[href^="/"]');
    if (!link || event.defaultPrevented) return;
    event.preventDefault();
    location.hash = link.getAttribute('href');
  });
  window.addEventListener('hashchange', () => window.location.reload());
}
if(subtitleNav && !document.querySelector('a[href="/script-manager"]')) subtitleNav.insertAdjacentHTML('beforebegin',`<a href="/script-manager">剧本管理</a>`);

// Resolve production bridge.  The design above intentionally owns presentation;
// this layer owns data and side effects.  It never fabricates successful jobs.
const service = {
  url: readServiceUrl(localStorage),
  token: localStorage.getItem('duanju.token') || '',
};
const realApi = (path, options = {}) => {
  if (!window.subtitleQc?.api) throw new Error('当前页面未在 Resolve 插件中运行。');
  return window.subtitleQc.api({ url: service.url, token: service.token, path, ...options });
};
const escapeHtml = (value) => String(value ?? '').replace(/[&<>"']/g, (character) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[character]);
function realToast(message, failed = false) {
  const note = document.createElement('div'); note.className = 'toast'; note.textContent = message;
  if (failed) note.style.background = '#8d2f3b'; document.body.append(note); setTimeout(() => note.remove(), 3600);
}
async function requireSession() {
  if (service.token) return true;
  return new Promise((resolve) => {
    document.querySelector('#service-login-dialog')?.remove();
    const dialog = document.createElement('div'); dialog.id = 'service-login-dialog';
    dialog.innerHTML = `<div class="service-login-card"><h3>登录本地服务</h3><p>登录后可使用剧本、音色和后台任务。</p><label>服务地址<input id="login-url" value="${service.url}"></label><label>账号<input id="login-username" autocomplete="username"></label><label>密码<input id="login-password" type="password" autocomplete="current-password"></label><small id="login-error"></small><div><button id="login-cancel">取消</button><button class="primary" id="login-submit">登录</button></div></div>`;
    Object.assign(dialog.style, { position: 'fixed', inset: '0', zIndex: '1000', display: 'grid', placeItems: 'center', background: 'rgba(3,8,20,.72)' });
    document.body.append(dialog);
    dialog.querySelector('#login-cancel').onclick = () => { dialog.remove(); resolve(false); };
    dialog.querySelector('#login-submit').onclick = async () => { try {
      const url = dialog.querySelector('#login-url').value.replace(/\/$/, '');
      const result = await window.subtitleQc.api({ url, path: '/api/auth/login', method: 'POST', body: { username: dialog.querySelector('#login-username').value.trim(), password: dialog.querySelector('#login-password').value } });
      service.url = url; service.token = result.token; localStorage.setItem('duanju.apiUrl', url); localStorage.setItem('duanju.token', result.token); localStorage.setItem('duanju.user', JSON.stringify(result.user || {})); dialog.remove(); resolve(true);
    } catch (error) { dialog.querySelector('#login-error').textContent = error.message || '登录失败'; } };
  });
}
function selectedTimelineIndexes() { return [...document.querySelectorAll('.batch-check:checked')].map((node) => Number(node.value)); }
function renderTimelines(timelines) {
  const body = document.querySelector('.batch-table tbody'); if (!body) return;
  body.innerHTML = timelines.map((item) => `<tr><td><input class="batch-check" type="checkbox" value="${item.index}" aria-label="选择 ${item.name}"></td><td>${icon('▰','batch-file')} ${item.name}</td><td>Resolve 当前项目</td><td>—</td><td>${item.fps} fps</td><td>—</td><td>刚刚读取</td><td><button data-action="preview" data-timeline="${item.index}">查看　›</button></td></tr>`).join('') || '<tr><td colspan="8">当前项目没有时间线。</td></tr>';
  const count = document.querySelector('.selection-count'); if (count) count.textContent = '0';
  const summary = document.querySelector('.selection-line small'); if (summary) summary.textContent = `(共 ${timelines.length} 条)`;
}
async function loadRealTimelines() {
  if (!window.subtitleQc?.listTimelines) throw new Error('Resolve IPC 不可用。');
  const timelines = await window.subtitleQc.listTimelines(); renderTimelines(timelines); return timelines;
}
async function renderRealJobs() {
  if (!(await requireSession())) return;
  const data = await realApi('/api/qc/jobs'); const jobs = data.jobs || [];
  const table = document.querySelector('.taskactions')?.previousElementSibling?.querySelector('tbody');
  if (!table) return;
  table.innerHTML = jobs.map((job) => { const progress = Math.round((job.progress || 0) * 100); return `<tr><td>${icon('CC','purple')} ${escapeHtml(job.filename || job.job_id)}</td><td>${escapeHtml(job.type || '质检任务')}</td><td>${progress}%　<progress value="${progress}" max="100"></progress></td><td><mark class="${job.status === 'completed' ? 'ok' : 'run'}">${escapeHtml(job.status)}</mark></td><td><button data-job-id="${escapeHtml(job.job_id)}" data-action="preview">查看　›</button></td></tr>`; }).join('') || '<tr><td colspan="5">暂无后端任务。</td></tr>';
  const stats = document.querySelector('.stats');
  if (stats) {
    const active = jobs.filter((job) => !['completed', 'failed', 'cancelled'].includes(job.status)).length;
    const complete = jobs.filter((job) => job.status === 'completed').length;
    stats.innerHTML = `<p class="live-placeholder">真实任务：运行中 ${active} 个，已完成 ${complete} 个，共 ${jobs.length} 个。</p>`;
  }
}
async function runBatchFromDesign() {
  const selected = selectedTimelineIndexes(); if (!selected.length) throw new Error('请先选择至少一条时间线。');
  const enabled = [...document.querySelectorAll('.batch-operation input:checked')];
  const actions = enabled.map((node) => node.closest('.batch-operation')?.querySelector('h3')?.textContent).map((name) => name?.includes('场景') ? 'scene-cuts' : name?.includes('归一化') ? 'normalize' : 'tail-frame').filter(Boolean);
  if (!actions.length) throw new Error('请至少启用一个处理操作。');
  for (const action of actions) {
    const result = await window.subtitleQc.batchProcessTimelines(action, selected);
    const failures = result.results.filter((item) => !item.ok);
    if (failures.length) throw new Error(`${action} 完成，但 ${failures.length} 条时间线失败。`);
  }
  realToast(`已完成 ${selected.length} 条时间线的 ${actions.length} 项真实处理。`);
}
async function runAsrFromDesign() {
  if (!(await requireSession())) return;
  const result = await window.subtitleQc.asrCurrentTimeline({ url: service.url, token: service.token, maximum: 9 });
  const main = document.querySelector('.asr-main');
  if (main) main.innerHTML = '<h2>ASR 任务已提交</h2><p class="live-placeholder">时间线：' + escapeHtml(result.timelineName) + '；任务 ID：' + escapeHtml(result.job_id) + '。进度与下载结果请在任务中心刷新查看。</p><div class="asr-actions"><a class="primary" href="/task-center">打开任务中心</a></div>';
  realToast(`ASR 已提交：${result.timelineName}（任务 ${result.job_id}）。`);
}
async function runSubtitleScanFromDesign() {
  const timelines = await loadRealTimelines(); if (!timelines.length) throw new Error('当前项目没有时间线。');
  const report = await window.subtitleQc.scan({ maximum: 9, ignorePunctuation: true, timelineIndexes: timelines.map((item) => item.index) });
  const issueTable = document.querySelector('.split > div > .panel:nth-child(2) tbody');
  if (issueTable) issueTable.innerHTML = report.rows.map((row) => `<tr><td>${row.timeline}</td><td>${row.track || '字幕轨'}</td><td>${row.start} → ${row.end}</td><td>${row.count}</td><td>${row.text || ''}</td><td><button data-jump-timeline="${row.timelineIndex}" data-jump-frame="${row.frame}">定位</button></td></tr>`).join('') || '<tr><td colspan="6">未发现字幕字数问题。</td></tr>';
  const stats = document.querySelector('.stats'); if (stats) stats.innerHTML = '<p class="live-placeholder">本次真实字幕质检：已扫描 ' + timelines.length + ' 条时间线，发现 ' + report.rows.length + ' 项问题。</p>';
  realToast(`字幕质检完成：发现 ${report.rows.length} 项问题。`);
}
async function hydrateProductionRoute() {
  const status = document.querySelector('.connection'); if (status) { status.textContent = window.subtitleQc ? '● Resolve 已连接' : '● 浏览器预览模式'; }
  // The account chip is a real service-login control, not decorative profile text.
  const account = document.querySelector('.account');
  if (account) account.innerHTML = `<button id="service-login" type="button" style="display:flex;align-items:center;gap:10px;width:100%;padding:9px;background:transparent;border:0;color:inherit;text-align:left"><span class="avatar">${service.token ? '✓' : '登'}</span><span><b>${service.token ? '已连接本地服务' : '登录本地服务'}</b><small>${service.token ? '点击切换账号' : '点击登录后使用在线能力'}</small></span></button>`;
  // The home rail previously contained fabricated task cards.  Task data belongs
  // exclusively in the real task center, so remove the rail and reclaim its space.
  const recentTasks = document.querySelector('.right.tasks'); if (recentTasks) recentTasks.remove();
  const workspace = document.querySelector('.workspace'); if (workspace) workspace.style.display = 'block';
  // A page may render before its host query has completed.  Never leave demo
  // numbers visible in that interval: replace them with an explicit live-data state.
  document.querySelectorAll('span').forEach((node) => { if (node.textContent.includes('mock 数据')) node.textContent = '执行状态将以 Resolve 与本地服务的实际结果为准。'; });
  // Static visual scaffolding must never be mistaken for production data.
  document.querySelectorAll('.stats, .visual-stats').forEach((node) => {
    node.innerHTML = '<p class="live-placeholder">尚未加载真实统计。执行检测或刷新任务中心后显示实际结果。</p>';
  });
  // Strip every remaining design-time table/detail/history record before any
  // asynchronous source is queried.  A backend or Resolve call is the only
  // code path that may populate these regions afterwards.
  document.querySelectorAll('tbody').forEach((node) => {
    node.innerHTML = '<tr><td colspan="99">暂无真实数据。请连接本地服务或执行对应操作。</td></tr>';
  });
  document.querySelectorAll('.right.detail, .script-detail, .voice-history, .asr-side, .initright, .task-columns').forEach((node) => {
    node.innerHTML = '<p class="live-placeholder">暂无真实数据。</p>';
  });
  document.querySelectorAll('.chart, .blackgrid, .visual-preview').forEach((node) => {
    node.innerHTML = '<p class="live-placeholder">执行真实检测后显示结果预览。</p>';
  });
  document.querySelectorAll('.visual-table tbody, .blackgrid + .wide tbody').forEach((node) => {
    node.innerHTML = '<tr><td colspan="8">尚未执行真实检测。请点击“开始处理”或“开始检测”。</td></tr>';
  });
  if (['/picture-qc', '/tail-frame', '/black-frame'].includes(activeRoute)) {
    const stats = document.querySelector('.visual-stats, .stats');
    if (stats) stats.innerHTML = '<p>尚未执行检测。请选择操作后显示真实扫描结果。</p>';
  }
  if (activeRoute === '/batch-process') { try { await loadRealTimelines(); } catch (error) { realToast(error.message, true); } }
  if (['/picture-qc', '/tail-frame'].includes(activeRoute) && window.subtitleQc?.listTimelines) {
    try {
      const timelines = await window.subtitleQc.listTimelines(); const table = document.querySelector('.visual-table tbody');
      if (table) table.innerHTML = timelines.map((item) => `<tr><td>${item.name}</td><td>Resolve 当前项目</td><td><mark class="run">待执行</mark></td><td>—</td><td>刚刚读取</td><td><button data-timeline="${item.index}" data-action="preview">选择　›</button></td></tr>`).join('') || '<tr><td colspan="6">当前项目没有时间线。</td></tr>';
    } catch (error) { realToast(error.message, true); }
  }
  if (activeRoute === '/task-center') { try { await renderRealJobs(); } catch (error) { realToast(error.message, true); } }
  if (activeRoute === '/project-init') {
    document.querySelectorAll('.form input').forEach((input) => { if (!input.placeholder) input.placeholder = '请填写项目参数'; });
    const preview = document.querySelector('.initright'); if (preview) preview.innerHTML = '<p class="live-placeholder">将基于当前 Resolve 项目执行预检；不会使用示例目录或示例时间线。</p>';
  }
  if (activeRoute === '/asr') { const main = document.querySelector('.asr-main'); if (main) main.innerHTML = '<h2>准备 ASR 识别</h2><p class="live-placeholder">点击开始后会读取当前 Resolve 时间线并提交真实后端任务。</p><div class="asr-actions"><button class="primary" data-action="start">开始识别当前时间线</button></div>'; }
  if (activeRoute === '/task-detail') { const head = document.querySelector('.task-detail-head'); if (head) head.innerHTML = '<p class="live-placeholder">请选择任务中心中的真实任务查看详情。</p>'; }
}
document.addEventListener('click', async (event) => {
  if (!event.target.closest('#service-login')) return;
  event.preventDefault(); event.stopImmediatePropagation();
  try { service.token = ''; localStorage.removeItem('duanju.token'); const loggedIn = await requireSession(); if (loggedIn) { await hydrateProductionRoute(); realToast('本地服务登录成功。'); } }
  catch (error) { realToast(error.message || String(error), true); }
}, true);
function voiceCloneRef(){return shell('音色克隆','创建、训练并应用专属音色模型，让角色声音保持一致',`<div class="voice-page voice-reference"><div class="voice-top"><h2>我的音色库 <small>真实音色档案</small></h2><button class="primary" data-action="add">＋ 创建音色</button></div><div class="voice-layout"><section class="panel voice-list"><p>当前剧本</p><select id="voice-project-picker"><option>正在加载剧本…</option></select><div class="voice-items"><p>正在加载真实音色档案…</p></div><button class="voice-new" data-action="add">＋ 创建新音色</button></section><section class="panel voice-editor"><h2>选择一个音色</h2><p>从左侧选择音色后，可使用真实参考音频提交生成任务。</p></section><aside class="panel voice-history"><h3>生成结果</h3><p>暂无生成数据。</p></aside></div></div>`)}
document.addEventListener('click', async (event) => {
  const button = event.target.closest('[data-action]'); if (!button) return;
  const action = button.dataset.action;
  const realAction = (activeRoute === '/batch-process' && (action === 'start' || action === 'next-step' || action === 'refresh')) ||
    (activeRoute === '/asr' && action === 'start') ||
    (activeRoute === '/subtitle-qc' && (action === 'start' || action === 'refresh')) ||
    (activeRoute === '/task-center' && action === 'refresh');
  if (!realAction) return;
  event.preventDefault(); event.stopImmediatePropagation();
  try {
    if (activeRoute === '/batch-process') { if (action === 'refresh') await loadRealTimelines(); else await runBatchFromDesign(); }
    else if (activeRoute === '/asr') await runAsrFromDesign();
    else if (activeRoute === '/subtitle-qc') await runSubtitleScanFromDesign();
    else await renderRealJobs();
  } catch (error) { realToast(error.message || String(error), true); }
}, true);
hydrateProductionRoute();

async function pickTimeline(message) {
  const timelines = await window.subtitleQc.listTimelines();
  if (!timelines.length) throw new Error('当前 Resolve 项目没有时间线。');
  return new Promise((resolve) => {
    document.querySelector('#timeline-picker-dialog')?.remove();
    const dialog = document.createElement('div'); dialog.id = 'timeline-picker-dialog';
    dialog.innerHTML = `<div class="service-login-card"><h3>选择时间线</h3><p>${escapeHtml(message)}</p><label>时间线<select id="timeline-picker">${timelines.map((item) => `<option value="${item.index}">${escapeHtml(item.name)}（${item.fps || '未知帧率'} fps）</option>`).join('')}</select></label><div><button id="timeline-picker-cancel">取消</button><button class="primary" id="timeline-picker-submit">确认</button></div></div>`;
    Object.assign(dialog.style, { position: 'fixed', inset: '0', zIndex: '1000', display: 'grid', placeItems: 'center', background: 'rgba(3,8,20,.72)' });
    document.body.append(dialog);
    dialog.querySelector('#timeline-picker-cancel').onclick = () => { dialog.remove(); resolve(null); };
    dialog.querySelector('#timeline-picker-submit').onclick = () => { const index = Number(dialog.querySelector('#timeline-picker').value); dialog.remove(); resolve(index); };
  });
}
async function runProjectInitFromDesign() {
  const options = { orientation: 'landscape', fps: 25, conflictMode: 'stop', sceneCuts: false, normalize: false, tailFrame: false };
  const preflight = await window.subtitleQc.projectInitPreflight(options);
  if (!preflight.canRun) throw new Error((preflight.issues || ['项目预检不通过。']).join(' '));
  if (!window.confirm(`预检通过，将创建 ${preflight.episodes.filter((item) => item.eligible && !item.hasConflict).length} 条时间线。继续吗？`)) return;
  const result = await window.subtitleQc.projectInitRun(options);
  realToast(`初始化完成：创建 ${result.created.length} 条时间线。`);
}
async function loadScriptsFromDesign() {
  if (!(await requireSession())) return;
  const data = await realApi('/api/scripts'); const projects = data.projects || [];
  const body = document.querySelector('.script-list tbody'); if (!body) return;
  body.innerHTML = projects.map((project) => `<tr><td><input type="checkbox"></td><td>${icon('▤','purple')} ${project.title || project.name}</td><td>${project.episode_count || 0} 集</td><td>—</td><td>—</td><td><mark class="ok">已审核</mark></td><td><button data-project-id="${project.id}" data-action="preview">选择　›</button></td></tr>`).join('') || '<tr><td colspan="7">暂无已审核剧本。</td></tr>';
}
async function runVoiceFromDesign() {
  if (!(await requireSession())) return;
  const pageProfile = document.querySelector('[data-action="start"][data-profile-id]')?.dataset.profileId;
  const pageText = document.querySelector('#voice-real-text')?.value.trim();
  if (pageProfile && pageText) {
    if (pageText.length < 8) throw new Error('请至少输入 8 个字符的台词。');
    const task = await realApi('/api/voice-clone/generate', { method: 'POST', body: { profile_id: pageProfile, text: pageText } });
    realToast(`音色生成任务已提交：${task.job_id}`); return;
  }
  throw new Error('请先在音色列表选择一个真实音色，并在右侧输入台词后提交。');
}
async function loadVoiceProfilesFromDesign(projectId) {
  const list = document.querySelector('.voice-list'); const editor = document.querySelector('.voice-editor');
  const heading = document.querySelector('.voice-top h2');
  if (heading) heading.innerHTML = '我的音色库 <small>正在读取后端数据…</small>';
  if (list) list.innerHTML = '<p>正在读取真实剧本与音色档案…</p>';
  if (editor) editor.innerHTML = '<h2>正在加载</h2><p>不会显示示例音色。</p>';
  if (!(await requireSession())) return;
  const projects = (await realApi('/api/scripts')).projects || [];
  if (!projects.length) { if (list) list.innerHTML = '<p>后端没有已审核剧本。请先在网站创建并审核剧本。</p>'; return; }
  const selected = projectId || projects[0].id;
  const profiles = (await realApi(`/api/voice-clone/profiles?project_id=${encodeURIComponent(selected)}`)).profiles || [];
  if (heading) heading.innerHTML = `我的音色库 <small>共 ${profiles.length} 个真实音色</small>`;
  if (list) list.innerHTML = `<label>当前剧本<select id="voice-project-picker">${projects.map((item) => `<option value="${item.id}" ${String(item.id) === String(selected) ? 'selected' : ''}>${item.title || item.name}</option>`).join('')}</select></label>${profiles.length ? profiles.map((profile) => `<article class="voice-item" data-profile-id="${profile.id}"><i>${(profile.character_name || profile.name || '?')[0]}</i><p><b>${profile.character_name || profile.name}</b><small>${profile.reference_text ? '已配置参考文本' : '已配置参考音频'}</small></p><span>●</span></article>`).join('') : '<p>该剧本没有音色档案。请点击“创建音色”上传角色参考音频。</p>'}<button class="voice-new" data-action="add">+ 创建新音色</button>`;
  const profile = profiles[0];
  if (editor) editor.innerHTML = profile ? `<h2>${profile.character_name || profile.name}</h2><p>后端音色档案 #${profile.id}</p><div class="voice-wave">已接入真实参考音频</div><div class="voice-controls"><label>生成台词<textarea id="voice-real-text" placeholder="输入至少 8 个字符的台词"></textarea></label><label>引擎<select id="voice-real-engine"><option value="qwen3">Qwen3-TTS</option></select></label></div><div class="voice-actions"><button class="primary" data-action="start" data-profile-id="${profile.id}">提交真实生成任务</button></div>` : '<h2>暂无音色</h2><p>选择剧本并创建角色音色后，可在此提交真实生成任务。</p>';
}
async function runSeparationFromDesign() {
  if (!(await requireSession())) return;
  const timelineIndex = await pickTimeline('选择要进行人声分离的时间线编号'); if (timelineIndex === null) return;
  const task = await window.subtitleQc.submitVocalSeparation({ timelineIndex, url: service.url, token: service.token, model: 'htdemucs_ft', mode: 'full_split' });
  realToast(`人声分离任务已提交：${task.job_id}`);
}
async function runPictureFromDesign() {
  const timelineIndex = await pickTimeline('选择要检查一帧片段的时间线编号'); if (timelineIndex === null) return;
  const report = await window.subtitleQc.scanOneFrame({ timelineIndexes: [timelineIndex] });
  realToast(`画面质检完成：发现 ${report.rows.length} 个一帧片段。`);
}
async function runTailFromDesign() {
  const timelineIndex = await pickTimeline('选择要处理尾帧的时间线编号'); if (timelineIndex === null) return;
  const result = await window.subtitleQc.batchProcessTimelines('tail-frame', [timelineIndex]);
  const failure = result.results.find((item) => !item.ok); if (failure) throw new Error(failure.error || '尾帧处理失败。');
  realToast('已制作 2 秒尾帧。');
}
document.addEventListener('click', async (event) => {
  const button = event.target.closest('[data-action]'); if (!button) return;
  const action = button.dataset.action;
  const handled = (activeRoute === '/project-init' && action === 'start') ||
    (activeRoute === '/script-manager' && (action === 'refresh' || action === 'preview')) ||
    (activeRoute === '/voice-clone' && (action === 'start' || action === 'preview')) ||
    (activeRoute === '/voice-separation' && action === 'start') ||
    (activeRoute === '/picture-qc' && action === 'start') ||
    (activeRoute === '/tail-frame' && action === 'start');
  if (!handled) return;
  event.preventDefault(); event.stopImmediatePropagation();
  try {
    if (activeRoute === '/project-init') await runProjectInitFromDesign();
    else if (activeRoute === '/script-manager') await loadScriptsFromDesign();
    else if (activeRoute === '/voice-clone') await runVoiceFromDesign();
    else if (activeRoute === '/voice-separation') await runSeparationFromDesign();
    else if (activeRoute === '/picture-qc') await runPictureFromDesign();
    else await runTailFromDesign();
  } catch (error) { realToast(error.message || String(error), true); }
}, true);
if (activeRoute === '/script-manager') loadScriptsFromDesign().catch((error) => realToast(error.message, true));
if (activeRoute === '/voice-clone') loadVoiceProfilesFromDesign().catch((error) => realToast(error.message, true));
document.addEventListener('change', (event) => { if (event.target.id === 'voice-project-picker') loadVoiceProfilesFromDesign(event.target.value).catch((error) => realToast(error.message, true)); });
document.addEventListener('click', async (event) => {
  if (activeRoute !== '/voice-clone' || !event.target.closest('[data-action="add"]')) return;
  event.preventDefault(); event.stopImmediatePropagation();
  try {
    if (!(await requireSession())) return;
    const projects = (await realApi('/api/scripts')).projects || []; if (!projects.length) throw new Error('请先创建并审核剧本。');
    const dialog = document.createElement('div'); dialog.id = 'voice-create-dialog';
    dialog.innerHTML = '<div class="service-login-card"><h3>创建音色</h3><label>剧本<select id="voice-create-project">' + projects.map((p) => '<option value="' + p.id + '">' + escapeHtml(p.title || p.name) + '</option>').join('') + '</select></label><label>角色名称<input id="voice-create-name"></label><label>参考音频<input id="voice-create-file" type="file" accept="audio/*"></label><small id="voice-create-error"></small><div><button id="voice-create-cancel">取消</button><button class="primary" id="voice-create-submit">上传并创建</button></div></div>';
    Object.assign(dialog.style,{position:'fixed',inset:'0',zIndex:'1000',display:'grid',placeItems:'center',background:'rgba(3,8,20,.72)'}); document.body.append(dialog);
    dialog.querySelector('#voice-create-cancel').onclick=()=>dialog.remove(); dialog.querySelector('#voice-create-submit').onclick=async()=>{try{const file=dialog.querySelector('#voice-create-file').files[0], name=dialog.querySelector('#voice-create-name').value.trim(); if(!name||!file) throw new Error('请填写角色名称并选择参考音频。'); await window.subtitleQc.uploadVoiceProfile({url:service.url,token:service.token,projectId:dialog.querySelector('#voice-create-project').value,characterName:name,fileName:file.name,bytes:[...new Uint8Array(await file.arrayBuffer())]}); dialog.remove(); await loadVoiceProfilesFromDesign(); realToast('音色已创建。');}catch(error){dialog.querySelector('#voice-create-error').textContent=error.message||String(error);}};
  } catch (error) { realToast(error.message || String(error), true); }
}, true);

async function runBlackFrameFromDesign() {
  const timelines = await window.subtitleQc.listTimelines(); if (!timelines.length) throw new Error('当前项目没有时间线。');
  const report = await window.subtitleQc.scanEmptyFrames({ timelineIndexes: timelines.map((item) => item.index) });
  const table = document.querySelector('.wide tbody');
  if (table) table.innerHTML = report.rows.map((row) => `<tr><td>${row.timeline}</td><td>${row.track || '所有视频轨'}</td><td>${row.start}</td><td>${row.end}</td><td>${row.duration} 帧</td><td><button data-jump-timeline="${row.timelineIndex}" data-jump-frame="${row.startFrame}">定位</button></td></tr>`).join('') || '<tr><td colspan="6">未发现空画面风险。</td></tr>';
  realToast(`黑帧/空画面扫描完成：发现 ${report.rows.length} 段风险。`);
}
document.addEventListener('click', async (event) => {
  const blackStart = activeRoute === '/black-frame' && event.target.closest('.page-actions .primary');
  if (!blackStart) return;
  event.preventDefault(); event.stopImmediatePropagation();
  try { await runBlackFrameFromDesign(); }
  catch (error) { realToast(error.message || String(error), true); }
}, true);
