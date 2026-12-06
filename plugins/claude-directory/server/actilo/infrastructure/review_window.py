"""Native, human-only review of one signed request. No client discovery or updater."""

from __future__ import annotations

import json
import time
from datetime import datetime


def review(request_id: str, parent_pid: int) -> None:
    import win32api
    import win32con as wc
    import win32event
    import win32gui as gui

    from actilo.infrastructure.approvals import ApprovalStore
    from actilo.infrastructure.config import CONFIG_DIR
    from actilo.infrastructure.operator_ui import mark_operator_hwnd

    store = ApprovalStore(CONFIG_DIR / "approvals")
    record = store.read(request_id)
    arguments = store.operator_arguments(request_id)
    if record["approved"] or arguments is None:
        return
    parent = win32api.OpenProcess(wc.SYNCHRONIZE, False, parent_pid)
    instance = win32api.GetModuleHandle(None)
    buttons = {}

    def parent_running():
        return win32event.WaitForSingleObject(parent, 0) == wc.WAIT_TIMEOUT

    def handle(hwnd, message, wparam, lparam):
        if message == wc.WM_COMMAND and lparam and lparam in buttons:
            try:
                if buttons[lparam] == "approve" and parent_running():
                    if store.operator_arguments(request_id) == arguments:
                        store.approve(request_id)
                else:
                    store.reject(request_id)
            except (OSError, ValueError, KeyError):
                pass  # Expired, changed or already consumed. Never grant on failure.
            gui.DestroyWindow(hwnd)
            return 0
        if message == wc.WM_CLOSE:
            try:
                store.reject(request_id)
            except (OSError, ValueError, KeyError):
                pass
            gui.DestroyWindow(hwnd)
            return 0
        return gui.DefWindowProc(hwnd, message, wparam, lparam)

    cls = gui.WNDCLASS()
    cls.hInstance = instance
    cls.lpszClassName = "ActiloHumanReview"
    cls.lpfnWndProc = handle
    cls.hCursor = gui.LoadCursor(0, wc.IDC_ARROW)
    cls.hbrBackground = wc.COLOR_BTNFACE + 1
    gui.RegisterClass(cls)
    try:
        hwnd = gui.CreateWindowEx(wc.WS_EX_TOPMOST, cls.lpszClassName, "Actilo — Review request",
                                  wc.WS_CAPTION | wc.WS_SYSMENU, wc.CW_USEDEFAULT, wc.CW_USEDEFAULT,
                                  620, 462, 0, 0, instance, None)
        try:
            mark_operator_hwnd(hwnd)  # The window is still hidden.
            details = {key: record[key] for key in ("tool", "description", "session_id", "risk",
                       "authorization_scope", "network_origins", "action_hash")}
            details["expires"] = datetime.fromtimestamp(record["expires_at"]).astimezone().isoformat(timespec="seconds")
            details["arguments"] = arguments
            text = json.dumps(details, ensure_ascii=False, indent=2).replace("\n", "\r\n")
            style = wc.WS_CHILD | wc.WS_VISIBLE
            gui.CreateWindowEx(0, "STATIC", "Review this exact action before allowing it once.",
                               style, 14, 14, 575, 24, hwnd, 0, instance, None)
            gui.CreateWindowEx(wc.WS_EX_CLIENTEDGE, "EDIT", text, style | wc.WS_VSCROLL |
                               wc.ES_MULTILINE | wc.ES_READONLY | wc.ES_AUTOVSCROLL, 14, 44, 575, 315,
                               hwnd, 0, instance, None)
            for index, (caption, decision) in enumerate((("Deny", "deny"), ("Approve once", "approve"))):
                button = gui.CreateWindowEx(0, "BUTTON", caption, style | wc.WS_TABSTOP,
                                            310 + index * 145, 373, 132, 34, hwnd, index + 10, instance, None)
                buttons[button] = decision
            gui.ShowWindow(hwnd, wc.SW_SHOWNORMAL)
            while gui.IsWindow(hwnd):
                gui.PumpWaitingMessages()
                if not gui.IsWindow(hwnd):
                    break
                if not parent_running() or time.time() >= record["expires_at"]:
                    gui.SendMessage(hwnd, wc.WM_CLOSE, 0, 0)
                else:
                    try:
                        finished = store.read(request_id)["approved"]
                    except (OSError, ValueError, KeyError):
                        finished = True
                    if finished:
                        gui.DestroyWindow(hwnd)
                time.sleep(0.15)
        finally:
            if gui.IsWindow(hwnd):
                gui.DestroyWindow(hwnd)
    finally:
        gui.UnregisterClass(cls.lpszClassName, instance)
        parent.Close()
