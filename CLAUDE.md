# 开发说明

面向贡献者的简要说明。用户文档只有 [README.md](README.md)。

## 环境与常用命令

```powershell
uv sync --frozen --extra dev --extra installer --extra browser --extra capture --extra ocr
uv run --frozen --extra dev --extra installer --extra browser --extra capture --extra ocr pytest
uv run --frozen --extra dev ruff check src tests scripts installer
```

同一环境后续 `uv run` 使用相同 extras，避免 uv 反复重装依赖。构建另需 `--group build`。

## 目录结构

| 路径 | 职责 |
|---|---|
| `src/windows_mcp/tools/` | MCP 工具注册（`declare_tool`），薄封装，不含业务逻辑 |
| `src/windows_mcp/engine/` | 会话、动作/观察路由、授权流程、校验与待确认动作 |
| `src/windows_mcp/desktop/` | UIA 元素注册表、输入、截图、虚拟桌面、闪光叠加层 |
| `src/windows_mcp/tree/` | UIA 树遍历、缓存请求、IA2、元素预算 |
| `src/windows_mcp/infrastructure/` | 策略门、授权、信任/审批存储、认证/OAuth、配置、审计、遥测 |
| `installer/` | 管理器/安装器（PySide6）与事务式安装逻辑 |
| `scripts/` | 构建、分发校验与冒烟脚本 |

## 约定

- 工具失败应**抛出异常**（`isError=true`），不要返回 `"Error: ..."` 字符串；见 `tests/test_iserror_compliance.py`。
- 写配置/状态文件使用「临时文件 + `os.replace`」原子写入；TOML 字符串一律经 `json.dumps` 转义（Windows 路径含反斜杠）。
- 所有 UIA/COM 调用只在 `wmcp-desktop` 线程执行；该线程为 MTA，不要在其上调用 `CoInitialize`（STA）。
- 策略判定失败时默认拒绝（fail-closed）；修改授权相关逻辑必须同时补充 `tests/test_scoped_policy.py` 一类的回归测试。
- 项目声明的是**非提权上限**，不要在文档或代码里暗示存在 OS 级沙箱。

## 真实桌面测试的安全边界

默认测试**不会**发送真实桌面输入。只有显式设置 `WINDOWS_MCP_DESKTOP_TESTS=1` 才会运行 `tests/desktop`：

```powershell
$env:WINDOWS_MCP_DESKTOP_TESTS = "1"
uv run pytest tests/desktop -v
```

- 测试在专用的 Win32 夹具窗口（置顶，2 分钟后自动关闭）内操作；调用工具前会校验每个原始坐标都属于夹具进程。
- 键盘类工具只有在夹具窗口位于前台时才会输入。
- 测试使用独立的审批/信任/审计存储，不会复用用户的授权数据。
- 运行期间请勿触碰鼠标键盘（约一分钟）。可加 `--fixture-cursor` 临时把指针限制在夹具窗口内。
