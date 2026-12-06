[CmdletBinding()]
param(
    [string]$PythonPath,
    [string]$OutputPath = 'dist/setup/desktop-regression.xml',
    [ValidateSet('careful', 'balanced', 'fast', 'turbo')]
    [string]$Speed = 'balanced'
)

$ErrorActionPreference = 'Stop'
$project = Split-Path -Parent $PSScriptRoot
Push-Location -LiteralPath $project
$previousOptIn = $env:ACTILO_DESKTOP_TESTS
try {
    if (-not [Environment]::UserInteractive) {
        throw 'The desktop release gate requires an interactive Windows session.'
    }
    if (-not $PythonPath) { $PythonPath = Join-Path $project '.venv/Scripts/python.exe' }
    $interpreter = (Get-Item -LiteralPath $PythonPath).FullName
    $report = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($OutputPath)
    [IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($report)) | Out-Null
    $env:ACTILO_DESKTOP_TESTS = '1'
    Write-Host "Running $Speed on the real desktop. Leave the pointer and keyboard idle until pytest finishes."
    & $interpreter -B scripts/desktop_pytest.py tests/desktop --fixture-cursor --fixture-speed $Speed -q -rs "--junitxml=$report"
    if ($LASTEXITCODE -ne 0) { throw "Desktop tests failed with exit code $LASTEXITCODE. Report: $report" }
    [xml]$results = Get-Content -Raw -LiteralPath $report
    $cases = $results.SelectNodes('//testcase')
    $skipped = $results.SelectNodes('//testcase/skipped')
    if ($cases.Count -le $skipped.Count) { throw 'No desktop checks passed.' }
    foreach ($skip in $skipped) {
        $case = $skip.ParentNode.name
        if (($case -eq 'test_existing_cursor_restriction_refuses_a_press_at_unreachable_target' -and
              $skip.message -like '*No existing cursor restriction excludes the fixture*') -or
            ($case -eq 'test_real_wgc_observes_covered_window_but_click_requires_foreground' -and
              $skip.message -like '*could not import*windows_capture*')) { continue }
        throw "Unexpected desktop test skip in $case ($($skip.message))"
    }
    Write-Host "Desktop gate passed ($($cases.Count - $skipped.Count) passed, $($skipped.Count) conditional skips). Report: $report"
}
finally {
    $env:ACTILO_DESKTOP_TESTS = $previousOptIn
    Pop-Location
}
