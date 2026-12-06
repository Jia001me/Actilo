---
name: actilo
description: Operate a local Windows application through Actilo using semantic controls, local human approval, and independent verification.
---

Use Observe on the intended application window and identify a specific control. Call Execute with its current target and a verifiable expected result. Use Verify or read the target independently after dispatch. If the UI changes, observe again before acting. A dispatched input alone does not establish success.

For a blocked action, send RequestApproval with its exact arguments and explain the effect to the operator. Wait for the operator's decision in the marked Windows window. Stop on denial, cancellation or pointer takeover. An operation involving App still requires the appropriate server-side authorization. Use Visual on a scoped window when the semantic tree cannot identify the target.

The Windows x64 ui-core tools are App, DisplayInventory, Execute, Find, Observe, RequestApproval, Session, Verify, Visual, Wait, WaitFor, Watch. The host receives tool results, including requested screenshots. This plugin runs in a local Windows Claude Code session. OCR is unavailable in this release.
