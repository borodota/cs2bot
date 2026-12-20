[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
Push-Location $PSScriptRoot
try {
    $python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $python)) { & .\setup.ps1 }
    New-Item -ItemType Directory -Force -Path release | Out-Null
    & $python -m pytest -q --junitxml=release/tests.xml
    if ($LASTEXITCODE -ne 0) { throw 'Tests failed.' }
    & $python -m PyInstaller --clean --noconfirm DropDeskXP.spec
    if ($LASTEXITCODE -ne 0) { throw 'Windows bundle failed.' }
    & $python tools\package.py
    if ($LASTEXITCODE -ne 0) { throw 'Portable bundle validation failed.' }
    Write-Host "Portable ZIP and checksums are in $PSScriptRoot\release"
} finally {
    Pop-Location
}
