# Actilo 1.3.920 的 Claude Windows 发行验证

本次使用 Windows 11 x64 的非提权交互会话。工作区起始 HEAD 为 `a7eb62167316b86ae338071a17939a162e95b5a9`。开始时有 163 项已有改动，按 Git 对象比对后，工作文件与扫描基线 `8500f0b9cfcd6e8d0cf23dfa7e419ae7da16c70e` 一致。原来的独立安装器、Manager、根插件以及 full profile 仍供原有集成使用。Directory 提交路径为 `plugins/claude-directory`。

## 构建与复验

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

## 单独 Windows 账号的复验

把产物和 `scripts/Test-ClaudePackage.ps1` 复制到没有安装开发工具的 Windows x64 标准账号。以下命令仅使用系统 PowerShell 和产品自身的运行库。开发机上同样可以运行。无人值守测试用例只操作自己创建的原生测试窗口。

```powershell
./scripts/Test-ClaudePackage.ps1 -Mcpb ./Actilo-1.3.920-windows-x64.mcpb
./scripts/Test-ClaudePackage.ps1 -Directory ./claude-directory
```

要验证操作员亲自批准，在开发验证命令末尾添加 `--human-review`，在标记的窗口中核对测试动作，选择 **Approve once**。Claude Desktop 端需在专用测试配置中侧载 MCPB，打开空白记事本文档，在普通聊天中请求观察、输入临时短语并读回。记录客户端版本、会话类型、安装与更新结果。网页版 Chat 的 Directory 本地 MCP 支持范围以平台矩阵为准。[平台矩阵](https://claude.com/docs/plugins/platform-support)
