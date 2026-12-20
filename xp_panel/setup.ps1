[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
Push-Location $PSScriptRoot
try {
    if ($env:OS -ne 'Windows_NT' -or -not [Environment]::Is64BitOperatingSystem) {
        throw 'DropDesk XP requires Windows x64.'
    }
    $python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
    $check = 'import sys,struct,sysconfig; sys.exit(0 if sys.version_info[:2]==(3,12) and struct.calcsize(''P'')==8 and sysconfig.get_platform()==''win-amd64'' else 1)'
    if (-not (Test-Path -LiteralPath $python)) {
        $base = Get-Command python.exe -ErrorAction SilentlyContinue
        $ready = $false
        if ($base) {
            & $base.Source -c $check
            $ready = ($LASTEXITCODE -eq 0)
        }
        if ($ready) {
            & $base.Source -m venv .venv
        } elseif (Get-Command py.exe -ErrorAction SilentlyContinue) {
            & py.exe -3.12 -m venv .venv
        } else {
            throw 'Install CPython 3.12 x64 from python.org or use the portable ZIP.'
        }
        if ($LASTEXITCODE -ne 0) { throw 'Could not create .venv with CPython 3.12.' }
    }
    & $python -c $check
    if ($LASTEXITCODE -ne 0) { throw 'The local .venv must use CPython 3.12 x64.' }
    & $python -m pip --disable-pip-version-check install --only-binary=:all: -r requirements-build.txt
    if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed.' }
    & $python -m pip check
    if ($LASTEXITCODE -ne 0) { throw 'Dependency verification failed.' }
    Write-Host 'DropDesk XP is ready. Run .\run.ps1'
} finally {
    Pop-Location
}
