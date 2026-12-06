"""Run real desktop tests under the same ordinary-user requirement as Actilo."""

import msvcrt
import os
import shutil
import subprocess
import sys
import tempfile
from contextlib import ExitStack

import win32api
import win32con
import win32console
import win32event
import win32process
import win32security

from actilo.infrastructure.execution_security import ExecutionDenied, require_standard, token_status

LUA_TOKEN = 0x4  # Windows' filtered UAC token flag for CreateRestrictedToken.


def run_restricted(args):
    # The hosted Windows runner starts elevated. Keep its user and desktop,
    # remove admin access and privileges, and lower integrity for the child.
    owner = win32api.GetCurrentProcess()
    with ExitStack() as handles, open(os.devnull, "rb") as stdin, tempfile.TemporaryFile() as output:
        token = win32security.OpenProcessToken(
            owner, win32con.TOKEN_ASSIGN_PRIMARY | win32con.TOKEN_DUPLICATE
            | win32con.TOKEN_QUERY | win32con.TOKEN_ADJUST_DEFAULT
        )
        handles.callback(token.Close)
        administrators = win32security.CreateWellKnownSid(win32security.WinBuiltinAdministratorsSid, None)
        limited = win32security.CreateRestrictedToken(
            token, win32security.DISABLE_MAX_PRIVILEGE | LUA_TOKEN, [(administrators, 0)], [], []
        )
        handles.callback(limited.Close)
        # Pipes and subprocesses created by the filtered token need an ordinary
        # user's default permissions when the runner's defaults name admins.
        user, _ = win32security.GetTokenInformation(limited, win32security.TokenUser)
        system = win32security.CreateWellKnownSid(win32security.WinLocalSystemSid, None)
        acl = win32security.ACL()
        for principal in (user, system):
            acl.AddAccessAllowedAce(win32security.ACL_REVISION, win32con.GENERIC_ALL, principal)
        win32security.SetTokenInformation(limited, win32security.TokenOwner, user)
        win32security.SetTokenInformation(limited, win32security.TokenDefaultDacl, acl)

        integrity, _ = win32security.GetTokenInformation(limited, win32security.TokenIntegrityLevel)
        if int(win32security.ConvertSidToStringSid(integrity).rsplit("-", 1)[1]) > 8192:
            medium = win32security.ConvertStringSidToSid("S-1-16-8192")
            win32security.SetTokenInformation(
                limited, win32security.TokenIntegrityLevel, (medium, win32security.SE_GROUP_INTEGRITY)
            )

        startup = win32process.STARTUPINFO()
        # CreateProcessAsUser needs an explicit desktop for an interactive child.
        startup.lpDesktop = r"WinSta0\Default"
        startup.dwFlags = win32con.STARTF_USESTDHANDLES
        for stream, fields in ((stdin, ("hStdInput",)), (output, ("hStdOutput", "hStdError"))):
            handle = win32api.DuplicateHandle(
                owner, msvcrt.get_osfhandle(stream.fileno()), owner, 0, True, win32con.DUPLICATE_SAME_ACCESS
            )
            handles.callback(handle.Close)
            for field in fields:
                setattr(startup, field, handle)
        # Reuse the parent's console. Creating one as the restricted process
        # can fail before Python gets a chance to report an error.
        if not win32console.GetConsoleCP():
            win32console.AllocConsole()
            handles.callback(win32console.FreeConsole)
        command = subprocess.list2cmdline([sys.executable, "-B", __file__, "--restricted-child", *args])
        process, thread, _, _ = win32process.CreateProcessAsUser(
            limited, sys.executable, command, None, None, True, 0, None, None, startup
        )
        handles.callback(process.Close)
        thread.Close()
        win32event.WaitForSingleObject(process, win32event.INFINITE)
        output.seek(0)
        shutil.copyfileobj(output, sys.stdout.buffer)
        sys.stdout.flush()
        return win32process.GetExitCodeProcess(process)


def main(args):
    if args[:1] == ["--restricted-child"]:
        args = args[1:]
        try:
            state = require_standard()
        except ExecutionDenied:
            token = token_status()
            token.pop("user_sid")
            print(f"Windows rejected the test token: {token}", flush=True)
            raise
    else:
        try:
            state = require_standard()
        except ExecutionDenied:
            print("Starting real desktop tests with a restricted ordinary-user token.", flush=True)
            return run_restricted(args)

    # Also used when the developer is already running as an ordinary user.
    import pytest

    print(f"Verified ordinary-user test process in Windows session {state['session_id']}.", flush=True)
    return pytest.main(args)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
