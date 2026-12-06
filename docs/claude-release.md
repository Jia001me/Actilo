# Actilo 1.3.920 的 Claude Windows 发行验证

## Claude Directory 源码候选

`actilo-claude` 分支的 `plugins/claude-directory` 提供同一套 **ui-core** 实现。源码、启动命令、审批、截图助手和工具声明一同进入提交。用户在 Windows x64 上用 Node.js 22 或更高版本，显式运行包内的 `node install-runtime.cjs`。安装器只请求 `RUNTIME.json` 与 `requirements.lock` 中来自 Python Software Foundation、PyPI 和 Microsoft Visual Studio 下载服务的固定第三方工件。在解压或安装前验证工件哈希，完成后原子启用该插件目录内的运行依赖。Microsoft app-local DLL 从官方固定 VSIX 中提取并逐个校验。源文件包随附 Microsoft 可读许可和 Wheel 许可索引。正常启动和 MCP 调用无需联网安装或升级，独立版的授权、配置和 MCPB 安装流程沿用原实现。

在 Windows 标准用户环境中构建和复验时，从仓库根运行以下命令。验证程序在临时配置和受控的 PATH 中使用 Node.js 安装依赖，运行真实 stdio 和 Windows 测试。先安装构建依赖和 Node.js，在 `--claude-code` 后提供本机 Claude Code 的可执行文件路径。

```powershell
$env:UV_PROJECT_ENVIRONMENT = 'build/claude-venv'
uv sync --locked --python 3.12.14 --group build --extra dev --extra installer --extra browser --extra capture
$python = (Resolve-Path build/claude-venv/Scripts/python.exe).Path
& $python scripts/build_claude_directory.py
& $python scripts/check_claude_directory_size.py --ref HEAD --output dist/claude/directory-size.json
git -c core.autocrlf=false archive --format=zip --prefix=claude-directory/ -o dist/claude/Actilo-Claude-Directory-1.3.920-source-windows-x64.zip 'HEAD:plugins/claude-directory'
& $python scripts/verify_claude_distribution.py plugins/claude-directory --claude-code $cli --output dist/claude/directory-windows-test.json
```

