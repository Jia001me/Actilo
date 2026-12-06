# Changelog

**English** · [日本語](CHANGELOG.ja.md)

## 1.2.919 — English and Japanese edition · 2026-12-06

- Setup recognizes installations registered by the current or earlier Actilo publisher. Interactive and silent repairs keep the selected installation directory.
- The public setup wizard offers English and Japanese. The Fluent manager, built-in policies, portable guide, and project documentation are available in both languages.
- Added a Claude Code plugin manifest for a locally installed Actilo.exe and the ui-core stdio profile. Jia001me maintains the plugin. The project retains its original copyright and dependency notices.
- Windows 11 Fluent layout with client selection, three overview cards, a docked action bar, grouped settings and responsive stacking. Themes are light, dark and system, with a separate log background and reduced motion.
- Four input speed presets and a 13-tool fast profile. Label scrolling rechecks the target. Fixed missing Win32 text in window captures and a desktop lease test race.
- FileSystem, Registry, Process, Clipboard and Scroll errors, along with explicit App failures, return MCP isError and are audited as FAILED. A valid empty result remains successful.
- Post-action settling uses a bounded quiet period, and natural pointer segments are shorter. Type(clear=True) checks for an editable target before Ctrl+A. Shortcut respects an explicitly requested Shift instead of inferring it from a capital letter.

## 1.9.14 · 2026-12-02

- Renamed the installed program, package and MCP identity to Actilo. The existing AppId stays stable. Migration verifies and backs up transaction-owned files, supports portable legacy markers and restores the original state on failure.
- Keep the configured data directory and move legacy state only after ownership checks. Added explicit layout information to receipts and blocked conflicts before writes.
- Fixed TOML path quoting and made authorization bind to loopback by default. Corrected UIA focus verification, closed-window retries, CJK help texts, modifier normalization, literal registry paths and terminal timeout cleanup.
- Improved clipboard restoration, audit cancellation, watcher recovery, multi-drive installation, JSONC preservation and update failure reporting. Telemetry remained opt-in.

## 1.9.13 · 2026-11-15

- Modularized CLI and service setup, consolidated MCP tool registration, and separated capture and UIA metadata. Shared atomic writes preserve replacement and cleanup guarantees. Verified installation still launches one manager and synchronizes managed integrations.

## 1.9.11 · 2026-11-14

- Moved the manager launch after the verified installer commit. Covered interactive, silent and very silent update modes on disposable Windows runners.

## 1.9.10 · 2026-11-14

- Adopted the Actilo product display while supporting earlier disk and protocol identities. Introduced ordinary-user token checks and isolated, bounded Terminal sessions.
- Improved native single-instance startup and diagnostics, signed installation transactions, rollback, shortcut defaults and updates on custom directories. Versions earlier than 1.7.0 use manual migration.
- Added schema 4 Full access with protected local approval controls. Changed the recommended installation and portable bundles to a versioned support directory with per-file checks. Updates synchronize existing integrations and verify live MCP connections.

## 1.7.0 · 2026-11-14

- Introduced persistent, installation-scoped schema 3 automatic approvals, including supported HTTP(S) origins. Fixed request expiry cleanup, revocation checks and protection for existing scoped grants.

## 1.6.1 · 2026-11-14

- Validated static manifest output paths and release tool catalogs, synchronized event tests, and exercised repeat native helper requests in a frozen build.

## 1.6.0 · 2026-11-14

- Added a reusable bounded capture helper, local pixel rechecks, duplicate-image suppression and cross-process desktop coordination. New jobs return DESKTOP_BUSY before acting if the desktop is occupied.
- Added adaptive natural pointer motion, bounded dynamic tracking, takeover detection and explicit resume. Unified native drag and pointer execution, revalidated targets before pressing, and reported dispatch and cleanup evidence.

## 1.5.0 · 2026-10-27

- Added HWND-bound capture with WGC and PrintWindow fallback, region mapping, local OCR and optional Microsoft connectors. Published tool profiles and generated static manifests.
- Added partial observation refresh, text ranges, Event Watch and typed verification. Added managed browser and scoped native file channels, with local operator approval and audit evidence.

## 1.4.5 · 2026-10-24

- Improved setup paths, legacy fallback and manager verification.

## 1.4.4 · 2026-10-24

- Refined manager views, operation feedback and installation validation.

## 1.4.3 · 2026-10-24

- Added offline usage, privacy, license, third-party and AI disclosures to the manager and verified the packaged resources.

## 1.4.2 · 2026-10-17

- Updated the installer and repaired configuration and compatibility issues.

## 1.4.1 · 2026-10-16

- Improved update transactions, runtime checks, rollback and manager startup and appearance.

## 1.3.5 · 2026-10-15

- Expanded connection diagnostics, client maintenance and isolated release checks.

## 1.3.0 · 2026-10-15

- Improved the manager dashboard, theme and update flow, and packaged real connection checks.

## 1.2.2 · 2026-10-15

- Added the per-user installation wizard and portable distribution, with preserved local data and opt-in launch actions.

## 1.2.1 · 2026-10-15

- Introduced the installation and maintenance manager with client discovery, backup and recovery, connection validation, updates, and local approval controls.

## 1.1.1

- Earlier service release with Windows UI Automation, native inputs and MCP tools.
