"""Install/uninstall the login scheduled task that starts the HTTP server."""

import subprocess
import sys
from pathlib import Path

import click

from actilo.infrastructure import CONFIG_DIR
from actilo.infrastructure.local_storage import atomic_write_bytes

_TASK_NAME = "actilo-server"
# Registered by versions before 1.9.14; it starts a module that no longer exists, so it is removed.
_LEGACY_TASK_NAME = "windows-mcp-server"
_START_SCRIPT_PATH = CONFIG_DIR / "start-server.cmd"


def _resolve_program() -> list[str]:
    """Return the argv prefix to invoke `actilo serve` from Task Scheduler.

    Uses the running interpreter so the wrapper always targets this exact
    installation, regardless of what (if anything) is on PATH.
    """
    return [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, "-m", "actilo"]


def _build_start_script(program_args: list[str]) -> str:
    log_out = CONFIG_DIR / "server.log"
    log_err = CONFIG_DIR / "server.error.log"
    command = subprocess.list2cmdline(program_args)
    return f'@echo off\nsetlocal\n{command} 1>>"{log_out}" 2>>"{log_err}"\n'


def _schtasks(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["schtasks", *args], capture_output=True, text=True)


def _register_task_powershell(task_name: str, script_path: str) -> subprocess.CompletedProcess:
    """Register an ONLOGON scheduled task via PowerShell at RunLevel Limited.

    Unlike `schtasks /Create /SC ONLOGON`, Register-ScheduledTask with
    -RunLevel Limited does not require an elevated shell.
    """
    script_path = script_path.replace("'", "''")
    ps = (
        "$ErrorActionPreference = 'Stop';"
        f"$action  = New-ScheduledTaskAction -Execute '{script_path}';"
        "$trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME;"
        "$set     = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries"
        " -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero)"
        " -RestartCount 3 -RestartInterval ([TimeSpan]::FromMinutes(1));"
        f"Register-ScheduledTask -TaskName '{task_name}' -Action $action"
        f" -Trigger $trigger -Settings $set -RunLevel Limited -Force"
    )
    return subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
        capture_output=True,
        text=True,
    )


@click.command()
@click.option(
    "--transport",
    type=click.Choice(["sse", "streamable-http"]),
    default="streamable-http",
    show_default=True,
    help="Transport for the background server (stdio not supported as a service).",
)
@click.option("--host", default="127.0.0.1", show_default=True, help="Host to bind.")
@click.option("--port", default=8000, show_default=True, type=int, help="Port to bind.")
@click.option("--config", type=click.Path(exists=True, dir_okay=False, path_type=Path),
              help="Server configuration file, including HTTP authentication if configured.")
@click.option("--force", is_flag=True, help="Reinstall even if already installed.")
def install(transport: str, host: str, port: int, config: Path | None, force: bool) -> None:
    """Install actilo as a scheduled task that starts at login."""
    query = _schtasks("/Query", "/TN", _TASK_NAME)
    if query.returncode == 0 and not force:
        click.echo(f"Scheduled task '{_TASK_NAME}' is already installed.")
        click.echo("Use --force to reinstall.")
        return

    CONFIG_DIR.mkdir(parents=True, exist_ok=True)

    args = [*_resolve_program(), "serve", "--transport", transport, "--host", host,
            "--port", str(port), "--single-instance"]
    if config is not None:
        args.extend(["--config", str(config.resolve())])
    previous_script = _START_SCRIPT_PATH.read_bytes() if _START_SCRIPT_PATH.exists() else None
    atomic_write_bytes(_START_SCRIPT_PATH, _build_start_script(args).encode("utf-8"))

    result = _register_task_powershell(_TASK_NAME, str(_START_SCRIPT_PATH))
    if result.returncode != 0:
        if previous_script is None:
            _START_SCRIPT_PATH.unlink(missing_ok=True)
        else:
            atomic_write_bytes(_START_SCRIPT_PATH, previous_script)
        raise click.ClickException(
            f"Register-ScheduledTask failed:\n{result.stderr.strip() or result.stdout.strip()}"
        )

    if query.returncode == 0:
        _schtasks("/End", "/TN", _TASK_NAME)
    _schtasks("/End", "/TN", _LEGACY_TASK_NAME)
    _schtasks("/Delete", "/TN", _LEGACY_TASK_NAME, "/F")

    run_result = _schtasks("/Run", "/TN", _TASK_NAME)
    if run_result.returncode != 0:
        raise click.ClickException(
            f"schtasks /Run failed:\n{run_result.stderr.strip() or run_result.stdout.strip()}"
        )

    click.echo("Scheduled task installed — server is starting now.")
    click.echo(f"  Task      : {_TASK_NAME}")
    click.echo(f"  Transport : {transport}")
    click.echo(f"  Address   : {host}:{port}")
    click.echo(f"  Logs      : {CONFIG_DIR / 'server.log'}")
    click.echo("\nThe server will restart automatically at every login.")
    click.echo("Run `actilo uninstall` to remove it.")


@click.command()
def uninstall() -> None:
    """Remove the actilo scheduled task and stop the background server."""
    removed = False
    for name in (_TASK_NAME, _LEGACY_TASK_NAME):
        if _schtasks("/End", "/TN", name).returncode == 0:
            click.echo("Stopped the running server.")
        if _schtasks("/Delete", "/TN", name, "/F").returncode == 0:
            click.echo(f"Removed scheduled task '{name}'.")
            removed = True
    if not removed:
        click.echo("No scheduled task found.")

    if _START_SCRIPT_PATH.exists():
        _START_SCRIPT_PATH.unlink()
        click.echo(f"Removed {_START_SCRIPT_PATH}")

    click.echo("actilo will no longer start at login.")
