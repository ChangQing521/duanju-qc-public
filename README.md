<div align="center">
  <img src="resolve-subtitle-qc/com.duanju.subtitleqc/assets/juling-logo.png" width="104" alt="剧灵图标" />
  <h1>剧灵 · 短剧质检平台</h1>
  <p>在浏览器里批量校对字幕，在达芬奇时间线上定位问题镜头。</p>
  <p>
    <img src="https://img.shields.io/badge/Python-3.11%20%7C%203.12-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.11 或 3.12" />
    <img src="https://img.shields.io/badge/FastAPI-API-009688?style=flat-square&logo=fastapi&logoColor=white" alt="FastAPI" />
    <img src="https://img.shields.io/badge/Vue-3-42B883?style=flat-square&logo=vuedotjs&logoColor=white" alt="Vue 3" />
    <img src="https://img.shields.io/badge/SQLite-Local-003B57?style=flat-square&logo=sqlite&logoColor=white" alt="SQLite" />
    <img src="https://img.shields.io/badge/DaVinci%20Resolve-Studio-342D50?style=flat-square&logo=davinciresolve&logoColor=white" alt="DaVinci Resolve Studio" />
  </p>
</div>

<p align="center">
  <a href="docs/screenshots/web-subtitle-check.png"><img src="docs/screenshots/web-subtitle-check.png" alt="Web 工作台按集标记超长字幕和人名、地名等热词错误" width="100%"></a>
</p>

<p align="center">
  <a href="docs/screenshots/resolve-batch-asr.png"><img src="docs/screenshots/resolve-batch-asr.png" alt="在 Resolve 插件中为多条时间线配置批量字幕转写" width="49%"></a>
  <a href="docs/screenshots/resolve-picture-qc.png"><img src="docs/screenshots/resolve-picture-qc.png" alt="画面质检报告列出单帧片段及所在时间线" width="49%"></a>
</p>

<p align="center"><em>上图是批量字幕检查，下方是达芬奇插件的自动上字幕和画面质检界面。截图中的剧集、时间线和检查结果均为演示数据。</em></p>

## 项目简介

一部短剧有几十条时间线。逐集检查时，超长字幕、写错的角色名和片尾空画面都容易漏掉。剧灵把这些检查分成两步。先在 Web 工作台按集匹配剧本与字幕，复核错字和断句，再从 DaVinci Resolve Studio 插件的报告双击跳转到对应时间线，直接核对画面。

已有 SRT 文件时，可以直接做规则检查。只有成片时，可以先用本地语音模型生成带时间码的字幕。两种方式都可以按需开启 AI 校对。

## 核心功能

| 场景 | 操作与结果 |
| --- | --- |
| 语音转字幕 | 用 Qwen3-ASR 转写音视频，通过 Qwen3-ForcedAligner 对齐文字与音频，再按字数和语义断句，导出 SRT |
| 分集校对 | 拆分剧本，按集数匹配多个 SRT 文件，检查字数、错字和专名，结合剧本复核 AI 修改建议 |
| 成片规格 | 读取视频帧率和分辨率，按目标帧率与横竖屏要求列出不符项 |
| 时间线质检 | 扫描原生字幕轨，检查一帧片段、轨道空隙和片尾空画面，双击报告定位并导出 CSV |
| 音频处理 | 用 Demucs 分离人声与伴奏，或用 Qwen3-TTS 根据已获授权的参考音频合成台词 |

## 在 Windows 上启动

准备 Git、PowerShell 5.1 或更高版本、Node.js 20 或更高版本及 npm。安装 `uv` 或可通过 `py` 调用的 Python 3.11 / 3.12，并确认终端能运行 `ffmpeg -version`。建议将项目放在只含英文、数字和常用符号的路径下，以兼容本地模型。

### 1. 安装依赖

~~~powershell
git clone https://github.com/ChangQing521/duanju-qc.git
Set-Location duanju-qc
powershell -ExecutionPolicy Bypass -File .\scripts\setup.ps1
~~~

安装脚本默认使用 Python 3.12 创建 `.venv`，安装后端依赖并在 `frontend-vue` 中执行 `npm ci`。如需 Python 3.11，在首次执行时加上 `-PythonVersion 3.11`。使用 `uv` 时，脚本会安装 CUDA 12.4 版 PyTorch。模型权重需按所用功能另行准备。

### 2. 配置管理员并启动

仅在首次安装时复制配置模板。已有 `backend/.env` 时直接编辑原文件，保留现有配置。

~~~powershell
Copy-Item -LiteralPath .\backend\.env.example -Destination .\backend\.env
~~~

打开 `backend/.env`，为 `QC_INITIAL_ADMIN_PASSWORD` 设置至少 12 个字符的独立强密码，保留仅限本机访问的设置。保存后在项目根目录运行以下命令。

