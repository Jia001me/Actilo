# Actilo advanced reference

**English** · [日本語](advanced.ja.md)

## Observe, act and verify

Scope observation to a window or current subtree. Find returns actionable references and current control state. Observation IDs belong to the current session and application. `Observe(mode="refresh")` rereads a bounded set of existing targets in the same window and may not see new controls. `Watch` rereads related controls after events, falls back within 1.5 seconds, and reports overflow. Reading text or a selection requires an explicit target and `detail="text"` or `detail="selection"`.

```text
Find(name="Save", window="Example app", control_type="Button")
Observe(window="Example app")
Observe(target="<current text target>", detail="text")
Execute(target="<current target>", action="select_text", value="search text", occurrence=1)
Execute(target="<current target>", action="replace_text", value="replacement")
Verify(expected={"kind":"element_state","target":"<current target>","state":{"value":"replacement"}})
```

The client exposes the actual input schema for each tool. Use live references in the same session. `capabilities` describes provider patterns, while `actions` lists executable operations. When Windows exposes a supported text range, Execute can select, replace, delete or append. Resolve ambiguous occurrences before writing. Rich text needs a supported range operation. `ACTION_IN_PROGRESS` means a provider may still finish after the call returns: query `Session.pending_action`, verify independently and acknowledge from the original session.

For a label-based click, move, drag, type or scroll, Actilo rechecks the live target. `Type(clear=True)` guards Ctrl+A with text focus evidence. Keyboard input requires verified foreground. If a tool returns `TARGET_STALE` or `FOCUS_MISMATCH`, observe again without replaying physical input. A scroll reports the container's position when available. To send shortcuts, use `ctrl+c`, `ctrl+k ctrl+s` or an explicit `shift+` modifier. Click coordinates and screenshot coordinates use physical pixels. Read the reported image scale before mapping a reduced image.

`Execute(mode="semantic")` requires an eligible UI Automation pattern. `mode="physical"` requests native input where supported. `mode="auto"` follows `Session.interaction_mode`. Use `actilo serve --interaction-mode pointer` for native automatic click, double click, right click and hover. Legacy `Act(via="auto")` retains input-first routing. Pick `natural` or `legacy` pointer motion independently. Natural motion follows the same control only within a bounded time and geometric tolerance. If the user moves the input device, Actilo stops and relinquishes its gesture. Inspect `Session.pointer_interruption` and wait for the user's instruction before `Session(operation="resume")`.

## Visual, browser and file channels

`Visual` is window-bound. Auto capture prefers Windows.Graphics.Capture, then PrintWindow, then a supported foreground crop. Local OCR may require Windows package identity and an installed language pack, or Tesseract and language data. Inspect `doctor` and the returned backend metadata. A visual action requires current window position, valid reference, foreground, hit test and a local pixel check. `TARGET_STALE` calls for a new capture. `region=[x,y,width,height]` uses pixels of the unscaled image. `previous_target` with `only_if_changed` can omit duplicate image data. A matching image is evidence about pixels, not a control ID or verified business outcome.

Desktop jobs coordinate between Actilo processes in the same Windows session. `DESKTOP_BUSY` means the requested job has not started. Check the original task and `Session.desktop_coordination` before deciding whether to call again. An in-flight provider call may still hold the coordination lock. Capture helpers have bounded time and return explicit errors. Window capture can observe a covered window where supported, while input still needs a valid foreground target.

Browser uses a separate Playwright profile. Use it for pages, forms and iframes within that session. Browser coordinates are not desktop coordinates. This service checks origin policy on navigation and redirected destinations and blocks unsupported resource/form redirects. It does not provide arbitrary JavaScript, CDP or personal browser credentials. NativeAPI reads and writes allowlisted local text file paths within the active policy. Check independent readback after a write.

## Approvals and ordinary-user execution

`Session.trust_scope` and `Session.full_access` show the active decision. Only the local operator can enable **Always automatic · Full access** in settings. It persists for this installation and all connected clients until revoked. It permits supported operations and HTTP(S) destinations within the Windows account. Legacy scoped approval follows its original scope and capability settings. With full access off, use `RequestApproval` with the exact tool and arguments. A trusted result permits the original call. A pending request requires the local person's decision. Approvals do not extend to a changed target, session or arguments. The approval controls and signed records are protected.

`NON_ELEVATED_RUNTIME_REQUIRED` requires restarting the client and Actilo as an ordinary Windows user. The runtime verifies the actual Windows token, without granting elevation. The terminal executes PowerShell, pwsh or CMD in a client-owned Windows Job. Actions include `execute`, `start`, `read`, `write`, `cancel` and `close`. Separate stdout and stderr use the reported encoding and a 256 KiB cap per stream. Use `include_raw=true` for bounded bytes when output encoding is mixed. Windows Terminal's UI host can be opened with App and operated using Observe and Execute.

## Transports and diagnostics

