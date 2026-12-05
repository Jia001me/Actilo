<div align="center">
  <h1>Actilo 1.9.14</h1>
  <p>让已连接的 AI 观察、操作并核对真实 Windows 应用</p>
</div>

[![Tests](https://github.com/CyanQX/Actilo/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/CyanQX/Actilo/actions/workflows/test.yml)
[![Windows EXE setup](https://github.com/CyanQX/Actilo/actions/workflows/setup.yml/badge.svg?branch=main)](https://github.com/CyanQX/Actilo/actions/workflows/setup.yml)
[![Release](https://img.shields.io/github/v/release/CyanQX/Actilo)](https://github.com/CyanQX/Actilo/releases/latest)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE.md)

[用途](#工具用途) · [功能与边界](#功能简介) · [下载安装](#安装指南) · [工具清单](#工具一览) · [更新记录](CHANGELOG.md) · [参数参考](skills/actilo/references/advanced.md)

## 工具用途

Actilo 是运行在本机的 Windows 自动化 MCP 服务。连接 Claude Code、Codex 桌面端、DeepSeek Harness、Gemini CLI、Zcode 或 Trae 后，AI 可以读取真实窗口和控件、操作应用和网页，并通过状态或文件结果核对任务。模型与 AI 客户端由你选择，本项目不提供模型账号或云端算力。

**Actilo v1.9.14** 统一了 GitHub 仓库、安装程序、Python 包、命令、MCP、Skill 和环境变量的命名。新版安装器会迁移已有的受管接入。本版也修复了配置保存、窗口焦点校验和窗口树重试，并改进了终端清理及安装更新检查。[下载与校验](https://github.com/CyanQX/Actilo/releases/latest) · [完整更新日志](CHANGELOG.md)

| 组成 | 负责什么 |
|---|---|
| MCP 服务 | 提供 32 个工具，执行 UI Automation、真实鼠标键盘、受管浏览器、授权范围内文件操作与验证 |
| Skill | 告诉客户端如何选择工具、使用观察引用、处理审批和核对结果；Skill 本身不提供桌面执行能力 |
| 安装与维护管理器 | 检测客户端，接入 Skill + MCP，验证连接、修复、备份恢复、撤销安装与安全卸载 |

适合窗口控件操作、表单填写、应用内文本编辑、重复桌面流程和结果检查。网页聊天或云端模型需要能够连接本机 MCP 的客户端，打开本仓库网页不会自动获得桌面控制能力。

![Actilo 1.9.10 管理面板隔离验收截图](assets/actilo-v1.9.10.png)

以上为 Actilo 1.9.10 的真实 Qt 界面验收截图；客户端检测状态来自隔离测试夹具，展示不代表你的本机安装状态。窄窗口采用上下布局和固定底部操作区，短屏内容可滚动。

遵循 [MIT 许可证](LICENSE.md)，保留上游及第三方组件的许可声明。

## 功能简介

### 第四批：统一鼠标输入（1.6.0）

1.6.0 整合第四至第六批：第四批统一输入、目标复核和执行记录；第五批提供自然移动、动态目标和人工接管；第六批完成视觉局部复核、捕获进程复用和跨进程桌面协调。

| 能力 | 当前行为 |
|---|---|
| 鼠标优先策略 | `Execute(mode="auto")` 可按服务配置，对 click、double_click、right_click、hover 使用真实鼠标。显式 `mode="physical"` / `"semantic"` 优先于服务配置；其他动作保持原策略 |
| 统一拖拽 | 公开 `Move(drag=True)` 与点击、悬停共用 SendInput 后端；保留 from_loc / duration 参数，确认起点到达后才按下，结束或失败均执行必要释放 |
| 按下前复核 | Execute/Act，以及 Click/Type 的控件引用路径，在移动完成后、每次按下前重新核对身份、可见性、启用状态、边界和命中对象。目标变化时停止；裸坐标、无独立控件的词框及旧 MultiSelect/MultiEdit 的批量坐标路径无法提供同等的控件身份保证 |
| 取消与清理 | 移动和拖拽的等待分段检查取消、授权撤销；停止后的清理释放仍可执行。Windows 仅接受部分输入时，释放已接受且仍按下的本次按钮/按键；系统拒绝清理时仍会报告错误 |
| 派发证据 | 桌面 Execute 的 `dispatch` 返回已接受的 native_events、pointer_moves、button_downs、button_ups、keyboard_events、uia_calls 与 partial_native。`input_dispatched` 根据实际边界记录，已满足条件的无动作不会冒称输入；这些记录不等于应用收到事件或业务结果完成 |

开启鼠标优先，可在**当前使用的服务配置文件**中加入：

```toml
[interaction]
mode = "pointer"
```

也可用控制台参数启动：`actilo serve --interaction-mode pointer`，或设置环境变量 `ACTILO_INTERACTION_MODE=pointer`。优先级为命令行 > 环境变量 > 配置文件；未设置时仍为 `semantic`，保持既有自动路由。保存配置后重启 MCP 服务并重连客户端，用 `Session(operation="status").interaction_mode` 核对实际模式。模式只选择执行方式，沿用现有操作授权。

已有接口也支持单次指定真实鼠标：`Observe(window="目标窗口")` → `Execute(target="返回的目标 ID", action="click", mode="physical")`。按下前检查与输入发送之间仍可能发生界面变化，失败或未验证时应先重新观察结果；取消无法撤销已送到应用的操作。

### 第五批：自然移动与动态目标（1.6.0）

物理鼠标默认采用 `natural` 控制器。默认 `balanced` 档根据距离和目标大小选择 0.04–0.28 秒的计划移动时间，使用五次平滑曲线在接近目标时减速。控制器以 90 Hz 为调度目标，实际频率取决于 Windows、UIA provider 和机器负载。显式拖拽时长由 `duration` 控制。

- **本地反馈与目标跟踪**：读取实际光标位置，容许输入队列的短暂投递延迟，再对残余误差进行有限修正。有控件身份的目标使用 UIA/窗口变化事件唤醒刷新，并以约 100 毫秒的定向回读兜底；移动后再强制复核。目标移动会调整路径，替换、隐藏、禁用或持续不稳定时停止，最多三次重新规划。此过程不请求截图，也不需要模型逐帧指挥。
- **悬停与按压**　悬停默认停留 400 毫秒。普通点击在 `balanced` 档到达后停留 15 毫秒，按住 25 毫秒。每次按下前复核已指定的控件目标。
- **外部输入接管**：鼠标手势期间，通过独立消息线程监听外部鼠标/键盘输入，保留用户输入，停止本次后续输入并清理本次按住的按钮。当前客户端会话暂停，Session.pointer_interruption 返回原因。核对已经发生的结果，等待用户明确继续后再调用 `Session(operation="resume")`；客户端不应自行抢回控制。输入标记用于区分本服务事件，不是安全边界，也不把其他软件注入误称为硬件操作。
- **可核对的运行记录**：桌面 Execute.dispatch.motion 返回 style、elapsed_ms、samples、replans、max_feedback_error_px、stop_reason、human_takeover、window_events；Session.last_pointer_motion 也提供最近一次记录。max_feedback_error_px 是命令与回读之间的最大差异，包含投递延迟，不等于最终点击误差；业务结果仍需要 expected / Verify。

推荐配置：

```toml
[interaction]
mode = "pointer"
pointer_motion = "natural"
hover_ms = 400
human_takeover = true
```

控制台可用 `actilo serve --interaction-mode pointer --pointer-motion natural`；`ACTILO_POINTER_MOTION` 对应移动策略。`pointer_motion="legacy"` 保留第四批固定时序，不启用新的悬停停留和接管监测；`hover_ms` 为 0–2000 的整数。`human_takeover=false` 关闭自然手势期间的外部输入监测，协作取消仍保留；Session.human_takeover 显示实际是否启用。两种移动策略均沿用相同授权边界；Win32 原生下拉列表必须通过 GetComboBoxInfo 证明归属，不能只凭进程或窗口类名放行。

控件身份跟踪不适用于裸坐标、视觉图内坐标或旧批量坐标路径。接管只暂停当前会话的鼠标手势；跨进程桌面工作互斥见第六批。UIA provider 读取如果阻塞，Python 无法强制中断，停止和释放可能延迟；这些机制不提供硬实时或操作系统沙箱保证。

### 第六批：视觉复核、进程复用与桌面协调（1.6.0）

- **捕获进程复用**：WGC / PrintWindow 按需请求共用一个串行原生辅助进程，复用解释器和组件导入；每次仍重新取帧，WGC 会话仍逐次创建，不返回历史帧，也不在后台持续录像。OCR 和依赖探测继续使用独立的一次性进程。
- **明确的故障边界**：单次原生请求默认 12 秒，超时结束整个 Job Object 并回收进程；失败请求不自动重发。下一次明确请求再创建进程，读取器校验响应长度及请求编号；服务关闭时回收辅助进程。
- **视觉点击前局部核对**：保存有界的本地参考图，鼠标到达后、按下前，仅在本地重新取帧并比较落点周围最多 33×33 个图像像素。考虑 ROI、缩放和负屏坐标；局部内容变化返回 TARGET_STALE，要求重新观察。再次核对窗口生存期、几何、前台和遮挡后才允许按下；没有自动追图、换点或失败重点击。像素相同不能证明控件身份，动画、悬停样式或文本变化可能要求重新观察。
- **跨进程桌面工作互斥**：同一 Windows 登录会话中的新版服务共用命名互斥量，覆盖每段桌面线程工作，包括鼠标手势与同步 UIA。被占用时以 DESKTOP_BUSY 拒绝尚未开始的工作，不排队补点；UIA 超时仍执行时继续持有，直到实际结束；进程退出后由 Windows 释放。其他自动化软件不参与，已有旧版本服务也不参与；这不是系统级输入隔离。多段工具调用不构成一个跨步骤事务。
- **节省重复输出**：only_if_changed 在图像未变且不需要 OCR 时跳过 PNG 编码与图片传输，仍读取新帧。每会话最多保留 8 张参考图、合计 1600 万像素；视觉引用保留 60 秒有效期，可能因容量提前失效。
- **可测量状态**：Session.capture_worker 提供进程、请求、启动、超时和最近耗时；Session.desktop_coordination 提供当前占用状态。Visual.capture_elapsed_ms 是捕获/准备图片的耗时，不包含后续 OCR；可用 `uv run python scripts/benchmark_capture.py --hwnd <窗口句柄> --backend printwindow --count 6` 测量冷启动和后续请求，数据随应用与机器变化，不承诺固定提速倍数。

语义控件仍优先使用 Observe/Execute；无控件画布再显式使用 Visual。自然鼠标移动和控件跟随无需截图；只有视觉坐标点击增加一次本地图片复核，不将图片发给模型。UIA provider 阻塞、受保护画面、最小化窗口、不同权限级别和安全桌面仍可能不可用。

### 1.5.0 的三批升级

| 升级方向 | 现在可以做什么 | 使用时的边界 |
|---|---|---|
| 等待与超时 | Wait 异步等待 1–60 秒，支持取消；WaitFor 在查询间释放桌面线程；跟踪超时后仍执行的 UIA 动作 | 超时不代表动作撤回；未决动作完成后须独立核对，再由原会话 acknowledge |
| 文件与授权 | 原子覆盖文本文件；物理输入和 UIA 统一派发检查；保留旧会话范围授权 | 1.7.0 的持续全自动见下方授权说明；文件范围和本机能力开关仍有效 |
| 文本范围 | 读取 TextPattern 文本/选区，按准确文本及 occurrence 或 unit/index/count 选择、替换、删除、追加 | 依控件能力；密码、只读、不支持 TextPattern 的控件明确拒绝；局部编辑先核对选区和原文，再读回 |
| 观察与性能 | 控件子树观察、已有目标批量刷新、事件触发 Watch、每个 frame 批量浏览器元数据 | 已有目标刷新不检查新增/移除控件；事件仅唤醒回读；UIA 缓存策略需按应用测量 |
| 窗口视觉 | HWND WGC、PrintWindow 与前台桌面裁剪；ROI、缩小图片、变化比较和未变图片省略 | 后台可观察不等于后台可点击；最小化、受保护画面和特殊 provider 不保证可用 |
| OCR 与组件 | Windows OCR/Tesseract 适配、词框、语言与依赖诊断；WinGet MCP 配套发现 | OCR 仍需包标识或本地引擎及语言；微软 File Explorer/Settings 未完成原生连接验收 |
| 部署与诊断 | full/ui-core/browser profile，doctor、connectors、完整静态清单；安装后校验模式及 Session 结果 | 静态清单按 SDK/profile 生成；不代表已注册 ODR、具备 MSIX 或 Agent Workspace |

本版保留全部兼容工具。64 项升级候选并未全部实施；尚未交付完整任务队列治理、全引擎 DPI/坐标统一、OmniParser、ODR 宿主适配、Agent Workspace 等工作，不将候选能力算作现成功能。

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

**1.9.10：一个“持续全自动 · 完全访问”开关，点击即生效。** 打开“设置 → 操作审批”并点击开关，无需额外保存、二次授权或待审请求。开启后 AI 可在当前 Windows 账户权限内访问本机文件与 HTTP(S) 互联网，并使用 PowerShell、注册表修改、进程管理等高风险操作；不再受项目工作目录和 `allow_r3` 开关限制。覆盖此安装实例所有连接客户端与应用，跨重连、重启持续生效，直到再次点击关闭。Windows 账户权限、UAC、操作员审批窗口保护、输入接管和取消机制仍有效；MCP 文件工具不能直接篡改签名审批存储。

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

OCR 实际识别尚未在当前验收机通过：该机无包标识、无 Tesseract 引擎。不要将组件探测或握手成功理解为具体应用任务已经完成。

## 安装指南

**从 1.9.13 或更早版本升级**。仓库改名后，请到新发行页手动下载并运行一次 `Actilo_1.9.14_setup.exe`。安装器会识别已有安装，迁移受管接入和设置。此后的版本会通过新的仓库地址检查更新。[GitHub Releases](https://github.com/CyanQX/Actilo/releases/latest)

安装器只处理同一项目 AppId、有效收据及确定目标的旧快捷方式和启动项，逐文件备份并校验；未知或已被个人修改的接入会中止迁移。MCP、Skill 和启动器随新版统一同步，失败不标记成功。恢复资料保存在管理器数据目录 `setup/transactions`，与原有配置/接入事务备份分开保留。

安装完成默认勾选“安装完成后启动 Actilo”和“创建桌面快捷方式”。首次成功显示管理面板后自动打开“本次重大更新”；按 Windows 用户和版本记录可见结果，之后不会再自动出现，“关于”仍可手动查看。

程序名为 `Actilo.exe`，MCP 名称、Skill 目录和命令为 `actilo`，环境变量使用 `ACTILO_` 前缀。手动维护的脚本和客户端配置请使用这些名称。安装器会将以往受管的 MCP、Skill 和状态迁移到 `~/.actilo` 对应的新版接入。升级使用已配置的数据目录，新安装默认使用 `%LOCALAPPDATA%\Actilo`。


### Windows x64 安装版与便携版

从 [最新正式 Release](https://github.com/CyanQX/Actilo/releases/latest) 下载对应版本，核对 [SHA256SUMS.txt](https://github.com/CyanQX/Actilo/releases/download/v1.9.14/SHA256SUMS.txt)。两种格式均包含管理器、Skill、MCP 服务、Python 运行时及依赖，不必另装 Python。当前页面功能对应 v1.9.14；请在发布页核对所下载资产的版本。

| 格式 | 文件与使用方法 | 数据位置 |
|---|---|---|
| [安装版下载](https://github.com/CyanQX/Actilo/releases/download/v1.9.14/Actilo_1.9.14_setup.exe) | `Actilo_1.9.14_setup.exe`；首次安装向导选择位置，后续更新显示进度页 | 新安装的服务数据在 `%LOCALAPPDATA%\Actilo`，已有安装沿用原数据目录；管理器设置在 `~/.actilo` |
| [便携版下载](https://github.com/CyanQX/Actilo/releases/download/v1.9.14/Actilo-PortableBundle-v1.9.14-x64.zip) | `Actilo-PortableBundle-v1.9.14-x64.zip`；完整解压后运行 Actilo.exe | 程序旁 data，保存配置、日志、备份、收据、运行时与审批数据 |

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

- **更新**：设置中“检查更新”发现版本后显示红点，用户点击“更新安装”才下载，先校验 SHA-256。安装版保留原位置；便携版保留 data，由独立助手替换、重启并验证，失败保留回滚副本。
- **升级接入**：更新管理器后检查受管接入是否也完成升级和验证；已运行的 MCP 进程需由客户端重连后使用新版本。
- **验证与修复**：右侧提供连接验证和修复；健康检查明确区分版本、工具清单、模式、Session 结果及可选组件状态。OCR 缺失只作单独提示。
- **备份与撤销**：支持预览备份恢复、撤销安装批次；后续个人修改或共享引用存在时报告冲突，不强行覆盖。
- **卸载**：从独立卸载窗口选择具体客户端接入，保留其他配置与仍被引用的运行时。

管理器保留固定三面板布局、浅白/暖色护眼/深色/跟随系统主题、独立日志背景、常规/玻璃拟态视觉强度、真实任务进度及六个离线“关于”页面。界面图是实拍，版本与接入是否更新以程序内真实验证结果为准。

### 源码运行

需要 Windows、Python 3.12+、Git 和 [uv](https://docs.astral.sh/uv/)。在项目目录执行：

```powershell
git clone https://github.com/CyanQX/Actilo.git
cd Actilo
uv sync --frozen --extra browser --extra capture --extra ocr
uv run --frozen --extra browser --extra capture --extra ocr actilo doctor
uv run --frozen --extra browser --extra capture --extra ocr actilo serve
```

`serve` 默认使用 stdio，终端等待客户端连接属于正常行为。WGC 可选依赖当前限 Windows x64，OCR 不会自动安装外部引擎和语言。

将上面同步完成的项目 `.venv\Scripts\actilo.exe` 作为自定义客户端的 command，参数为 `["serve"]`；精简接入改为 `["serve","--profile","ui-core"]`。Skill 可从仓库 skills/actilo 复制到客户端 Skill 目录。通过管理器安装的用户无需自行编辑配置。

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
| 更新后 Python DLL 无法加载 | 下载 1.9.10 或更新版安装包覆盖安装，保留完整运行目录；新版更新、审批与原生辅助进程均隔离旧打包器环境 |
| 已安装接入显示版本不同 | 安装新版或重新打开新版管理器会自动同步；如提示冲突，查看安装日志并用智能修复核对个人改动 |
| 已勾选仍反复弹审批 | 更新到 1.7.0 后，在设置中点击“持续全自动 · 完全访问”，确认 Session 的 automatic/installation 状态；旧 EXE 和旧范围授权仍有会话/时限约束 |
| 返回 TARGET_STALE / FOCUS_MISMATCH | 重新观察准确窗口；确认前台、窗口位置、进程及控件仍对应目标，避免重放旧坐标 |
| 返回 ACTION_IN_PROGRESS | 先查询 Session.pending_action，等待完成并独立核对，再由原会话 acknowledge |
| 网页子资源或跳转被拒绝 | 核对实际 origin 与独立网络授权；表单/子资源 HTTP 重定向目前受限，不自动重放 POST |
| OCR 不可用 | doctor 查看真实包标识、绑定、引擎和语言；缺条件时继续使用截图或语义工具 |
| 找不到微软原生 connector | 以本机 ODR/原生宿主实际发现结果为准，不能仅依据 Windows 构建号判断可用 |
| 特殊应用看不到控件 | 可尝试窗口 Visual；不能保证游戏、自绘界面、远程桌面、管理员应用和保护内容 |

Windows 11 是当前本地验收平台。Win32 与 WPF 专用夹具、浏览器协议和两代 SDK 已有回归；Windows 10、物理混合 DPI 多屏、所有输入法及第三方客户端/Office 组合没有完整验收承诺。性能基准按应用测量，缓存减少往返不一定降低总耗时。

反馈问题时附程序版本、工具、状态码和复现步骤，先去除凭证、输入正文、业务文件和个人信息。GitHub 发布页提供校验值及构建验证记录；完整日志可能含本机路径，请核对后再共享。政策与联系信息见管理器“关于”，联系邮箱为 jingyanx2@gmail.com。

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
| `Terminal` | 普通权限 PowerShell / pwsh / CMD 执行及客户端独立交互式会话；有界 stdout/stderr、退出码、取消和超时 |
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
