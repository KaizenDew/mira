# Mira — Windows Sistem Tepsisi (Arka Plan) Modu
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$venvPy = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPy)) {
    & (Join-Path $PSScriptRoot "setup.ps1")
}

Write-Host "`n  MIRA sistem tepsisinde başlatılıyor (sağ alt köşede ikonu göreceksin)...`n" -ForegroundColor Cyan
& $venvPy -m mira.tray
