# Mira — Başlatma Scripti (Windows)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$venvPy = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPy)) {
    Write-Host "[*] İlk çalıştırma algılandı, kurulum başlatılıyor..." -ForegroundColor Cyan
    & (Join-Path $PSScriptRoot "setup.ps1")
}

if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
}

$port = 8765
$envFile = Get-Content ".env" -ErrorAction SilentlyContinue
foreach ($line in $envFile) {
    if ($line -match "^\s*PORT\s*=\s*(\d+)") { $port = $Matches[1] }
}

$url = "http://127.0.0.1:$port"
Write-Host "`n  MIRA başlatılıyor -> $url`n" -ForegroundColor Cyan

# Sunucu açılınca tarayıcıyı arka planda aç
Start-Job -ScriptBlock {
    param($targetUrl)
    Start-Sleep -Seconds 2
    Start-Process $targetUrl
} -ArgumentList $url | Out-Null

& $venvPy -m uvicorn mira.server:app --host 127.0.0.1 --port $port
