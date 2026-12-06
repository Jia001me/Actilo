# Actilo for Windows

Actilo lets Claude control a local Windows x64 desktop in Claude Code. It reads controls, opens a Windows approval window for protected actions and verifies results independently. Its twelve ui-core tools use stdio. Use Claude as a standard Windows user in an interactive desktop session.

## Install the Windows dependencies

Install [64-bit Node.js 22 or newer](https://nodejs.org/en/download) and make sure the Claude process can find `node` on PATH. Run the following from the installed plugin folder, or from this folder before loading it with Claude Code's `--plugin-dir` option. You need a writable plugin folder and network access for this explicit setup step.

```powershell
node .\install-runtime.cjs
```

Setup fetches the exact PSF CPython archive, uv wheel and Microsoft Visual C++ runtime package in `RUNTIME.json`, plus the exact Windows wheels from PyPI in `requirements.lock`. It verifies the archives and wheels by SHA-256. Setup extracts the four locked app-local DLLs from the official Microsoft package and also verifies each DLL by SHA-256. It installs these dependencies into `.actilo-runtime` in this plugin folder. Prepare each newly installed copy before launching it. The setup step needs no preinstalled Python, uv, Actilo or API key. It does not edit PATH, machine runtimes, approval grants, or Claude settings.

Claude runs the included `server/start.cjs`, which invokes that isolated interpreter on the included `server/entry.py`. Each approval and capture helper uses the same interpreter and source. Launch and tool calls do not install or update dependencies. The source, exact dependencies, native imports, notices and file checksums accompany this release.

## Use Actilo

Ask Claude to observe a disposable document, enter a phrase and read the result back. Use the marked local review window to inspect the exact action. An approval authorizes a single matching operation. Close the review window or choose Deny to refuse. Move the pointer to take over during a monitored pointer gesture, or cancel the session to stop cooperative work. App can launch a program under your account. Authorize only the requested application and action.

Actilo uses Windows UI Automation, Windows Graphics Capture and PrintWindow. Windows can restrict capture of protected or elevated windows. This edition ships without an OCR engine. The host may send results, including screenshot pixels, to Claude. See [PRIVACY.md](PRIVACY.md) and [SECURITY.md](SECURITY.md).

Use the separate MCPB desktop extension for local extension support in ordinary Claude Desktop chats. Directory local MCP availability in Cowork depends on the session running locally with access to Windows and the prepared runtime. Actilo has no remote endpoint.
