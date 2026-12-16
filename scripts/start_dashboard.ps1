$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath (Join-Path $root 'dashboard')
if (-not (Test-Path 'node_modules')) { npm.cmd ci }
npm.cmd run dev
