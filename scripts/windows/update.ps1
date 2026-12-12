<#
.SYNOPSIS
    Checks upstream commit alignment and prints guided update steps without mutating external Audio Studio.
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

& $VenvCli update @PassThruArgs
exit $LASTEXITCODE
