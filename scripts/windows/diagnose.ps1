<#
.SYNOPSIS
    Runs environment, upstream-integrity, server, and optional live browser diagnostics.
#>
[CmdletBinding()]
param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$PassThruArgs
)

$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$VenvCli = Join-Path $RepoRoot ".venv\Scripts\ai-audiostudio.exe"

if (-not (Test-Path $VenvCli)) {
    throw "Virtual environment CLI not found at '$VenvCli'. Run scripts\windows\install.ps1 first."
}

& $VenvCli diagnose @PassThruArgs
exit $LASTEXITCODE
