# Actilo for Windows

Actilo lets Claude Code on a local Windows x64 desktop read controls, request your permission to act, and check what changed. Run Claude as a standard Windows user in an interactive session. The plugin starts its bundled CPython interpreter and loads the Actilo source in this folder. Its twelve ui-core tools communicate with the client over stdio. Python, uv, a separate Actilo installation and API keys are unnecessary on the target machine.

Ask Claude to observe a disposable document, enter a phrase and verify the resulting text. Use the marked local review window to inspect the exact action. An approval authorizes a single matching operation. Close the window or choose Deny to refuse. Move the pointer to take over during a monitored pointer gesture, or cancel the session to stop cooperative work. App can launch a program under your account. Authorize only the requested application and action.

The package includes the Windows capture helper, UI Automation, Windows Graphics Capture and PrintWindow. Windows can restrict capture of protected or elevated windows. This release ships without an OCR engine. Results, including screenshot pixels, may be sent to Claude by the host.

Use the separate MCPB desktop extension for local extension support in ordinary Claude Desktop chats. Directory local MCP availability in Cowork depends on the individual session running locally with access to Windows. The plugin has no remote endpoint.

The source, interpreter origin, exact dependency artifacts, third-party notices and file checksums accompany this release. The runtime performs no dependency installation or self-update. The host installs new plugin releases. See PRIVACY.md and SECURITY.md for storage and permission details.
