$ErrorActionPreference = 'Stop'
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) {
    & (Join-Path $PSScriptRoot 'setup.ps1')
}
& $python (Join-Path $PSScriptRoot 'app.py') @args
if ($LASTEXITCODE -ne 0) { throw "DropDesk XP exited with code $LASTEXITCODE" }
