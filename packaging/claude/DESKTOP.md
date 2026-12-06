# Actilo for Claude Desktop on Windows x64

Install the .mcpb in Claude Desktop's local extension settings. Run the desktop client as your ordinary Windows user. The extension includes its interpreter, capture helpers and a local approval window. The service starts over stdio with the twelve ui-core tools. To try it, open a disposable Notepad document and ask Claude to observe it, enter a short phrase and verify the text independently.

Review the action, application and exact arguments in the Actilo window. Close it or choose Deny to refuse. Approval applies to one matching request. Session cancellation and physical pointer takeover remain available. Screenshots, UI text and tool results go to the calling client and may be sent to Claude.

The extension stores configuration, approvals and audit information in the desktop subfolder of %LOCALAPPDATA%\ActiloClaude. Updates replace the extension files. Removing the extension leaves the data folder under your control. Standalone Actilo and the Directory plugin have separate stores. This build includes PrintWindow and Windows Graphics Capture. OCR engines and optional Actilo telemetry are disabled.
