# Smoke-test a Windows x64 package. The Directory test also needs Node.js and network for explicit setup.
[CmdletBinding(DefaultParameterSetName='MCPB')]
param(
    [Parameter(Mandatory, ParameterSetName='MCPB')][string]$Mcpb,
    [Parameter(Mandatory, ParameterSetName='Directory')][string]$Directory
)
$ErrorActionPreference = 'Stop'
$tempBase = [IO.Path]::GetFullPath([IO.Path]::GetTempPath())
$testRoot = Join-Path $tempBase ("Actilo test " + [guid]::NewGuid().ToString('N'))
$fixtureHome = Join-Path $testRoot 'profile'
$proc = $null
function Read-Reply([int]$Id) {
    $limit = [DateTime]::UtcNow.AddSeconds(90)
    while ([DateTime]::UtcNow -lt $limit) {
        $read = $proc.StandardOutput.ReadLineAsync()
        if (-not $read.Wait(90000) -or $null -eq $read.Result) { throw "Server disconnected during request $Id" }
        $message = $read.Result | ConvertFrom-Json
        if ($message.id -eq $Id) {
            if ($message.error) { throw ($message.error | ConvertTo-Json -Compress) }
            return $message.result
        }
    }
    throw "Request $Id timed out"
}
function Send-Request($Request) {
    $Request.jsonrpc = '2.0'
    $proc.StandardInput.WriteLine(($Request | ConvertTo-Json -Depth 10 -Compress))
    $proc.StandardInput.Flush()
}
try {
    [void][IO.Directory]::CreateDirectory($fixtureHome)
    if ($PSCmdlet.ParameterSetName -eq 'MCPB') {
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        $package = Join-Path $testRoot 'unpacked extension'
        [IO.Compression.ZipFile]::ExtractToDirectory((Resolve-Path -LiteralPath $Mcpb).Path, $package)
        $manifest = Get-Content -Raw -Encoding utf8 -LiteralPath (Join-Path $package 'manifest.json') | ConvertFrom-Json
        $exe = Join-Path $package 'runtime/Actilo.exe'
        $arguments = '--serve --profile ui-core'
        $declared = $manifest.tools
    } else {
        $source = (Resolve-Path -LiteralPath $Directory).Path
        $package = Join-Path $testRoot 'unpacked plugin'
        Copy-Item -LiteralPath $source -Destination $package -Recurse
        if (Test-Path -LiteralPath (Join-Path $package '.actilo-runtime')) {
            throw 'Pass the original Directory artifact without provisioned dependencies'
        }
        $exe = (Get-Command node.exe -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
        $arguments = '"' + (Join-Path $package 'server/start.cjs') + '"'
        $manifest = Get-Content -Raw -Encoding utf8 -LiteralPath (Join-Path $package '.claude-plugin/plugin.json') | ConvertFrom-Json
        if ($manifest.mcpServers.actilo.command -ne 'node' -or
            ($manifest.mcpServers.actilo.args -join ' ') -cne '${CLAUDE_PLUGIN_ROOT}/server/start.cjs') {
            throw 'Unexpected Directory launch configuration'
        }
        $declared = $manifest.metadata.tools
    }
    $start = New-Object Diagnostics.ProcessStartInfo
    $start.FileName = $exe
    $start.Arguments = $arguments
    $start.WorkingDirectory = $fixtureHome
    $start.UseShellExecute = $false
    $start.CreateNoWindow = $true
    $start.RedirectStandardInput = $true
    $start.RedirectStandardOutput = $true
    $start.RedirectStandardError = $true
    $start.EnvironmentVariables.Clear()
    foreach ($name in @('SystemRoot','windir','SystemDrive','ProgramData','ProgramFiles','USERNAME','USERDOMAIN')) {
        $value = [Environment]::GetEnvironmentVariable($name)
        if ($value) { $start.EnvironmentVariables[$name] = $value }
    }
    $start.EnvironmentVariables['PATH'] = (Join-Path $env:SystemRoot 'System32')
    $start.EnvironmentVariables['USERPROFILE'] = $fixtureHome
    $start.EnvironmentVariables['LOCALAPPDATA'] = Join-Path $fixtureHome 'Local'
    $start.EnvironmentVariables['APPDATA'] = Join-Path $fixtureHome 'Roaming'
    $start.EnvironmentVariables['TEMP'] = $fixtureHome
    $start.EnvironmentVariables['TMP'] = $fixtureHome
    if ($PSCmdlet.ParameterSetName -eq 'Directory') {
        $start.Arguments = '"' + (Join-Path $package 'install-runtime.cjs') + '"'
        $start.RedirectStandardInput = $false
        $start.RedirectStandardOutput = $false
        $start.RedirectStandardError = $false
        $installer = [Diagnostics.Process]::Start($start)
        try {
            if (-not $installer.WaitForExit(420000)) {
                $installer.Kill()
                throw 'Directory dependency installation timed out'
            }
            if ($installer.ExitCode -ne 0) { throw 'Directory dependency installation failed' }
        } finally {
            $installer.Dispose()
        }
        $start.Arguments = $arguments
        $start.RedirectStandardInput = $true
        $start.RedirectStandardOutput = $true
        $start.RedirectStandardError = $true
    }
    $start.StandardOutputEncoding = [Text.UTF8Encoding]::new($false)
    $proc = [Diagnostics.Process]::Start($start)
    $errors = $proc.StandardError.ReadToEndAsync()
    Send-Request @{id=1; method='initialize'; params=@{protocolVersion='2025-11-25'; capabilities=@{}; clientInfo=@{name='windows-package-test';version='1'}}}
    $init = Read-Reply 1
    Send-Request @{method='notifications/initialized'}
    Send-Request @{id=2; method='tools/list'; params=@{}}
    $listed = (Read-Reply 2).tools
    if ($init.serverInfo.version -ne $manifest.version -or $listed.Count -ne 12 -or
        (Compare-Object $listed.name $declared.name)) { throw 'Installed runtime and manifest differ' }
    Send-Request @{id=3; method='tools/call'; params=@{name='Session';arguments=@{operation='status'}}}
    $reply = Read-Reply 3
    $state = $reply.structuredContent
    if (-not $state) { $state = $reply.content[0].text | ConvertFrom-Json }
    if ($reply.isError -or $state.status -ne 'READY' -or $state.full_access -or
        -not $state.execution_privilege.allowed -or -not $state.native_components.wgc.available) {
        throw 'Standard-user session, clean trust store or native helper check failed'
    }
    $proc.StandardInput.Close()
    if (-not $proc.WaitForExit(20000) -or $proc.ExitCode -ne 0) { throw 'Server failed to shut down on EOF' }
    [pscustomobject]@{Version=$init.serverInfo.version; Tools=$listed.Count; NativeCapture=$true; FullAccess=$state.full_access}
} finally {
    if ($proc) {
        if (-not $proc.HasExited) { $proc.Kill(); $proc.WaitForExit() }
        if ($proc.ExitCode -ne 0 -and $errors) { [Console]::Error.WriteLine($errors.GetAwaiter().GetResult()) }
        $proc.Dispose()
    }
    $absolute = [IO.Path]::GetFullPath($testRoot)
    if ([IO.Path]::GetDirectoryName($absolute) -eq $tempBase.TrimEnd('\') -and
        [IO.Path]::GetFileName($absolute) -match '^Actilo test [0-9a-f]{32}$' -and
        (Test-Path -LiteralPath $absolute)) {
        Remove-Item -LiteralPath $absolute -Recurse -Force
    }
}
