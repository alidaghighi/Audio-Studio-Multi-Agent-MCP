<#
.SYNOPSIS
    Generates or writes OS-aware MCP client configuration for Claude Desktop, Cursor, VS Code, Python agents, generic MCP, or ChatGPT.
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

& $VenvCli configure-client @PassThruArgs
exit $LASTEXITCODE
