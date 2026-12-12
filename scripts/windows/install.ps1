<#
.SYNOPSIS
    Cross-platform Windows installer for HeyPuter Audio Studio Multi-Agent MCP.
.DESCRIPTION
    Bootstraps the project-local Python virtual environment (via uv or python -m venv),
    ensures Playwright Chromium is installed, and runs `ai-audiostudio install`.
    Handles paths containing spaces safely and never modifies external Audio Studio files.
#>
[CmdletBinding()]
param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$PassThruArgs
)

$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$VenvCli = Join-Path $RepoRoot ".venv\Scripts\ai-audiostudio.exe"
$VenvPython = Join-Path $RepoRoot ".venv\Scripts\python.exe"

Push-Location $RepoRoot
try {
    if (-not (Test-Path $VenvCli)) {
        $uvCmd = Get-Command uv -ErrorAction SilentlyContinue
        if ($uvCmd) {
            Write-Host "Bootstrapping .venv with uv..."
            & $uvCmd.Source sync --python 3.12
            if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
        } else {
            $pyCmd = Get-Command python -ErrorAction SilentlyContinue
            if (-not $pyCmd) {
                throw "Neither 'uv' nor 'python' (3.12+) was found on PATH."
            }
            Write-Host "Bootstrapping .venv with python -m venv..."
            & $pyCmd.Source -m venv ".venv"
            if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
            & $VenvPython -m pip install --upgrade pip
            if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
            & $VenvPython -m pip install -e "."
            if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
        }
        Write-Host "Ensuring Playwright Chromium runtime is installed..."
        & $VenvPython -m playwright install chromium
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    }

    & $VenvCli install @PassThruArgs
    exit $LASTEXITCODE
} finally {
    Pop-Location
}
