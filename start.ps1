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
$owners = @(Get-NetTCPConnection -LocalPort $ports -State Listen -ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess -Unique)
$allProcs = @(Get-CimInstance Win32_Process -ErrorAction SilentlyContinue)
# uvicorn --reload sunucuyu ayrı bir işçi süreçte (multiprocessing spawn) çalıştırır. İşçinin komut satırında
# "mira" geçmez ve ebeveyni kapatılınca kendisi kapanmaz; portu devraldığı için eski (ör. anahtarsız) ayarlarla
# istek almaya devam eder. Bu yüzden Mira sunucularının yanında işçilerini de kapat: ebeveyni bir Mira
# sunucusu olan ya da ebeveyni ölmüş olup portu hâlâ o ölü süreç adına tutan işçiler.
$miraPids = @($allProcs | Where-Object { $_.CommandLine -match "mira\.(lan|server)" } | ForEach-Object { [int]$_.ProcessId })
$stalePids = @($miraPids)
foreach ($p in $allProcs) {
    if ($p.CommandLine -match "spawn_main\(parent_pid=(\d+)") {
        $parentId = [int]$Matches[1]
        if (($miraPids -contains $parentId) -or (($owners -contains $parentId) -and -not ($allProcs | Where-Object { $_.ProcessId -eq $parentId }))) {
            $stalePids += [int]$p.ProcessId
        }
    }
}
foreach ($procId in $stalePids) {
    Write-Host "  Eski Mira kapatılıyor (PID $procId)..." -ForegroundColor Yellow
    Stop-Process -Id $procId -Force -ErrorAction SilentlyContinue
}
foreach ($procId in $owners) {
    if ($stalePids -contains [int]$procId) { continue }
    $cmd = ($allProcs | Where-Object { $_.ProcessId -eq $procId }).CommandLine
    if ($cmd) { Write-Host "  Uyarı: port başka bir program tarafından kullanılıyor: $cmd" -ForegroundColor Red }
}
if ($stalePids) { Start-Sleep -Milliseconds 800 }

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

# Tarayıcısız sesli Mira: arka planda "Hey Mira" ya da Ctrl+Alt+M (mira\desktop_voice.py).
# .env'de DESKTOP_VOICE=off ise başlamaz. Eski kopyası yeni kodla değişsin diye önce kapatılır.
$desktopVoice = $true
foreach ($line in $envFile) { if ($line -match "^\s*DESKTOP_VOICE\s*=\s*(off|false|0|kapali|kapalı)\s*$") { $desktopVoice = $false } }
Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object { $_.CommandLine -match "mira\.desktop_voice" } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
if ($desktopVoice -and (Test-Path $venvPyw)) {
    Start-Process -FilePath $venvPyw -ArgumentList "-m", "mira.desktop_voice" -WorkingDirectory $PSScriptRoot
    Write-Host "  Sesli Mira arka planda: 'Hey Mira' ya da Ctrl+Alt+M" -ForegroundColor Green
}

# Evin dışından erişim: Cloudflare Tunnel'ı da başlat. İki yol var:
#  - .env'de CLOUDFLARE_TUNNEL_TOKEN (tünel Cloudflare panelinde oluşturulduysa)
#  - data\cloudflared.yml (tünel bu bilgisayarda 'cloudflared tunnel create' ile oluşturulduysa)
# Tünel yalnızca http://localhost:$port adresine iletir; giriş Cloudflare Access ve Mira'nın anahtarıyla yapılır.
$tunnelToken = ""
foreach ($line in $envFile) { if ($line -match "^\s*CLOUDFLARE_TUNNEL_TOKEN\s*=\s*(\S+)") { $tunnelToken = $Matches[1] } }
$tunnelConfig = Join-Path $PSScriptRoot "data\cloudflared.yml"
if ($tunnelToken -or (Test-Path $tunnelConfig)) {
    $cloudflared = (Get-Command cloudflared -ErrorAction SilentlyContinue).Source
    foreach ($p in @("${env:ProgramFiles(x86)}\cloudflared\cloudflared.exe", "$env:ProgramFiles\cloudflared\cloudflared.exe")) {
        if (-not $cloudflared -and (Test-Path $p)) { $cloudflared = $p }
    }
    if ($cloudflared) {
        $pidFile = Join-Path $PSScriptRoot "data\cloudflared.pid"
        if (Test-Path $pidFile) {
            # Önceki başlatmanın tüneli (yalnızca Mira'nın başlattığı; başka cloudflared'lere dokunma)
            $oldPid = [int](Get-Content $pidFile -ErrorAction SilentlyContinue | Select-Object -First 1)
            $old = Get-CimInstance Win32_Process -Filter "ProcessId=$oldPid" -ErrorAction SilentlyContinue
            if ($old -and $old.Name -eq "cloudflared.exe") { Stop-Process -Id $oldPid -Force -ErrorAction SilentlyContinue }
        }
        New-Item -ItemType Directory -Force (Split-Path $pidFile) | Out-Null
        if ($tunnelToken) {
            # Jeton komut satırında görünmesin diye ortam değişkeniyle verilir
            $env:TUNNEL_TOKEN = $tunnelToken
            $tunnel = Start-Process -FilePath $cloudflared -ArgumentList "tunnel", "--no-autoupdate", "run" -WindowStyle Hidden -PassThru
            Remove-Item Env:TUNNEL_TOKEN
        } else {
            $tunnel = Start-Process -FilePath $cloudflared -ArgumentList "tunnel", "--no-autoupdate", "--config", "`"$tunnelConfig`"", "run" -WindowStyle Hidden -PassThru
        }
        Set-Content -Path $pidFile -Value $tunnel.Id
        Write-Host "  Uzak erişim tüneli açıldı (cloudflared PID $($tunnel.Id))" -ForegroundColor Green
    } else {
        Write-Host "  Uyarı: tünel ayarlı ama cloudflared kurulu değil (winget install Cloudflare.cloudflared)." -ForegroundColor Yellow
    }
}

if ($lanMode) {
    # Telefon asistanı için ek HTTPS dinleyici (aynı Wi-Fi). Bu modda kod değişikliğinde otomatik yenileme yok.
    & $venvPy -m mira.lan
} else {
    & $venvPy -m uvicorn mira.server:app --host 127.0.0.1 --port $port --reload --reload-dir mira
}
