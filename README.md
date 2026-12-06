<div align="center">
  <h1>Actilo 1.2.919</h1>
  <p>新版 Windows 11 Fluent 管理器，连接 AI 客户端和本机桌面</p>
</div>

[![Tests](https://github.com/Jia001me/Actilo/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/Jia001me/Actilo/actions/workflows/test.yml)
[![Windows EXE setup](https://github.com/Jia001me/Actilo/actions/workflows/setup.yml/badge.svg?branch=main)](https://github.com/Jia001me/Actilo/actions/workflows/setup.yml)
[![Release 1.2.919 Fluent](https://img.shields.io/badge/Release-1.2.919%20Fluent-1976D2)][release]
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE.md)

**下载 1.2.919 新界面版（Windows x64）**　[安装包][setup] · [便携包][portable] · [SHA-256 校验][sha256] · [发行页][release]

[新版管理器](#新版管理器) · [安装指南](#安装指南) · [功能与边界](#功能简介) · [工具清单](#工具一览) · [更新记录](CHANGELOG.md) · [参数参考](skills/actilo/references/advanced.md)

## 新版管理器

![Actilo 1.2.919 新界面，左侧平铺编程端，右侧显示编程端、Skill 与 MCP 三张概览卡](assets/manager.png)

截图取自本次发布的 `Actilo.exe`，编程端状态来自隔离测试环境。

- 左侧直接列出编程端和安装状态。勾选需要接入的编程端，底部即可核对选择并安装 Skill + MCP。
- 右侧三张概览卡片分别汇总编程端、Skill 和 MCP 连接。可直接打开安装状态、智能修复或验证连接，操作结果显示在安装日志中。
- 设置支持浅色、深色和跟随系统，日志背景可独立设置，并可开启减少动画。窗口变窄时，编程端列表与概览上下排列。

## 工具用途

Actilo 是运行在本机的 Windows 自动化 MCP 服务。连接 Claude Code、Codex 桌面端、DeepSeek Harness、Gemini CLI、Zcode 或 Trae 后，AI 可以读取真实窗口和控件、操作应用和网页，并通过状态或文件结果核对任务。模型与 AI 客户端由你选择，本项目不提供模型账号或云端算力。

Actilo 1.2.919 提供四档交互速度。按标签滚动会复核目标，坐标点偏时会列出附近可操作的控件。MCP 客户端可通过 `isError` 识别工具的执行错误。[完整更新日志](CHANGELOG.md)

| 组成 | 负责什么 |
|---|---|
| MCP 服务 | 提供 32 个工具，执行 UI Automation、真实鼠标键盘、受管浏览器、授权范围内文件操作与验证 |
| Skill | 告诉客户端如何选择工具、使用观察引用、处理审批和核对结果；Skill 本身不提供桌面执行能力 |
| 安装与维护管理器 | 检测客户端，接入 Skill + MCP，验证连接、修复、备份恢复、撤销安装与安全卸载 |

适合窗口控件操作、表单填写、应用内文本编辑、重复桌面流程和结果检查。网页聊天或云端模型需要能够连接本机 MCP 的客户端，打开本仓库网页不会自动获得桌面控制能力。

遵循 MIT 许可证，保留上游及第三方组件的许可声明。[许可证](LICENSE.md) · [上游仓库](https://github.com/CyanQX/Actilo)

## 功能简介

### 鼠标、键盘与截图

- **目标复核**　按标签点击、输入和滚动时，Actilo 会重新定位目标。鼠标按下前会检查目标、前台窗口和遮挡。裸坐标点击偏离控件时可返回附近候选，点击仍落在指定坐标。拖拽在结束或取消时会清理本次按下的按钮。
- **速度与接管**　默认 balanced，另有 careful、fast、turbo。自然移动会跟踪有控件身份的目标。用户操作鼠标或键盘时，当前手势停止，核对结果后可明确恢复会话。
- **视觉复核**　窗口捕获可使用 WGC 或 PrintWindow。视觉点击前会重新核对落点附近的画面。界面变化时先重新观察，未变化的图像可省略传输。
- **执行证据**　Execute 记录输入派发、UIA 调用和动作结果。用 expected 或 Verify 核对应用最终状态。

按次选择真实鼠标可用 `Execute(mode="physical")`。想让兼容的自动动作默认优先使用真实鼠标，可运行 `actilo serve --interaction-mode pointer`。完整控制选项见 [按需参考](skills/actilo/references/advanced.md)。

### 观察、操作、核对

1. **观察**：优先使用 Observe、Find 或指定窗口的 Snapshot，选择当前会话返回的目标 ID。
2. **操作**：Execute 默认优先选择支持的 UIA 模式；可通过 interaction.mode 切换自动点击的鼠标优先策略。真实输入检查窗口身份和遮挡；Browser 操作独立 Playwright 会话，NativeAPI 操作明确授权的文本文件。
3. **核对**：提供 expected，或调用 Verify 读取独立后置条件。`VERIFIED` 表示条件已得到证据支持；`DISPATCHED_UNVERIFIED` 只说明动作已派发。

```text
Observe(window="目标窗口的唯一标题")
Execute(target="本次观察返回的目标 ID", action="set_value", value="准备填写的文本")
Verify(expected={"kind":"element_state", "target":"目标 ID", "state":{"value":"准备填写的文本"}})
```

以上是 MCP 工具调用示意，不是 PowerShell 命令。实际参数以客户端发现的工具模式为准；动作须具有匹配授权。发送、提交、删除等动作若已派发但未证实，应先检查结果，避免重复执行。

### 工具 profile

| Profile | 工具数 | 适合的任务 |
|---|---|---|
| `full`（默认） | 32 | 完整桌面与兼容工具，适合现有接入 |
| `fast` | 13 | Snapshot、Find、Act、Click、Type、Move、Scroll、Shortcut、Wait、App、Clipboard、Session、RequestApproval |
| `ui-core` | 12 | Observe、Execute、Verify、Watch、Session、RequestApproval、Visual、DisplayInventory、App、Wait、WaitFor、Find |
| `browser` | 5 | Browser、Observe、Session、RequestApproval、Wait；适合受管网页会话 |

`actilo serve --speed fast` 调整指针移动和动作观察时长。可选 `careful`、`balanced`（默认）、`fast`、`turbo`。优先级从高到低是 `--speed`、`ACTILO_SPEED`、配置文件的 `[interaction] speed`。工具清单由 `--profile` 独立选择。

profile 只决定公布哪些工具，不授予额外权限。精简 profile 的 `--tools` / `--exclude-tools` 只能进一步缩小范围。管理器默认安装 full；自定义接入示例见安装指南。

### 文本、图片与浏览器

- **文本**：`Observe(target=..., detail="text"/"selection")` 读取控件内容；`Execute` 支持 select_text、replace_text、delete_text、append_text。多处匹配须明确一基 occurrence，不静默改写整篇富文档。
- **局部观察**：`Observe(target=...)` 观察子树；`mode="refresh"` 批量回读同一窗口最多 100 个已有目标。Watch 在事件后回读相关控件，最长 1.5 秒兜底。
- **视觉**：Visual 的 region 是未缩放捕获图的像素区域，返回图的点击坐标再由服务映射回物理桌面。窗口移动、调整大小、进程生存期变化、引用过期或点击被遮挡时拒绝输入。
- **图片变化**：previous_target、only_if_changed 可省略未变图片，仍返回新视觉引用。变化仅是重观察提示，不算业务验证。
- **浏览器**：独立 Playwright profile，支持页面、iframe、表单与弹窗。可使用已安装 Edge；其他通道需要相应浏览器。服务不提供用户原始 Cookie、任意 JavaScript 或 CDP 连接。

画布上的小目标可以分两次定位。例如同一窗口的整帧为 1600×1000 物理像素，第一次 `Visual(window=..., fallback_reason="canvas", max_width=800)` 返回 800×500 图。图上框出的 `[300,150,400,200]` 对应原图的 `region=[600,300,800,400]`。第二次用相同窗口和第一次返回的 `capture_backend`，传这个 `region` 和 `max_width=200` 得到 200×100 原像素图。若目标在局部图的 (90,45)，使用 `Execute(mode="visual", action="click", target=<第二次返回的 target>, value="[90,45]")`。实际换算分别取整帧 `desktop_bounds` 的宽高除以返回的 `image_size`，区域坐标从原图左上角起算。窗口移动或大小改变后重新取整图。

`Session.coordinate_clicks.outcomes` 只统计本会话实际发出的裸坐标点击。`on_control` 表示原点落在可操作控件上。`would_snap` 表示点击前在 8 个物理像素内找到唯一可命中的候选。`multiple_candidates`、`no_candidate`、`incomplete`、`unidentified` 分别表示多候选、无候选、扫描证据不完整、原点无法归类。所有点击继续使用原坐标。统计只保存各类次数，目标是否符合用户意图需要单独核对。

`uv run --extra dev python scripts/bench_settle.py --speed turbo --samples 12` 在自己的 Win32 窗口交替测量静止状态和一次标题变更。报告给出收到名称变更事件的次数、首次读回变化的时间以及事件与读回的时间差。负值表示事件先到。这个基准只修改夹具标题，键盘和鼠标始终可用。动作工具的结果继续由状态回读决定。

### 操作授权与升级迁移

在“设置 → 操作审批”可切换**持续全自动 · 完全访问**。开启后，AI 可在当前 Windows 账户权限内访问本机文件和 HTTP(S) 网络，并执行 PowerShell、注册表修改等高风险操作。授权覆盖当前安装实例及所有已连接客户端，跨重连和重启持续生效，直到手动关闭。Windows 普通用户权限上限、审批窗口保护、输入接管和取消机制继续生效。

关闭时，待审请求显示操作摘要，具体参数可以展开，点击“批准一次”只放行精确的一次操作；高风险请求也可逐次批准。旧版 schema 2/3 授权不会在更新时自动变成完全访问，操作员需在新版点击一次新开关。旧 schema 3 和 CLI `trust --mode automatic` 仍保留原有能力与文件范围限制。`Session.full_access` 和 `trust_scope` 可检查实际授权。

安装版与不同便携实例使用各自的配置目录，不共享授权。完全访问记录的 `trust_scope.schema=4`、`access="full"`、`expires_at=null`；`trust --revoke` 可在本机撤销。

| 范围 | 行为 |
|---|---|
| 窗口与控件读取 | 按服务策略执行；读取结果可能包含截图和应用文本，应只连接信任的客户端 |
| R2 修改 | 持续全自动开启后直接执行；否则精确一次性审批或匹配旧范围授权 |
| R3 高风险工具及敏感目标 | 完全访问时直接执行；关闭时可申请精确的一次性本机批准 |
| HTTP(S) 出网 | 持续全自动覆盖 HTTP(S) origin；关闭时“批准一次”只放行本次操作及所示协议、主机、端口，调用结束即失效 |
| 文件 | 完全访问时可访问当前 Windows 账户允许的文件；关闭时恢复 workspace_roots，签名审批存储保持保护 |

浏览器导航、重定向和子资源均检查网络策略；关闭完全访问时默认拦截内网地址，开启后允许访问本机及内网 HTTP(S) 服务，关闭后立即恢复地址检查；带账号密码的 URL 仍会拒绝。顶层 GET 可逐跳检查后继续，表单和子资源的 HTTP 重定向当前会被阻止。真正有待决定的人工审批才暂停 MCP 桌面输入，空页面或已被持续全自动覆盖的旧请求不会暂停；审批设置本身及所属弹窗始终禁止 MCP 操作。已进入 UIA provider 的动作无法由 Python 强制取消；`ACTION_IN_PROGRESS` 后用 Session 查询完成，独立核对后再 acknowledge，cancel/resume 不隐式清除未决动作。

这些措施降低本机自动化风险，不构成操作系统沙箱；普通权限无法绕过 UAC、安全桌面、锁屏或管理员窗口边界。默认关闭 PostHog 遥测。完整处理规则与离线政策见管理器“关于”和 [按需参考](skills/actilo/references/advanced.md)。

### 微软组件与可选条件

| 组件 | 本版提供 | 仍需满足 |
|---|---|---|
| Windows.Graphics.Capture | HWND 捕获后端；正式 Windows x64 构建包含绑定，失败可回退 PrintWindow | 目标窗口支持捕获；不保证最小化或受保护内容 |
| Windows OCR | WinRT 绑定、词框适配及条件探测 | 真实 package identity 和系统 OCR 语言；普通 EXE 不因携带绑定就获得包标识 |
| Tesseract | 本地引擎适配 | 操作员准备引擎、PATH 与语言包；不自动下载安装 |
| WinGet MCP | 发现本机 server、输出配置片段；`--probe` 仅初始化和列工具 | 独立安装的微软 server 与其权限；已验证握手，未执行安装任务 |
| File Explorer / Settings | 原生宿主/ODR 发现指引和未就绪诊断 | 实际可用的系统组件、宿主及各自权限；当前未完成连接验收 |
| ODR / Agent Workspace | 固定 profile 静态清单准备 | 本版未提供 ODR 宿主适配、MSIX 标识或隔离会话运行模式 |

运行 `actilo doctor` 查看本机可用的 OCR 引擎和语言，再用实际窗口核对识别效果。

## 安装指南

### Windows x64 安装版与便携版

两个发行包均自带管理器、Skill、MCP 服务和 Python 运行时。选择一种下载后，按下方步骤接入客户端。

| 格式 | 文件与使用方法 | 数据位置 |
|---|---|---|
| 安装版 | 下载并运行安装向导，选择安装位置。[Actilo_1.2.919_setup.exe][setup] | 新安装的服务数据位于 `%LOCALAPPDATA%\Actilo`，已有安装沿用原数据目录，管理器设置位于 `~/.actilo` |
| 便携版 | 完整解压 ZIP 后运行 `Actilo.exe`。[Actilo-PortableBundle-v1.2.919-x64.zip][portable] | 程序旁的 `data` 目录保存配置、日志、备份、收据、运行时与审批数据 |

下载完成后，可用 PowerShell 的 `Get-FileHash 文件路径 -Algorithm SHA256` 核对文件。新界面安装包的 SHA-256 为 `791b6a2e031322942a8956f39071e4738e568868c84996de5006d676278334c1`。[校验文件][sha256]

按版本号排序，`1.2.919` 低于上游此前发布的 `1.9.14`。已安装上游版本的用户可手动使用本页的安装向导，或将便携包解压到独立目录后预览接入目标。

**安装与接入同步：** 安装新版时会自动同步此实例已经管理的 Skill、MCP 配置与共享服务，并验证真实 stdio 连接；直接打开新版管理器也会检查并补齐版本同步。首次接入新的编程端仍在主界面选择安装。自行修改过的 Skill、外部 MCP 条目或无法确认的引用会保留，并提示使用“智能修复”核对；失败的接入更新按事务快照回滚。正在运行的旧 MCP 连接请重启对应客户端以加载新版。

**运行文件**。请完整保留 `Actilo.exe`、`Actilo.bundle.json` 和 `_runtime-…` 目录。安装器会部署配套运行文件。使用便携版时，请先完整解压，再运行程序。


安装版优先使用可写且空间充足的 `D:\Actilo`，否则回退至 `%LOCALAPPDATA%\Programs\Actilo`；已有受支持安装优先沿用原路径，始终可自定义合法中文、空格及 Unicode 路径，按用户安装，无需管理员权限；系统卸载入口位于 Windows“设置 → 应用”。**卸载管理器会保留已接入的 Skill/MCP 和个人数据，对应接入须在管理器中单独卸载。**

便携版使用 `Actilo.portable.json` 识别程序旁的 `data` 目录。接入后请保持目录位置，移动或删除前先卸载接入。加密审批数据由原 Windows 用户读取。

### 首次接入

1. 打开管理器，在左侧选择检测到、尚未接入的客户端，可多选。已安装项带圆点并禁用重复安装。
2. 点击“安装 Skill + MCP”，核对真实路径与操作预览，再执行安装。
3. 等待版本、32 个工具、完整模式和 Session READY 验证通过。重启目标客户端或新建会话。
4. 在目标客户端确认工具已出现，先读取一个明确窗口，再执行具有授权的操作。
5. 若需要指定客户端程序目录，进入“设置 → 高级设置”，添加真实文件夹并点击“检测”，保存后应用。

Codex 的目标是 **Codex 桌面端**，管理器不安装或调用 Codex CLI。文件写入前创建事务备份，失败按校验结果回滚，保留其他 MCP、JSONC 注释与个人配置；仍有客户端引用时保留共享服务。

| 客户端 | 默认 Skill 目录 | MCP 配置 |
|---|---|---|
| Claude Code | `~/.claude/skills/actilo` | `~/.claude.json` |
| Codex 桌面端 | `~/.agents/skills/actilo` | `~/.codex/config.toml` |
| DeepSeek Harness | `~/.dsh/skills/actilo` | `~/.dsh/cordis.patch.yml` |
| Gemini CLI | `~/.gemini/skills/actilo` | `~/.gemini/settings.json` |
| Zcode | `~/.zcode/skills/actilo` | `~/.zcode/cli/config.json` 的 mcp.servers |
| Trae | `~/.trae-cn/skills/actilo`，国际版为 `.trae/skills/actilo` | 默认 `%APPDATA%\Trae CN\User\mcp.json`，优先沿用现有国内/国际/SOLO 配置 |

`~` 表示当前用户主目录。支持 CODEX_HOME、DSH_HOME 等实际目录设置；DeepSeek 桌面版和 CLI 共用 Harness Home。OpenCode 保留旧接入的维护与卸载，不提供新安装入口。配置格式与参数细节见 [按需参考](skills/actilo/references/advanced.md)。

### 更新、修复、备份和卸载

- **更新**：本站的新界面包可从本页发行链接下载。管理器的“检查更新”读取内置的上游发行源，点击“更新安装”后下载并校验 SHA-256。安装版沿用安装位置，便携版保留 `data` 并由独立助手验证更新。
- **升级接入**：更新管理器后检查受管接入是否也完成升级和验证；已运行的 MCP 进程需由客户端重连后使用新版本。
- **验证与修复**：概览卡片提供安装状态、连接验证和智能修复；健康检查明确区分版本、工具清单、模式、Session 结果及可选组件状态。OCR 缺失只作单独提示。
- **备份与撤销**：支持预览备份恢复、撤销安装批次；后续个人修改或共享引用存在时报告冲突，不强行覆盖。
- **卸载**：从独立卸载窗口选择具体客户端接入，保留其他配置与仍被引用的运行时。

旧版保存的暖色主题会按浅色主题显示。主题和日志背景可在“设置 → 外观”调整。

### 源码运行

需要 Windows、Python 3.12+、Git 和 [uv](https://docs.astral.sh/uv/)。在项目目录执行：

```powershell
git clone https://github.com/Jia001me/Actilo.git
cd Actilo
uv sync --frozen --extra browser --extra capture --extra ocr
uv run --frozen --extra browser --extra capture --extra ocr actilo doctor
uv run --frozen --extra browser --extra capture --extra ocr actilo serve
```

`serve` 默认使用 stdio，终端等待客户端连接属于正常行为。WGC 可选依赖当前限 Windows x64，OCR 不会自动安装外部引擎和语言。

在自定义客户端中，将 `.venv\Scripts\actilo.exe` 的绝对路径设为 command，参数设为 `["serve"]`。可用 `["serve","--profile","fast"]` 启用 13 个常用工具，或用 `["serve","--profile","ui-core"]` 启用语义桌面工具。Skill 来自仓库的 `skills/actilo`。

### 多个 Codex 会话共用后台服务

如果希望每次登录只启动一个 Actilo 服务，在私有目录保存服务配置，把占位值换成随机生成的密钥。

```toml
[server]
auth_key = "REPLACE_WITH_A_RANDOM_SECRET"
```

运行 `actilo install --port 18765 --config <服务配置的绝对路径>`。计划任务会在当前 Windows 用户登录后启动服务，重复触发会复用现有任务。已注册过任务时，可用 `--force` 更新启动配置。控制台和打包版的 `install`、`uninstall` 子命令均可管理此任务。

在 Codex 设置中将原 Actilo MCP 条目改成如下配置，并填入同一密钥。将现有条目的 `command`、`args` 和 `env` 替换为 HTTP 配置，保留原来的 MCP 名称及工具选项。重新启动 Codex 后，各会话连接同一个本机服务。

```toml
[mcp_servers.actilo]
url = "http://localhost:18765/mcp"
http_headers = { Authorization = "Bearer REPLACE_WITH_A_RANDOM_SECRET" }
```

### 诊断、微软配套和固定清单

以下命令用于已安装的控制台服务；打包版也可用 Actilo.exe 对应子命令，并用 `--output` 写出诊断文件。

```powershell
actilo doctor --output doctor.json
actilo connectors --probe --output connectors.json
actilo manifest --profile ui-core --output ui-core.manifest.json
actilo serve --profile ui-core --static-manifest ui-core.manifest.json
```

`connectors --probe` 只核对 WinGet 初始化和 tools/list，不搜索或安装软件、不改客户端配置。各微软 server 的权限独立。静态清单须使用实际 SDK/profile 重新生成；启动检查不接受动态过滤，生成清单也不替代 ODR 注册。

可信配置可指定文件范围；只授权任务实际需要的目录：

```toml
[tools]
profile = "full"

[policy]
workspace_roots = ['E:\my-authorized-task']
allow_r3 = false
# 可选：本地操作员预设准确的 HTTP(S) origin。
allowed_network_origins = ['https://github.com']
```

默认文件范围为 `~/.actilo/workspace`；便携模式为 data/config/workspace。远程 HTTP 传输需要鉴权、TLS 和 IP 白名单等条件，配置路径及完整环境变量见 [按需参考](skills/actilo/references/advanced.md)。

### 常见问题与验证范围

| 现象 | 检查和处理 |
|---|---|
| 安装后客户端没有工具 | 重启客户端/新会话；管理器验证接入版本与 READY；确认客户端实际读取的用户配置 |
| 更新后 Python DLL 无法加载 | 重新下载本页安装包，或完整解压便携包，并保留程序和配套运行目录 |
| 已安装接入显示版本不同 | 安装新版或重新打开新版管理器会自动同步；如提示冲突，查看安装日志并用智能修复核对个人改动 |
| 已勾选仍反复弹审批 | 打开设置复核“持续全自动 · 完全访问”，用 Session 核对当前连接的版本和 automatic/installation 状态 |
| 返回 TARGET_STALE / FOCUS_MISMATCH | 重新观察准确窗口；确认前台、窗口位置、进程及控件仍对应目标，避免重放旧坐标 |
| 返回 ACTION_IN_PROGRESS | 先查询 Session.pending_action，等待完成并独立核对，再由原会话 acknowledge |
| 网页子资源或跳转被拒绝 | 核对实际 origin 与独立网络授权；表单/子资源 HTTP 重定向目前受限，不自动重放 POST |
| OCR 不可用 | doctor 查看真实包标识、绑定、引擎和语言；缺条件时继续使用截图或语义工具 |
| 找不到微软原生 connector | 以本机 ODR/原生宿主实际发现结果为准，不能仅依据 Windows 构建号判断可用 |
| 特殊应用看不到控件 | 可尝试窗口 Visual；不能保证游戏、自绘界面、远程桌面、管理员应用和保护内容 |

Windows 11 是当前本地验收平台。Win32 与 WPF 专用夹具、浏览器协议和两代 SDK 已有回归；Windows 10、物理混合 DPI 多屏、所有输入法及第三方客户端/Office 组合没有完整验收承诺。性能基准按应用测量，缓存减少往返不一定降低总耗时。

反馈问题时附程序版本、工具、状态码和复现步骤。共享日志前先去除凭证、正文和个人信息。[提交问题](https://github.com/Jia001me/Actilo/issues)

## 工具一览

**AI 权限上限**：持续全自动仅减少本产品审批，不能取得 Administrator、SYSTEM、TrustedInstaller 或 UIAccess。运行时检查真实 Windows token、提升状态和完整性级别；若客户端或服务被以管理员身份启动，AI 执行会被拒绝，请正常重新启动。终端先暂停创建，加入禁止脱离、退出即清理的 Windows Job，验证子进程为非提升用户后再运行。已提升窗口不可操作，维护安装通道不提供 AI 提权 API。

`Terminal` 支持 `execute/start/write/read/cancel/close`；输出每个流最多 256 KiB，超时和取消回收所属 Job 中的进程。`powershell` 始终可选，`pwsh` 需要已安装。`cmd` 内置输出采用 UTF-16LE；原生第三方程序可能使用不同编码，应核对各流的 `output_encoding`，必要时指定 `encoding="oem"` / `"utf-8"` 等；`include_raw=true` 返回受同一上限约束的原始字节 Base64，避免猜测混合编码。`wt.exe` 是 GUI 宿主，使用 App 正常启动，再用 Observe/Execute 交互；宿主不是输出捕获或权限沙箱。

真实 token 和 Job 是权限/生命周期措施，**不等于完整 OS 安全沙箱**。显式提权请求另行拒绝，不能据此声称可以安全执行任意恶意本机代码或防御所有外部提权漏洞；对不可信程序还需要独立账户、AppContainer/WDAC 或虚拟机等额外隔离。工具不会自动点击 UAC 或操作审批控件。


共 32 个工具：11 个只读、21 个会改变系统状态。只读标记描述工具的效果，具体调用仍受服务权限策略约束。

| 工具 | 作用 | 类型 |
|---|---|---|
| `Screenshot` | 快速截图 + 光标位置 + 窗口列表；最快的“看一眼” | 只读 |
| `Snapshot` | 窗口的完整控件树，每个元素带 `#N` 标签；支持只抓指定窗口、浏览器 DOM、附带截图 | 只读 |
| `Find` | 在真实窗口里按名称/类型/AutomationId 搜索控件，返回 `e#` 引用、坐标、支持的操作和当前状态 | 只读 |
| `Act` | 对控件做语义操作（点击、切换、选择、展开、填值、追加、滑块、聚焦…）并回读核对 | 写入 |
| `Click` | 真实鼠标点击（坐标或 `#N` 标签），左/右/中键，单击/双击/三击/悬停 | 写入 |
| `Type` | 点击输入框后真实打字；清空、回车、光标位置；打完回读内容 | 写入 |
| `Scroll` | 真实滚轮（含横向），并报告滚动位置前后变化 | 写入 |
| `Move` | 移动鼠标（平滑移动，悬停菜单能响应）或拖放 | 写入 |
| `Shortcut` | 快捷键和组合序列（如 `ctrl+k ctrl+s`），可指定窗口、重复次数 | 写入 |
| `Wait` | 异步等待 1–60 秒，支持取消并释放桌面线程 | 只读 |
| `WaitFor` | 轮询直到出现某文字、某窗口、某元素或焦点，等待间隔不占桌面线程 | 只读 |
| `App` | 启动程序（等待并返回新窗口）、切换、调整大小、最小化/最大化/还原/关闭窗口 | 写入 |
| `MultiSelect` | 按住 Ctrl 连续多选（文件、复选项） | 写入 |
| `MultiEdit` | 一次填写多个输入框 | 写入 |
| `Clipboard` | 读取或设置剪贴板文本 | 写入 |
| `PowerShell` | 执行 PowerShell 命令 | 写入 |
| `Terminal` | 普通权限 PowerShell / pwsh / CMD 执行及客户端独立交互式会话；有界 stdout/stderr、退出码、取消和超时 | 写入 |
| `FileSystem` | 读、写、复制、移动、删除、列目录、搜索、查看文件信息 | 写入 |
| `Registry` | 读、写、删、列注册表 | 写入 |
| `Process` | 列出进程或结束进程（系统关键进程和服务器自身受保护） | 写入 |
| `Notification` | 发送 Windows 通知 | 写入 |
| `DisplayInventory` | 显示器布局、工作区、DPI 和缩放比例 | 只读 |
| `Scrape` | 抓取网页内容，或读取当前浏览器标签页的 DOM 文本 | 只读 |
| `Observe` | 窗口/子树语义观察、已有目标批量刷新与增量、文本/选区读取 | 只读 |
| `Execute` | 语义优先执行、文本范围选择和局部编辑，读回验证 | 写入 |
| `Verify` | 用有类型约束的条件独立核对文件、窗口和控件状态 | 只读 |
| `Watch` | 事件触发局部回读、1.5 秒兜底、有界取消与队列溢出报告 | 只读 |
| `Browser` | 独立 Playwright Profile、页面/iframe、导航和语义操作 | 写入 |
| `NativeAPI` | 白名单文件提供者；范围检查、独占创建、写后核对 | 写入 |
| `Session` | 会话状态、取消和显式恢复 | 写入 |
| `RequestApproval` | 生成待审请求；不能自行批准 | 写入 |
| `Visual` | HWND 捕获与回退、ROI/缩放、图片变化提示、可选 OCR、窗口身份与坐标校验 | 只读 |


## 验收与可复核数据

`pytest` 覆盖权限令牌、签名迁移事务、旧版本分流、全自动开关、单实例、首次更新弹窗和个人文件冲突保护。Windows 构建工作流保存 `setup-validation.json`、`installer-validation.json`、`runtime-validation.json`、`legacy-installer-validation.json`、`startup-validation.json` 和原生界面截图。真实旧安装器矩阵只允许在可丢弃的 GitHub runner 上执行，禁止直接在开发电脑覆盖同一 AppId。

本地启动对比使用 `scripts/benchmark_manager.py <候选 EXE> --baseline <旧 EXE> --output <报告.json>`，每版三次，记录可见 HWND、两秒空闲 CPU/RSS 和连续八次启动；不会改真实用户配置，也不清空 Windows 缓存。重启后的测试可在重启后再次执行该脚本；当前会话不通过重启电脑或改变系统内存限制制造测量结果。实际结果以 Release 所附报告为准。

旧版本自动安装若被识别为低于 1.7.0 会中止并提供 GitHub 引导。经明确授权的部署／CI 可直接运行手动下载的新安装包并传入 `/ACTILOMANUALMIGRATION=1` 进行无界面迁移；这不是旧更新器的新权限，也不提供系统提升。

[release]: https://github.com/Jia001me/Actilo/releases/tag/ui-v1.2.919
[setup]: https://github.com/Jia001me/Actilo/releases/download/ui-v1.2.919/Actilo_1.2.919_setup.exe
[portable]: https://github.com/Jia001me/Actilo/releases/download/ui-v1.2.919/Actilo-PortableBundle-v1.2.919-x64.zip
[sha256]: https://github.com/Jia001me/Actilo/releases/download/ui-v1.2.919/SHA256SUMS.txt