```powershell
actilo serve
actilo serve --transport streamable-http --host 127.0.0.1 --port 8000
actilo install --transport streamable-http --port 8000
actilo uninstall
actilo auth --transport streamable-http --with-tls
actilo doctor --output doctor.json
actilo connectors --probe --output connectors.json
actilo manifest --profile ui-core --output ui-core.manifest.json
actilo serve --profile ui-core --static-manifest ui-core.manifest.json
```

The default transport is stdio. The installed per-user task is `actilo-server`, using `~/.actilo/start-server.cmd` and the service logs there. Non-loopback HTTP requires authentication, TLS and an explicit IP allowlist. Requests use `Authorization: Bearer <key>` with a configured key. OAuth clients use configured IDs, PKCE and a local redirect. Host validation is active. Configure exact CORS origins only when needed. `--stateless-http` applies to streamable HTTP. CLI flags override the config. `--config` selects another settings file.

```toml
[server]
transport = "streamable-http"
host = "127.0.0.1"
port = 8000
auth_key = "REPLACE_WITH_A_RANDOM_SECRET"

[policy]
workspace_roots = ['D:\your-task']
allow_r3 = false
allowed_network_origins = ['https://github.com']

[tools]
profile = "ui-core"
```

The local operator can scope files to specific workspace roots and use exact HTTP(S) origins. Wildcards, query strings and URL credentials are rejected. Use the package's files together and let the manager verify actual stdio readiness. The Microsoft connector probe performs WinGet handshake and tool discovery. Native File Explorer or Settings availability depends on the actual host; the static tool manifest does not register that host.

## Environment variables

| Variable | Meaning |
|---|---|
| `ACTILO_SCREENSHOT_SCALE` | Capture size multiplier, default 1.0 |
| `ACTILO_SCREENSHOT_BACKEND` | Screenshot backend: auto, dxcam, mss or pillow |
| `ACTILO_MAX_TREE_ELEMENTS` | Snapshot element budget |
| `ACTILO_PROFILE_SNAPSHOT` | Detailed capture and traversal timing |
| `ACTILO_DISABLE_FLASH` | Disable the post-capture outline with 1 |
| `ACTILO_SPEED` | careful, balanced, fast or turbo. CLI `--speed` takes precedence |
| `ACTILO_SETTLE_MS` | Post-action observation interval override, 0–2000 ms |
| `ACTILO_WATCHDOG` | Use off to disable the UIA focus watcher |
| `ACTILO_DEBUG` | Debug logging with 1 |
| `ACTILO_DESKTOP_LEASE_WAIT_MS` | How long a desktop action waits for another Actilo process to free the desktop, default 3000, 0–30000 ms |
| `ACTILO_PROCESS_GUARDS` | Use off to disable the server's exit guards (parent watchdog, stall exit, shutdown deadline) |
| `ACTILO_PARENT_WATCHDOG` | Use off to keep a stdio server running after its client process exits |
| `ACTILO_DESKTOP_STALL_EXIT` | Use off to keep the server running when the desktop thread is stuck for 120 s |
| `ACTILO_SHUTDOWN_TIMEOUT` | Seconds a server may take to shut down before it exits anyway, default 12 |
| `ACTILO_UIA_CONNECTION_TIMEOUT_MS` | UI Automation connection timeout, default 2000, 250–60000 ms |
| `ACTILO_UIA_TRANSACTION_TIMEOUT_MS` | UI Automation request timeout, default 5000, 250–60000 ms |
| `ANONYMIZED_TELEMETRY` | Optional statistics and exception telemetry, off by default |
| `POSTHOG_API_KEY`, `POSTHOG_HOST` | Optional telemetry project key and receiver |
| `ACTILO_AUTH_KEY`, `ACTILO_IP_ALLOWLIST`, `ACTILO_CORS_ORIGINS` | HTTP authentication, allowed IPs and allowed origins |
| `ACTILO_TOOLS`, `ACTILO_EXCLUDE_TOOLS` | Narrow the tool set |
| `ACTILO_INTERACTION_MODE` | semantic or pointer routing for compatible Execute actions |
| `ACTILO_POINTER_MOTION` | natural feedback or legacy timing |
| `ACTILO_SSL_CERTFILE`, `ACTILO_SSL_KEYFILE` | TLS certificate and private key |
| `ACTILO_OAUTH_CLIENT_ID`, `ACTILO_OAUTH_CLIENT_SECRET` | Preconfigured OAuth client |
| `ACTILO_STATELESS_HTTP` | Stateless streamable HTTP |
| `ACTILO_UI_LANGUAGE` | Manager language override, en or ja |
| `ACTILO_DESKTOP_TESTS` | Set to 1 only for real desktop regression tests in an isolated Windows runner |

## Platform limits

Actilo runs within your ordinary Windows account and uses the real desktop. Elevated windows, the UAC secure desktop and the lock screen are outside its input scope. Virtual desktops, custom controls, unusual display layouts and IME behavior vary by application. Paste mode restores prior plain text; clipboard images and file selections may be lost. Key chords follow the active layout, while Type sends Unicode text. A UI Automation call already in a provider cannot reliably be cancelled by force. Audit and offline log details are on the manager's policy screens. To report a security issue, contact the maintainer privately with sensitive data removed.
