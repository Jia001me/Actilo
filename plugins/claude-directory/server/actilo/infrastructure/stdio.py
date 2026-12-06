"""Restore inherited MCP pipes in windowed Windows executables."""

import ctypes
import io
import os
import sys


def restore_stdio() -> None:
    """The windowed Windows bootloader sets Python streams to None; MCP inherits pipes."""
    if os.name != "nt":
        return
    import msvcrt
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetStdHandle.argtypes = [wintypes.DWORD]
    kernel.GetStdHandle.restype = wintypes.HANDLE
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.DuplicateHandle.argtypes = [wintypes.HANDLE, wintypes.HANDLE, wintypes.HANDLE, ctypes.POINTER(wintypes.HANDLE), wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.DuplicateHandle.restype = wintypes.BOOL
    process = kernel.GetCurrentProcess()
    for name, number, mode, flag in [("stdin", -10, "rb", os.O_RDONLY), ("stdout", -11, "wb", os.O_WRONLY), ("stderr", -12, "wb", os.O_WRONLY)]:
        if getattr(sys, name) is not None:
            continue
        handle = kernel.GetStdHandle(number)
        if not handle or handle == ctypes.c_void_p(-1).value:
            kernel.AttachConsole(wintypes.DWORD(-1))
            handle = kernel.GetStdHandle(number)
        if not handle or handle == ctypes.c_void_p(-1).value:
            stream = open(os.devnull, "r" if mode == "rb" else "w", encoding="utf-8")
        else:
            duplicate = wintypes.HANDLE()
            if not kernel.DuplicateHandle(process, handle, process, ctypes.byref(duplicate), 0, False, 2):
                raise ctypes.WinError(ctypes.get_last_error())
            fd = msvcrt.open_osfhandle(duplicate.value, flag | os.O_BINARY)
            stream = io.TextIOWrapper(os.fdopen(fd, mode, buffering=0), encoding="utf-8", newline="\n", write_through=True)
        setattr(sys, name, stream)
