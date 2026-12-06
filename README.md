<div align="center">
  <h1>Actilo 1.3.920</h1>
  <p>Inspect Windows applications, act through MCP, and verify the result.</p>
</div>

**English** · [日本語](README.ja.md) · Maintainer [Jia001me](https://github.com/Jia001me)

[![Tests](https://github.com/Jia001me/Actilo/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/Jia001me/Actilo/actions/workflows/test.yml)
[![Windows EXE setup](https://github.com/Jia001me/Actilo/actions/workflows/setup.yml/badge.svg?branch=main)](https://github.com/Jia001me/Actilo/actions/workflows/setup.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE.md)

**Windows x64** · [Installer][setup] · [Portable ZIP][portable] · [SHA-256 checksums][sha256] · [Latest release][release]

[Manager](#manager) · [Install](#install) · [Claude Code plugin](#claude-code-plugin) · [Capabilities](#capabilities) · [Tools](#tools) · [Changelog](CHANGELOG.md) · [Advanced reference](skills/actilo/references/advanced.md)

## Manager

![Actilo manager in English, with client selection and three overview cards](assets/manager.png)

The Fluent manager lists supported clients and their installation status. Its overview cards open installation details, Skill and MCP repair, and connection verification. The footer shows the selected clients and available actions. A narrow window stacks the client list above the overview.

The installation wizard offers English and Japanese. The manager uses Japanese on Windows with a Japanese display language and English elsewhere. Set `ACTILO_UI_LANGUAGE` to `en` or `ja` before launching to override the manager language. Appearance settings support light, dark and system themes, a separate log background, and reduced motion.

## Install

![The Actilo Setup language selector](assets/setup-language.png)

| Distribution | Start here | Local data |
|---|---|---|
| Installer | Run [Actilo_1.3.920_setup.exe][setup] and select an installation directory | New installations use `%LOCALAPPDATA%\Actilo` for service data and `~/.actilo` for manager settings. Existing installations retain their data directory. |
| Portable | Extract the entire [portable ZIP][portable], then run `Actilo.exe` | The adjacent `data` directory contains settings, logs, backups, receipts, runtime files and approvals. |

To verify a download, run `Get-FileHash -LiteralPath <file> -Algorithm SHA256` and compare the digest with the [release checksum file][sha256].

Keep `Actilo.exe`, `Actilo.bundle.json` and the `_runtime-…` directory together. The installer defaults to a writable `D:\Actilo` if suitable, otherwise `%LOCALAPPDATA%\Programs\Actilo`. Supported existing installs keep their location. The installer runs per user and accepts spaces and Unicode in the chosen path. Removing the manager through Windows Settings leaves managed client integrations and personal data. Remove the integrations in Actilo before uninstalling if you want to remove them too.

The portable package uses `Actilo.portable.json` to locate its adjacent data directory. Uninstall its managed client integrations before moving it. Encrypted approval data is readable by the original Windows user.

### Connect a client

1. Launch Actilo and select one or more detected clients in the manager. Clients already integrated show a status indicator.
2. Choose **Install Skill + MCP**, review the paths and changes, then confirm. The manager checks the actual stdio connection, the reported version, all 32 tools and `Session` readiness.
3. Restart the client or open a fresh session. Verify that its tool list includes Actilo, then start by observing a specific window.
4. To configure a custom client installation path, use **Settings → Advanced** and verify the path before saving.

| Client | Default Skill location | MCP configuration |
|---|---|---|
| Claude Code | `~/.claude/skills/actilo` | `~/.claude.json` |
| Codex desktop | `~/.agents/skills/actilo` | `~/.codex/config.toml` |
| DeepSeek Harness | `~/.dsh/skills/actilo` | `~/.dsh/cordis.patch.yml` |
| Gemini CLI | `~/.gemini/skills/actilo` | `~/.gemini/settings.json` |
| Zcode | `~/.zcode/skills/actilo` | `~/.zcode/cli/config.json`, under `mcp.servers` |
| Trae | `~/.trae-cn/skills/actilo` or `~/.trae/skills/actilo` | Existing international, regional or SOLO configuration, or `%APPDATA%\Trae CN\User\mcp.json` |

`~` is the current Windows user's home. DeepSeek CLI and desktop share Harness Home. The manager integrates with the Codex desktop app. Older managed OpenCode integrations can still be repaired or removed. See the [reference](skills/actilo/references/advanced.md) for custom client homes and adapter details.

### Update, repair or remove

- Use the latest installer on this page to update an existing 1.2.919 installation or repair 1.3.920. The wizard retains its installation directory. The manager uses this repository's release feed and verifies the SHA-256 digest. Version `1.3.920` sorts below historical `1.9.14`.
- Installation or the next manager launch synchronizes integrations it already manages. Restart connected clients after installing. Custom changes, external entries and uncertain references are preserved for review in **Smart repair**. A failed managed operation rolls back from its transaction snapshot.
- Use **Verify connection** to check the service version, tool list, profile and readiness. Optional OCR availability is reported separately.
- Preview restores or undo an installation batch through the manager. The manager reports later edits and shared references before applying changes. To remove a particular integration, choose it in the manager's uninstall dialog.

## Claude Code plugin

For the self-contained Windows x64 Directory edition, use the local plugin in
`plugins/claude-directory`. It includes CPython, native libraries and its own human review window.
For ordinary Claude Desktop chats, install the Windows MCPB from your local release build.
Both use the same ui-core service and keep approvals in separate per-user stores.
The following instructions apply to the original standalone integration at the repository root.

The plugin uses a local installation of Actilo on Windows. It exposes the `ui-core` profile over stdio and uses the packaged executable you select. It supplies the Actilo skill and opens no inbound network port. Run Claude Code under your ordinary Windows user account.

1. Install Actilo, or extract the portable package completely. For plugin use, keep only one Actilo integration in Claude Code. If you previously installed Actilo into Claude Code through the manager, remove that integration from the manager first.
2. Clone this repository and load it locally. Use a current Claude Code release that supports `userConfig` and MCP plugin validation.

```powershell
git clone https://github.com/Jia001me/Actilo.git
cd Actilo
claude plugin validate --strict .
claude --plugin-dir .
```

3. When prompted, select the full path to your `Actilo.exe`. In Claude Code, check `/mcp` for the plugin's Actilo server. Ask Claude to identify a window before attempting an action.

The plugin starts the chosen Windows executable with the `ui-core` profile. Its configuration and settings are documented in the [Claude Code manifest reference](https://code.claude.com/docs/en/plugins/manifest-reference).

## Capabilities

### Observe, act and verify

- Use `Observe` or `Find` to get current semantic targets. `Snapshot` can return a window tree, scroll areas and optional screenshot. Refresh rereads known targets, and Watch rereads affected controls after events with a bounded fallback.
- `Execute` prefers available UI Automation patterns in semantic mode. `mode="physical"` sends native mouse or keyboard input. `actilo serve --interaction-mode pointer` makes compatible automatic clicks prefer the native mouse. Targeted input rechecks the window, target and hit before acting. Coordinate clicks keep the given coordinates and can report nearby candidates.
- Check `expected` or call `Verify` to independently confirm a result. `VERIFIED` means the specified condition was observed. `DISPATCHED_UNVERIFIED` means the input or provider call was dispatched. A person using the mouse or keyboard can take over and cancel ongoing gestures. Review the result before explicitly resuming.
- Choose `careful`, `balanced` (default), `fast` or `turbo`. Precedence is `--speed`, `ACTILO_SPEED`, then `[interaction] speed`. Use `actilo serve --speed fast` to override the preset for one launch.

```text
Observe(window="Unique title of the target window")
Execute(target="ID returned by Observe", action="set_value", value="Desired value")
Verify(expected={"kind":"element_state","target":"ID returned by Observe","state":{"value":"Desired value"}})
```

These examples are MCP calls. Read the tool schema in your client for the accepted fields. When a sensitive or irreversible action has been dispatched, check the result before trying it again.

### Profiles and capture

| Profile | Tools | Use |
|---|---:|---|
| `full` | 32 | All supported desktop tools and compatibility endpoints |
| `fast` | 13 | Snapshot, Find, Act, Click, Type, Move, Scroll, Shortcut, Wait, App, Clipboard, Session, RequestApproval |
| `ui-core` | 12 | Observe, Execute, Verify, Watch, Session, RequestApproval, Visual, DisplayInventory, App, Wait, WaitFor, Find |
| `browser` | 5 | Browser, Observe, Session, RequestApproval, Wait |

`--profile` selects the exposed surface. `--tools` and `--exclude-tools` can narrow it further. Grants and the Windows access token still govern execution.

- **Text** · Read `detail="text"` or `detail="selection"`. Execute can select, replace, delete and append text through supported controls. An occurrence index starts at 1 when a text match is ambiguous.
- **Visual** · HWND Windows.Graphics.Capture and PrintWindow can read a window and issue a fresh reference. Pixel-sensitive actions recheck the point and window before pressing. `region` uses unscaled capture pixels. `previous_target` and `only_if_changed` can avoid sending identical image data. Re-observe after movement, resizing, occlusion or expired references.
- **Browser** · The Browser tool opens an independent Playwright profile and supports pages, frames, forms and dialogs. The network policy checks navigation and each eligible redirect or resource. It does not expose a user's personal browser cookies or an arbitrary JavaScript or CDP endpoint.

The x64 build carries WGC and Windows OCR bindings. OCR also requires supported package identity and an installed language pack. Tesseract requires a local executable and language data. WinGet discovery and `connectors --probe` test initialization and `tools/list`. File Explorer and Settings discovery depends on the actual native host. The tools do not install WinGet packages during a probe.

### Local authorization

Actilo uses the Windows user's existing permissions. The native token check refuses elevated or unverifiable sessions. In **Settings → Operation approvals**, the local operator can enable **Always automatic · full access** for the current installation and all clients connected to it. This permits file, network, terminal and registry actions supported by the service within the ordinary account's permissions. It persists until revoked. Previous schema 2/3 authorization retains its original scope during upgrades; full access requires a separate local decision.

With full access disabled, protected operations may require exact, single-use local approval or a matching existing grant. Files follow `workspace_roots`. HTTP(S) grants cover the approved scheme, host and port; private destinations are blocked unless an applicable authorized mode permits access. Credentials embedded in URLs are rejected. The approval UI cannot be operated by Actilo tools. Installed and portable instances store separate approvals. `Session.full_access`, `trust_scope` and `actilo trust --revoke` expose and revoke the appropriate state.

The service runs terminal commands in an owned Windows Job and verifies that its processes remain non-elevated. `Terminal` returns bounded stdout and stderr, exit status, encoding and cancellation state. The per-stream cap is 256 KiB. `wt.exe` is a GUI host, operated through App and Observe or Execute. This permission model relies on Windows access controls. Telemetry is off by default. See [usage](installer/resources/legal/usage.html) and [privacy](installer/resources/legal/privacy.html).

## Run from source

Use Windows, Python 3.12+, Git and [uv](https://docs.astral.sh/uv/).

```powershell
git clone https://github.com/Jia001me/Actilo.git
cd Actilo
uv sync --frozen --extra browser --extra capture --extra ocr
uv run --frozen --extra browser --extra capture --extra ocr actilo doctor
uv run --frozen --extra browser --extra capture --extra ocr actilo serve
```

For a custom stdio client, specify the absolute path to `.venv\Scripts\actilo.exe` and arguments `["serve"]`. The service waits for the client to connect. To select a smaller profile, use `["serve","--profile","ui-core"]` or `["serve","--profile","fast"]`. Copy the skill from `skills/actilo` if the client supports skills.

To share one background service between Codex sessions, save a private config with `[server]` and `auth_key` set to a strong randomly generated secret. Run `actilo install --port 18765 --config <absolute-config-path>` to register the per-user Windows task. With `--force`, an existing task is updated. In Codex, replace the Actilo entry's stdio fields with:

```toml
[mcp_servers.actilo]
url = "http://localhost:18765/mcp"
http_headers = { Authorization = "Bearer REPLACE_WITH_A_RANDOM_SECRET" }
```

Use the same secret and restart Codex. The installer executable supports equivalent `install` and `uninstall` commands. For remote HTTP, scoped files, network origins and environment variables, see the [advanced reference](skills/actilo/references/advanced.md).

### Diagnostics

```powershell
actilo doctor --output doctor.json
actilo connectors --probe --output connectors.json
actilo manifest --profile ui-core --output ui-core.manifest.json
actilo serve --profile ui-core --static-manifest ui-core.manifest.json
```

The same subcommands work with the bundled `Actilo.exe`. A static manifest must match the selected profile and SDK generation. It can verify the tool list but does not register an ODR host.

| Symptom | Check |
|---|---|
| Client has no tools | Restart it, verify the config it actually loads, and run the manager's MCP check |
| Runtime fails after moving an EXE | Reinstall or fully extract a new portable copy with all adjacent runtime files |
| Actilo still prompts for approval | Check `Session`, the running version and the current instance's approval configuration |
| `TARGET_STALE` or `FOCUS_MISMATCH` | Observe the exact window again and check the current foreground and target identity |
| `ACTION_IN_PROGRESS` | Check `Session.pending_action`, await completion, verify independently, then acknowledge from the original session |
| Browser navigation fails | Check the exact origin and applicable network grant. Resource and form redirects have additional restrictions |
| OCR or controls are missing | Use `doctor` to check available backends, package identity and language. Try window capture when the app has no accessible controls |

## Tools

Actilo has 32 tools, including 11 read-only tools and 21 tools that can change state. Tool schema annotations describe effects. Calls still follow the local authorization policy.

| Tool | Purpose | Effect |
|---|---|---|
| `Screenshot` | Quick desktop image, cursor and window summary | Read |
| `Snapshot` | Window tree with `#N` labels, optional screenshot and DOM | Read |
| `Find` | Locate controls by name, type or AutomationId | Read |
| `Act` | Use supported control patterns with readback | Write |
| `Click` | Send native clicks at a coordinate or current label | Write |
| `Type` | Enter Unicode text and check the target | Write |
| `Scroll` | Send vertical or horizontal wheel input and check position | Write |
| `Move` | Move the pointer, hover or drag | Write |
| `Shortcut` | Send a key chord or a sequence to the specified window | Write |
| `Wait` | Cancellable wait from 1 to 60 seconds | Read |
| `WaitFor` | Wait for an accessible state, window, element or focus | Read |
| `App` | Open applications and manage their windows | Write |
| `MultiSelect` | Select several controls or files with Ctrl | Write |
| `MultiEdit` | Enter values in multiple current targets | Write |
| `Clipboard` | Read or write clipboard text | Write |
| `PowerShell` | Run a non-elevated PowerShell command | Write |
| `Terminal` | Run scoped terminal commands and interactive sessions | Write |
| `FileSystem` | Read, write, list, copy and move allowed paths | Write |
| `Registry` | Read, list and edit registry keys within policy | Write |
| `Process` | List or stop eligible Windows processes | Write |
| `Notification` | Show a Windows toast | Write |
| `DisplayInventory` | List displays, work areas and DPI | Read |
| `Scrape` | Retrieve a web page or accessible browser DOM | Read |
| `Observe` | Read window, control, text and selection state | Read |
| `Execute` | Run supported semantic or physical actions | Write |
| `Verify` | Independently check typed postconditions | Read |
| `Watch` | Read UI changes with bounded waits and overflow reporting | Read |
| `Browser` | Operate pages and frames in a managed Playwright profile | Write |
| `NativeAPI` | Perform authorized and verified native file operations | Write |
| `Session` | Query, cancel and explicitly resume the session | Write |
| `RequestApproval` | Submit a scoped request for a local operator decision | Write |
| `Visual` | Capture an HWND or region, optionally with local OCR | Read |

## Repository layout

| Path | Contents |
|---|---|
| `.claude-plugin/` | Claude Code manifest and local MCP configuration |
| `.github/` | Windows packaging and test workflows |
| `assets/` | Product artwork and interface previews |
| `installer/` | Windows setup, manager, and integration migration |
| `scripts/` | Package building, integrity checks, and smoke tests |
| `skills/actilo/` | Desktop automation instructions and tool references |
| `src/actilo/` | Windows automation service, MCP tools, and authorization |
| `tests/` | Runtime tests, client fixtures, and desktop regression cases |

## Validation and attribution

The Windows workflow records desktop regression reports, installer and runtime checks, earlier-release migrations, startup measurements and isolated native UI screenshots. The current validation platform is Windows 11. Device-specific DPI, IME and third-party application behavior can vary. Report the version, tool, error code and reproducible steps, with sensitive data removed from logs. [Issue tracker](https://github.com/Jia001me/Actilo/issues)

Actilo builds on [CursorTouch/Windows-MCP](https://github.com/CursorTouch/Windows-MCP). The MIT license and original copyright notice are included with the source and distribution; dependency notices are provided in the bundle. [MIT license](LICENSE.md) · [Dependency notices](installer/resources/third-party-licenses.txt)

[release]: https://github.com/Jia001me/Actilo/releases/latest
[setup]: https://github.com/Jia001me/Actilo/releases/latest/download/Actilo_1.3.920_setup.exe
[portable]: https://github.com/Jia001me/Actilo/releases/latest/download/Actilo-PortableBundle-v1.3.920-x64.zip
[sha256]: https://github.com/Jia001me/Actilo/releases/latest/download/SHA256SUMS.txt
