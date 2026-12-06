# Changelog

**English** · [日本語](CHANGELOG.ja.md) · Maintainer [Jia001me](https://github.com/Jia001me)

## 1.2.919 — English and Japanese edition · 2026-12-06

- Setup recognizes installations registered by the current or earlier Actilo publisher. Interactive and silent repairs keep the selected installation directory.
- The public setup wizard offers English and Japanese. The Fluent manager, built-in policies, portable guide, and project documentation are available in both languages.
- Added a Claude Code plugin manifest for a locally installed Actilo.exe and the ui-core stdio profile.
- Windows 11 Fluent layout with client selection, three overview cards, a docked action bar, grouped settings and responsive stacking. Themes are light, dark and system, with a separate log background and reduced motion.
- The Japanese manager keeps the install, uninstall and overview controls in view as the window narrows.
- Four input speed presets and a 13-tool fast profile. Label scrolling rechecks the target. Fixed missing Win32 text in window captures and a desktop lease test race.
- FileSystem, Registry, Process, Clipboard and Scroll errors, along with explicit App failures, return MCP isError and are audited as FAILED. A valid empty result remains successful.
- Post-action settling uses a bounded quiet period, and natural pointer segments are shorter. Type(clear=True) checks for an editable target before Ctrl+A. Shortcut respects an explicitly requested Shift instead of inferring it from a capital letter.
