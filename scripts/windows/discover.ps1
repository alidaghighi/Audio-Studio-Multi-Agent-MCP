<#
.SYNOPSIS
    Cross-platform Phase 1 discovery wrapper for Windows.
.DESCRIPTION
    Invokes scripts/discover.py using the project-local virtual environment when available,
    preserving paths with spaces and avoiding hardcoded machine paths.
#>
[CmdletBinding()]
param(
    [string]$InstallRoot = "",
    [string]$AudioStudioPath = "",
    [ValidateSet("auto", "windows", "macos", "linux")]
    [string]$Platform = "auto",
    [switch]$SparseCheckout,
    [switch]$NonInteractive
)

$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$ScriptPath = Join-Path $RepoRoot "scripts\discover.py"
$VenvPython = Join-Path $RepoRoot ".venv\Scripts\python.exe"

if (Test-Path $VenvPython) {
    $PythonExe = $VenvPython
} else {
    $cmd = Get-Command python -ErrorAction SilentlyContinue
    if (-not $cmd) {
        throw "Python 3.12+ not found. Run 'uv venv .venv --python 3.12' or install Python 3.12+."
    }
    $PythonExe = $cmd.Source
}

$pyArgs = @($ScriptPath, "--platform", $Platform)
if ($InstallRoot) { $pyArgs += @("--install-root", $InstallRoot) }
if ($AudioStudioPath) { $pyArgs += @("--audio-studio-path", $AudioStudioPath) }
if ($SparseCheckout) { $pyArgs += "--sparse-checkout" }
if ($NonInteractive) { $pyArgs += "--non-interactive" }

& $PythonExe @pyArgs
exit $LASTEXITCODE