~~~powershell
powershell -ExecutionPolicy Bypass -File .\scripts\start.ps1
~~~

按终端提示打开 Web 工作台，使用 `admin` 和首次设置的密码登录。默认 Web 端口为 `5173`，后端端口为 `8863`，健康检查路径为 `/health`。后续可双击 `start-juling.bat` 启动，在启动窗口按 `Ctrl+C` 停止服务。

### 3. 用一份字幕验证安装

在首页打开「字幕字数检测」，把下面的内容粘贴到输入框并点击「添加」。

~~~srt
1
00:00:01,000 --> 00:00:03,000
今天我们一起去看电影
~~~

将「每行字数上限」设为 9，点击「开始检测」。这句台词共有 10 个字，结果区应列出 1 条超限字幕和对应时间段。这个步骤无需下载语音模型或配置外部 AI 服务。

## 按需启用 AI 功能

| 功能 | 准备工作 |
| --- | --- |
| AI 字幕校对 | 在工作台的 AI 设置中配置 DeepSeek 服务。选用外部服务时，相关字幕、剧本或专名可能随请求发送给服务商 |
| 语音转字幕 | 在 `backend/data/models/qwen3-asr/` 下分别放置 `Qwen3-ASR-0.6B` 或 `Qwen3-ASR-1.7B`，以及 `Qwen3-ForcedAligner-0.6B` 两个模型目录 |
| 音色合成 | 准备 `Qwen3-TTS-12Hz-0.6B-Base` 本地模型，以 `QC_QWEN_TTS_MODEL` 指定目录，并提供参考音频与对应文本 |
| 人声分离 | 首次使用 Demucs 时需加载所选模型的权重，使用前确认下载条件与可用磁盘空间 |

语音转字幕默认使用 CUDA。没有可用 GPU 时，可在 `backend/.env` 中设置 `QC_ASR_DEVICE=cpu`。也可通过 `QC_QWEN_ASR_MODEL` 和 `QC_QWEN_ALIGNER_MODEL` 分别指定识别与对齐模型目录。修改配置后重启服务。

## 安装达芬奇插件

只使用 Web 工作台时可以跳过本节。插件需要 DaVinci Resolve Studio 和随安装提供的 Workflow Integration SDK。先完全退出 Resolve，再以管理员身份在项目根目录运行以下命令。

~~~powershell
powershell -ExecutionPolicy Bypass -File .\resolve-subtitle-qc\install.ps1
~~~

1. 重新启动 Resolve Studio，依次打开「工作区 → 工作流整合 → 剧灵」。如需连接后端，使用启动窗口显示的后端地址和 Web 账号。
2. 选择待查时间线，设置字幕字数上限。默认忽略标点、空格和换行，标记超过 9 个字的字幕。
3. 双击报告中的问题行跳转到相应位置。修改后重新检查，按需导出 CSV 交给复核人员。

字幕检查只覆盖 Resolve 原生字幕轨。Text+、Fusion 花字和已经压入画面的字幕需要单独核对。片尾空画面检查依据视频轨的素材覆盖情况判断。

## 开发与验证

| 路径 | 内容 |
| --- | --- |
| [backend](backend/) | FastAPI 接口、SQLite 存储、任务调度、字幕校对与模型调用 |
| [frontend-vue](frontend-vue/) | Vue 3、Vite 和 Element Plus 工作台 |
| [resolve-subtitle-qc](resolve-subtitle-qc/) | 插件、时间线扫描、字幕导入导出及自动化测试 |
| [scripts](scripts/) | 环境安装、服务启动、接口契约检查与测试脚本 |

完成依赖安装后，在项目根目录按需执行以下命令。

~~~powershell
# 仅构建 Web 前端，产物写入 frontend-dist
npm.cmd --prefix frontend-vue run build

# 快速检查前端构建、接口契约、插件及 Windows 辅助程序
powershell -ExecutionPolicy Bypass -File .\scripts\verify.ps1 -Fast

# 完整检查，额外运行后端、字幕校对与脚本的 Python 测试
powershell -ExecutionPolicy Bypass -File .\scripts\verify.ps1
~~~

修改时间线相关功能后，还需在 Resolve Studio 中用测试项目核对跳转和导入导出结果。自动化测试无法覆盖实际剪辑项目中的所有轨道组合。

## 使用注意

- 端口占用或启动超时时，查看 `backend/logs/` 下的启动日志。更改 `QC_PORT` 后，记得同步更新插件的连接地址。
- 仅处理有权使用的音视频、剧本和声音样本。外部 AI 校对前确认素材允许发送给相应服务，交付前人工复核专名、时间码和断句。
- 将 `backend/.env`、数据库、模型缓存、日志、上传素材和任务输出留在本地。默认数据目录为 `backend/data/`，可用 `QC_DATA_DIR` 调整。
