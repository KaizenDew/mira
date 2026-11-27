# Mira — Başlatma Scripti (Windows)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$venvPy = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
$uvicornExe = Join-Path $PSScriptRoot ".venv\Scripts\uvicorn.exe"
$distIndex = Join-Path $PSScriptRoot "web\dist\index.html"
if (-not (Test-Path $venvPy) -or -not (Test-Path $uvicornExe) -or -not (Test-Path $distIndex)) {
    Write-Host "[*] Eksik paket veya React derlemesi algılandı, kurulum başlatılıyor..." -ForegroundColor Cyan
    & (Join-Path $PSScriptRoot "setup.ps1")
}

if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
}

$port = 8765
$envFile = Get-Content ".env" -ErrorAction SilentlyContinue
foreach ($line in $envFile) {
    if ($line -match "^\s*PORT\s*=\s*(\d+)") { $port = $Matches[1] }
    if ($line -match "^\s*LAN_HTTPS_PORT\s*=\s*\d+") { $lanMode = $true }
}

$url = "http://127.0.0.1:$port"
Write-Host "`n  MIRA başlatılıyor -> $url`n" -ForegroundColor Cyan

# Sunucu açılınca tarayıcıyı arka planda aç
Start-Job -ScriptBlock {
    param($targetUrl)
    Start-Sleep -Seconds 2
    Start-Process $targetUrl
} -ArgumentList $url | Out-Null

# Masaüstü mini HUD (dinlerken / konuşurken ekranın üstünde beliren küçük pencere)
$venvPyw = Join-Path $PSScriptRoot ".venv\Scripts\pythonw.exe"
if (Test-Path $venvPyw) {
    Start-Process -FilePath $venvPyw -ArgumentList "-m", "mira.desktop_hud" -WorkingDirectory $PSScriptRoot
}

if ($lanMode) {
    # Telefon asistanı için ek HTTPS dinleyici (aynı Wi-Fi). Bu modda kod değişikliğinde otomatik yenileme yok.
    & $venvPy -m mira.lan
} else {
    & $venvPy -m uvicorn mira.server:app --host 127.0.0.1 --port $port --reload --reload-dir mira
}
