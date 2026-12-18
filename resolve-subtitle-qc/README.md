# 达芬奇 Resolve「剧灵」工作流整合插件

扫描当前项目中全部时间线的全部原生字幕轨，默认找出忽略标点、空格、换行后超过 9 个字的字幕；画面质检检查一帧片段和轨道空素材，尾帧检查统计最后几秒所有视频轨均无素材覆盖的空画面。报告支持双击切换时间线并定位，并可导出 CSV。

## 安装（Windows / DaVinci Resolve Studio）

以管理员身份在仓库根目录执行：

```powershell
Set-ExecutionPolicy -Scope Process Bypass
& '.\resolve-subtitle-qc\install.ps1'
```

然后完全退出并重新启动 Resolve。在“工作区 > 工作流整合 > 剧灵”打开。

插件会安装到：`%PROGRAMDATA%\Blackmagic Design\DaVinci Resolve\Support\Workflow Integration Plugins\com.duanju.subtitleqc`。

连接本地服务时，默认地址为 `http://127.0.0.1:8863`。更新后重新打开插件，之前保存的本机 8000 地址会自动迁移到 8863；自定义远程服务地址仍可在登录窗口修改。

## UI 验证

六处时间线/素材列表共用表头全选控件，支持未选、半选、全选与执行时禁用。刷新列表只保留仍有效的选择，新增项保持未选。所有勾选图标使用单一 SVG，不再混用文字勾和伪元素边框。

在 `resolve-subtitle-qc/design` 目录执行：

```powershell
npm.cmd run build
npm.cmd run test:ui
```

浏览器验证使用模拟 Resolve 桥接和模拟服务请求，无需启动网站后端，也不会执行实际渲染或 GPU 模型。截图和验证结果保存在 `design/artifacts/visual/ui-refinement/`，覆盖六处选择列表、执行时锁定、11 个页面、最小/默认窗口及 100%/125%/150% 显示缩放。

## 使用

1. 打开需要检查的时间线。
2. 在插件中设置上限（默认 9）及是否忽略标点。
3. 点击“开始检测”。
4. 双击违规行跳转到相应字幕；需要留档时点击“导出 CSV”。

长项目扫描时会显示实时进度，也可点击“取消”；取消后的报告会标记为部分扫描。

后续迁移到网站的边界设计见 [ARCHITECTURE.md](ARCHITECTURE.md)。

## 限制

- Resolve Workflow Integration 只支持 Windows/macOS 的 Resolve Studio；免费版和 Linux 不支持。
- 检测对象是 Resolve 原生 `subtitle` 字幕轨，不包含视频轨中的 Text+/Fusion 花字字幕。
