<#
.SYNOPSIS
    Safe Windows uninstall wrapper. Removes browser-profile/temp/logs (and optionally .venv)
    while preserving all user audio, projects, exports, backups, and external Audio Studio.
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

& $VenvCli uninstall @PassThruArgs
exit $LASTEXITCODE