体积检查读取指定提交的完整 Git ZIP。验证门槛为插件单文件小于 5 MiB、整库 ZIP 小于 50 MiB、解包小于 256 MiB、文件和目录总数小于 10,000。验证工作区改动时先提交本地候选。Directory 对可执行依赖、不可直接追踪的启动命令和 256 KiB 以上非图片文件还有独立的人工审阅规则。四个 Microsoft 可再发行组件使用固定 VSIX 来源，保留签名与字节。[Claude 官方预检规则](https://claude.com/docs/plugins/pre-submission-checklist#repository-and-folder-layout)

| 来源预检项目 | 当前候选的证据 |
|---|---|
| 单文件和整库体积 | 发布包保留可读 Actilo 源码和完整许可。四个 app-local DLL 保持原字节。第三方 Windows ABI 安装依赖从精确的锁定地址取得。以 `check_claude_directory_size.py` 和 Portal 来源验证分别确认。 |
| 启动命令和启动时安装 | Manifest 使用 `node` 运行随包提供的 `server/start.cjs`。只有用户启动 `install-runtime.cjs` 时安装依赖。缺少依赖时启动会显示错误并退出。 |
| 数据边界 | 安装与启动子进程均使用系统白名单。源码审批、工具授权、数据目录及遥测设置由同一套 Actilo 运行政策处理。Windows 验证给 Node 入口注入合成凭据，直接检查服务和截图助手的进程环境。 |
| 分发资格 | 源码候选需要 Windows 上的本地 MCP 权限和 Directory Verified，以上更改可供 Anthropic 审阅。 |

## 原自包含候选的历史记录

以下是旧候选和 MCPB 的验证记录。Directory 历史结果对应当时的自包含版本。相应的旧构建命令在对应 Git 提交复现。

本次使用 Windows 11 x64 的非提权交互会话。工作区起始 HEAD 为 `a7eb62167316b86ae338071a17939a162e95b5a9`。开始时有 163 项已有改动，按 Git 对象比对后，工作文件与扫描基线 `8500f0b9cfcd6e8d0cf23dfa7e419ae7da16c70e` 一致。原来的独立安装器、Manager、根插件以及 full profile 仍供原有集成使用。Directory 提交路径为 `plugins/claude-directory`。

### 原 Windows 自包含候选构建

在 Windows x64 的普通用户桌面会话中，从仓库根运行以下 PowerShell 命令。构建机使用 Git、uv、Node 和 npm。测试账号可以使用单独的临时数据目录。打包器使用官方 MCPB CLI 2.1.2。

```powershell
$env:UV_PROJECT_ENVIRONMENT = 'build/claude-venv'
uv sync --locked --python 3.12.14 --group build --extra dev --extra installer --extra browser --extra capture
$python = (Resolve-Path build/claude-venv/Scripts/python.exe).Path
& $python scripts/build_claude_mcpb.py
& $python scripts/verify_claude_distribution.py dist/claude/Actilo-1.3.920-windows-x64.mcpb --output dist/claude/mcpb-windows-test.json
& $python scripts/build_claude_directory.py --prototype-only
& $python scripts/verify_claude_distribution.py build/claude-prototype --output dist/claude/source-prototype-windows.json
& $python scripts/build_claude_directory.py --from-prototype build/claude-prototype
npm.cmd install --prefix build/claude-tools --no-audit --no-fund @anthropic-ai/claude-code@2.1.337
$cli = (Resolve-Path build/claude-tools/node_modules/@anthropic-ai/claude-code-win32-x64/claude.exe).Path
& $python scripts/verify_claude_distribution.py plugins/claude-directory --claude-code $cli --output dist/claude/directory-windows-test.json
& $python -m pytest -q tests --ignore=tests/desktop
./scripts/release_gate.ps1 -PythonPath $python -Speed balanced -OutputPath dist/claude/desktop-regression.xml
```

两条产品路径共用 `src/actilo`。MCPB 包含完整的冻结目录，使用 `${__dirname}/runtime/Actilo.exe --serve --profile ui-core`。Directory 使用固定的包内 CPython 3.14.7 x64，以 `-I -B` 运行 `server/entry.py serve --profile ui-core`。其 `._pth` 只列出包内路径。运行依赖来自根 uv.lock 中匹配目标 ABI 的 wheel，`requirements.lock` 列出精确来源和哈希。依赖在构建时安装。启动、审批和截图期间都使用包内实现。

每份产物的 `SOURCE.json` 给出版本和核心摘要，`SHA256SUMS` 列出包内文件。MCPB 另有整包 SHA-256，构建器会将官方打包结果逐文件与 staging 字节比较。冻结程序运行资源目录使用唯一标识，重复构建的归档摘要可能不同。Directory 保留第三方许可及索引、编译扩展、OpenCV、NumPy 和 CPython 运行库。编译组件和包大小仍需 Directory 决定是否接收。

两份产物均附带 Visual C++ 14.51.36247.0 的 x64 CRT 和 OpenMP。构建时校验来自 VS 2026 可再发行目录的四个 DLL，`PE-IMPORTS.json` 记录每个 EXE、DLL、PYD 的常规和延迟导入，许可原件和来源记录在 `THIRD_PARTY` 下。目录版移除了开发用的 PythonWin IDE、服务安装程序和 FastMCP 客户端配置命令，保留 Actilo 的 Windows 审批和截图实现。[Microsoft 可再发行组件清单](https://learn.microsoft.com/en-us/visualstudio/releases/2026/redistribution)

### 原自包含产物的单独 Windows 账号复验

把产物和 `scripts/Test-ClaudePackage.ps1` 复制到没有安装开发工具的 Windows x64 标准账号。以下命令仅使用系统 PowerShell 和产品自身的运行库。开发机上同样可以运行。无人值守测试用例只操作自己创建的原生测试窗口。

```powershell
./scripts/Test-ClaudePackage.ps1 -Mcpb ./Actilo-1.3.920-windows-x64.mcpb
./scripts/Test-ClaudePackage.ps1 -Directory ./claude-directory
```

要验证操作员亲自批准，在开发验证命令末尾添加 `--human-review`，在标记的窗口中核对测试动作，选择 **Approve once**。Claude Desktop 端需在专用测试配置中侧载 MCPB，打开空白记事本文档，在普通聊天中请求观察、输入临时短语并读回。记录客户端版本、会话类型、安装与更新结果。网页版 Chat 的 Directory 本地 MCP 支持范围以平台矩阵为准。[平台矩阵](https://claude.com/docs/plugins/platform-support)

### 原自包含产物的验证记录

| 验证 | 环境与结果 |
|---|---|
| MCPB 构建和结构 | 官方 CLI 2.1.2 校验并打包。归档含 1,111 个文件，99,883,759 字节。构建器逐文件复核归档。冻结源码校验覆盖 130 个模块。结果记录在包内 `SOURCE.json`、`SHA256SUMS` 和 `PE-IMPORTS.json`。 |
| 两份产物的 Windows 功能 | Windows 11 x64，普通权限，实验目录和目标窗口包含中日文及空格。均通过实时初始化和 12 项工具对照、UI Automation 读写与独立复读、PrintWindow 和 WGC 截图、受保护审批窗口、关闭拒绝、会话取消后废止批准和拒绝重放。自动化验收在临时配置内走签名存储的正向决策路径。OCR 可用性探测明确返回缺依赖。 |
| 进程与数据隔离 | 独立 Actilo 和插件并发连接，验证双方看到同一桌面协调锁。预置的独立版 full access 对插件无效，原授权记录哈希一致。移至新路径后启动、移除测试文件后，插件授权存储仍在原位置。退出时捕获子进程已回收。 |
| Directory 客户端 | Claude Code 2.1.337，临时配置，`plugin validate --strict` 通过。用 `--plugin-dir` 加载后，`mcp list` 显示已连接到包内解释器。报告保留 CLI 输出和平台建议。 |
| Claude Desktop 侧载与普通聊天 | 操作员在 18.35363.2 侧载并启用了 Actilo 1.3.920。扩展管理器显示 12 个工具和 All requirements met，已安装 EXE 的哈希与归档一致。普通聊天通过 Observe 读到了临时 Win32 测试窗口的 Name 编辑框，RequestApproval 打开了原生审批窗口。首次误用纯画布夹具，换成带原生编辑框的版本后复验成功。两次审批均等待五分钟后到期，测试短语没有写入。人工批准后的 Claude Desktop 写入与独立读回待验，本地 stdio 功能验收已覆盖写入、读回和一次性授权。 |
| 无开发工具的启动命令 | PowerShell 7 按只提供系统目录的 PATH 启动两个归档运行时，均通过 12 工具和 native probe。宿主预装工具仍然存在，独立干净 Windows 镜像待测。宿主 Windows PowerShell 5.1 的执行策略阻止运行脚本。 |
| 源码回归 | Ruff 通过。非桌面 pytest 1,326 通过，1 跳过。Balanced 真实桌面回归 47 通过，1 跳过，因为没有排除测试窗口的既有光标限制。测试观察到外部鼠标输入时，前两轮按接管规则取消，保留首次和重跑的 XML。独立的拖动中断回归通过。 |
| 独立 Actilo | 原 Manager 构建的冻结校验通过，核对 173 个模块和 12 个政策页面。32 工具 stdio、普通权限的 PowerShell、CMD、pwsh、进程超时清理和提权拒绝通过。与桌面功能测试串行复验，排除了同机并行时出现的 `DESKTOP_BUSY`。 |
| Portal | 已在 Developer Portal 对 `Jia001me/Actilo` 的 `actilo-claude` 分支、`plugins/claude-directory` 路径执行来源验证。Portal 取到该来源后以 **A file is too large** 终止预检，指出单文件 5 MiB 上限。安全扫描、人工审核和发布仍待执行。 |

机器可读证据在 `dist/claude`。重点文件为 `mcpb-windows-test.json`、`desktop-client-acceptance.json`、`source-prototype-windows.json`、`directory-windows-test.json`、`standalone-interop.json`、`unit.xml` 和 `desktop-regression-uninterrupted.xml`。两份产物的共同源码提交为 `bfc5fc0d71f654142dbd6833da4de2676a3ff9e9`，Claude 发布分支为 `actilo-claude`。便携 ZIP 解压后的插件路径仍为 `plugins/claude-directory`，归档的 4,722 个文件已逐一与工作目录核对字节。

### 原 Directory 来源验证的大小限制

正式来源验证读取了正确的分支和目录。提交 `e046592` 的插件包含以下八个超过 5 MiB 的文件。

| 插件相对路径 | 字节 |
|---|---:|
| `runtime/packages/cv2/cv2.pyd` | 86,293,504 |
| `runtime/packages/cv2/opencv_videoio_ffmpeg500_64.dll` | 30,876,160 |
| `runtime/packages/numpy.libs/libscipy_openblas64_-b788215d9d47792bcba3a2e2a7114320.dll` | 20,405,760 |
| `runtime/packages/cryptography/hazmat/bindings/_rust.pyd` | 9,907,712 |
| `runtime/packages/PIL/_avif.cp314-win_amd64.pyd` | 7,890,432 |
| `runtime/python314.dll` | 6,785,760 |
| `runtime/libcrypto-3.dll` | 6,242,552 |
| `runtime/packages/pydantic_core/_pydantic_core.cp314-win_amd64.pyd` | 5,261,824 |

同一提交用 `git archive --format=zip` 打包的整库为 98,321,774 字节（93.77 MiB），Git 文件内容合计 268,619,829 字节（约 256.18 MiB）。官方预检要求整库压缩归档小于 50 MiB、解包小于 256 MiB，且插件单文件小于 5 MiB。超过这些限额会在人工审阅之前停止。组织 Verified 是本地 MCP 的另一个发布条件。Windows 自包含产物仍可用于本地安装和功能测试。Directory 版需要 Anthropic 接受符合限额的依赖交付方式，才能进入后续扫描。[官方预检的硬性限制](https://claude.com/docs/plugins/pre-submission-checklist#repository-and-folder-layout)

### 原截图 finding 对照

原截图显示 3 项阻断、10 项标为将被拒绝的发现、6 项警告，并附若干信息项。下表按当时显示的类别记录。折叠条目的具体路径和行号需从 Portal 展开保存。下表列出的源码位置来自本次本地审计。

| 截图 finding | 改动和本地证据 | Portal 待确认 |
|---|---|---|
| 无法确认执行代码，`.claude-plugin/plugin.json` 的 `actilo_executable` | 新目录 manifest 固定指向包内解释器，以及参数数组中的 `server/entry.py`。入口绑定同包可读源码。两个样包的实时 stdio 和 Claude Code 连接已验证。根 manifest 继续供原独立集成使用，提交改用子目录。 | 确认验证的是新路径和新提交，核对技术阻断是否消除。 |
| 仅 Verified 组织可提交本地 MCP | Directory 的能力依赖真实 Windows 本地 stdio。 | 选中正确组织并确认 Directory Verified。 |
| 非允许列表文件仅接受 Verified 组织 | 从专用目录提交。目录只生成运行源码、实际依赖、文档、图标、许可及校验。核心和编译依赖按原格式交付。 | Verified 以及编译文件的人工审批。 |
| 图片或字体可能执行，截图定位根 `manifest.json` | 新目录唯一插件图标在 `.claude-plugin/icon.png`。启动链是 Python EXE 和 Python 文件。根 MCPB manifest 保留在仓库外层。 | 展开原命中路径，若新报告仍报图标，提交 manifest 路径及 PE 清单解释。 |
| 可能使用用户计算机凭据，5 项拒绝和 2 项警告 | `src/actilo/claude_runtime.py` 在 MCP SDK 导入前筛选环境，`infrastructure/process_env.py` 为助手复用系统变量清单，`powershell/service.py` 在插件模式跳过注册表环境补齐，App 子进程使用同一白名单。原 `installer/backend.py` 的客户端管理、Actilo 管理 CLI、独立上报客户端与 FastMCP 安装 CLI 均未纳入 Directory 运行路径。两种产物都用合成环境和信任状态复测，并且没有发现读取原独立版授权。 | 原截图缺少 7 个子项的路径和行号。逐项对照新报告中的真实命中；项目旧版集成和 SDK 的可选模块需说明是否运行可达。 |
| `scripts/verify_setup_source.py` 代码不可读 | 文件保留在工程构建链，比对 PyInstaller 提取的 code object 和当前源码编译结果。目录包没有这份脚本。冻结包的源码验证结果仍随包附带。 | 如在提交范围外仍被标记，说明它是构建校验，提供 Git 路径和验证记录。 |
| 验证器无法检查文件或下载内容，2 项 | 目录内实际提供 81 个哈希锁定的 Windows wheel 的文件、CPython 和原生组件，带来源、许可、PE 导入表与归档清单。生成目录有 4,722 文件、262,585,472 字节。43 文件超过 256 KiB，138 个为 EXE、DLL 或 PYD。最大文件是 OpenCV 的 `cv2.pyd`，86,293,504 字节。 | 本方案超过官方文件数和文件大小门槛，含编译组件和 stdlib ZIP，需要 Anthropic 决定能否接收。 |
| MCP 服务器命令未被读取，截图定位 `mcpServers.actilo.args` | 固定解释器和源码路径均以 `${CLAUDE_PLUGIN_ROOT}` 起始，实参为字面数组，成功由 Claude Code 解析和启动。 | 目录自动验证可能仍无法顺着原生解释器检查代码，请审阅该 PE 和启动文件。 |
| 下载后运行，4 项 | 包内无需联网拿代码。构建机验证 PSF 归档和 wheel 哈希后打包。Manager 的运行时自行更新，以及发行构建下载脚本，均不在插件内。 | 展开每个下载命中，核对是仓库外围构建路径、依赖内未用功能，还是实际服务调用。 |
| 图标未放在标准位置 | `.claude-plugin/icon.png` 和 manifest 路径一致。Claude Code 本地结构验证通过。 | 复核目录预览。 |
| 服务 env 名称 | 新 manifest 没有 `env` 或凭据用户选项。插件入口配置 FastMCP/OTel 关闭状态，Actilo 运行模式禁用原可选遥测并移除发送客户端。 | 核对新报告；Claude 主机对工具结果的处理独立披露于 `PRIVACY.md`。 |
| 本地 MCP 不在 claude.ai Chat 上 | Claude Code 已实连。普通 Claude Desktop 聊天用单独的 MCPB。 | 网页 Chat 及不同 Cowork 会话的支持范围，以实际客户端和平台矩阵为准。 |

官方预检对编译文件、过大文件、文件总数以及不可追踪的启动链设有人工保留条件。截图中的账号资格门槛继续适用。CLI 的结构结果由本地执行得出。[Directory 预检](https://claude.com/docs/plugins/pre-submission-checklist) · [Plugin manifest](https://code.claude.com/docs/en/plugins/manifest-reference) · [MCPB 规范](https://github.com/modelcontextprotocol/mcpb/blob/main/MANIFEST.md)

## 后台最小清单

1. 在 Developer Portal 的 Submissions 核对组织。需要资格时，打开 **Help and appeals → Request verified**，按页面提交付费计划和已证明域名。组织资格由 Anthropic 人工决定。[组织资格](https://claude.com/docs/directory/publish)
2. 来源使用 `Jia001me/Actilo`、`plugins/claude-directory` 和 `actilo-claude` 三个字段。以最新提交重新运行来源验证。调试期关闭自动发布。若当前条目仍为草稿就修改路径，已提交的条目按官方流程另建正确路径的条目。[提交和验证](https://claude.com/docs/plugins/submit)
3. 对新提交执行 **Re-validate**，保存展开后的 finding 和安全扫描结果。将 `SOURCE.json`、`RUNTIME.json`、`requirements.lock`、`PE-IMPORTS.json` 和第三方许可供人工审核。确认审核及发布状态后再公开。
