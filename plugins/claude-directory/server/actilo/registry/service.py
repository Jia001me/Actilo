"""
Registry service for Actilo.
Provides structured operations for reading and writing the Windows Registry
via PowerShell cmdlets.
"""

import logging

from actilo.powershell import PowerShellExecutor
from actilo.powershell.utils import ps_quote
from actilo.registry.views import ALLOWED_REGISTRY_TYPES, RegistryType

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

_WILDCARDS = frozenset("*?[")


def _has_wildcard(*values: str | None) -> bool:
    """PowerShell expands wildcards in ``-Name`` (and ``New-Item -Path``); refuse them outright."""
    return any(value and _WILDCARDS & set(value) for value in values)


def get_value(path: str, name: str) -> str:
    """Read a registry value at *path* with the given *name*."""
    if _has_wildcard(name):
        raise ValueError("Error: wildcard characters (* ? [) are not allowed in registry value names.")
    q_path = ps_quote(path)
    q_name = ps_quote(name)
    command = (
        f"Get-ItemProperty -LiteralPath {q_path} -Name {q_name} -ErrorAction Stop | "
        f"Select-Object -ExpandProperty {q_name}"
    )
    response, status = PowerShellExecutor.execute_command(command)
    if status != 0:
        raise OSError(f'Error reading registry: {response.strip()}')
    return f'Registry value [{path}] "{name}" = {response.strip()}'


def set_value(path: str, name: str, value: str, reg_type: RegistryType = 'String') -> str:
    """Create or update a registry value, creating the key if it does not exist."""
    if reg_type not in ALLOWED_REGISTRY_TYPES:
        raise ValueError(
            f"Error: invalid registry type '{reg_type}'. "
            f"Allowed: {', '.join(sorted(ALLOWED_REGISTRY_TYPES))}"
        )
    if _has_wildcard(path, name):
        raise ValueError("Error: wildcard characters (* ? [) are not allowed in registry paths or value names.")
    q_path = ps_quote(path)
    q_name = ps_quote(name)
    q_value = ps_quote(value)
    command = (
        f"if (-not (Test-Path -LiteralPath {q_path} -ErrorAction Stop)) {{ New-Item -Path {q_path} -Force -ErrorAction Stop | Out-Null }}; "
        f"Set-ItemProperty -LiteralPath {q_path} -Name {q_name} -Value {q_value} -Type {reg_type} -Force -ErrorAction Stop"
    )
    response, status = PowerShellExecutor.execute_command(command)
    if status != 0:
        raise OSError(f'Error writing registry: {response.strip()}')
    return f'Registry value [{path}] "{name}" set to "{value}" (type: {reg_type}).'


def delete_entry(path: str, name: str | None = None) -> str:
    """Delete a registry value when *name* is provided, otherwise remove the entire key."""
    if _has_wildcard(name):
        raise ValueError("Error: wildcard characters (* ? [) are not allowed in registry value names.")
    q_path = ps_quote(path)
    if name:
        q_name = ps_quote(name)
        command = f"Remove-ItemProperty -LiteralPath {q_path} -Name {q_name} -Force -ErrorAction Stop"
        response, status = PowerShellExecutor.execute_command(command)
        if status != 0:
            raise OSError(f'Error deleting registry value: {response.strip()}')
        return f'Registry value [{path}] "{name}" deleted.'
    command = f"Remove-Item -LiteralPath {q_path} -Recurse -Force -ErrorAction Stop"
    response, status = PowerShellExecutor.execute_command(command)
    if status != 0:
        raise OSError(f'Error deleting registry key: {response.strip()}')
    return f'Registry key [{path}] deleted.'


def list_key(path: str) -> str:
    """List values and sub-keys under *path*."""
    q_path = ps_quote(path)
    command = (
        f"$values = (Get-ItemProperty -LiteralPath {q_path} -ErrorAction Stop | "
        f"Select-Object * -ExcludeProperty PS* | Format-List | Out-String).Trim(); "
        f"$subkeys = (Get-ChildItem -LiteralPath {q_path} -ErrorAction Stop | "
        f"Select-Object -ExpandProperty PSChildName) -join \"`n\"; "
        f"if ($values) {{ Write-Output \"Values:`n$values\" }}; "
        f"if ($subkeys) {{ Write-Output \"`nSub-Keys:`n$subkeys\" }}; "
        f"if (-not $values -and -not $subkeys) {{ Write-Output 'No values or sub-keys found.' }}"
    )
    response, status = PowerShellExecutor.execute_command(command)
    if status != 0:
        raise OSError(f'Error listing registry: {response.strip()}')
    return f'Registry key [{path}]:\n{response.strip()}'
