$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $root
if (-not (Test-Path '.venv\Scripts\python.exe')) {
    throw 'Create the project virtual environment and install requirements.txt first.'
}
& '.venv\Scripts\python.exe' -m core.local_api
