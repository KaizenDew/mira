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

# Arkada kalmış eski bir Mira portları tutuyorsa yenisi başlayamaz ve eski kod çalışmaya devam eder: kapat
$ports = @([int]$port)
foreach ($line in $envFile) { if ($line -match "^\s*LAN_HTTPS_PORT\s*=\s*(\d+)") { $ports += [int]$Matches[1] } }
$owners = Get-NetTCPConnection -LocalPort $ports -State Listen -ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess -Unique
foreach ($procId in $owners) {
    $cmd = (Get-CimInstance Win32_Process -Filter "ProcessId=$procId" -ErrorAction SilentlyContinue).CommandLine
    if ($cmd -match "mira\.(lan|server)") {
        Write-Host "  Eski Mira kapatılıyor (PID $procId)..." -ForegroundColor Yellow
        Stop-Process -Id $procId -Force -ErrorAction SilentlyContinue
    } elseif ($cmd) {
        Write-Host "  Uyarı: port başka bir program tarafından kullanılıyor: $cmd" -ForegroundColor Red
    }
}
if ($owners) { Start-Sleep -Milliseconds 800 }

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
