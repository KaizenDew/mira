# Mira — Başlatma Scripti (Windows)
# Geliştirirken kod değişince sunucunun kendini yenilemesi için: .\start.ps1 -Dev
param([switch]$Dev)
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
# Yalnızca bu klasördeki Mira'yı (ya da portumuzu tutanı) kapat: başka klasörden çalışan ikinci bir Mira'ya
# veya bir teste dokunma. venv'in python.exe'si asıl yorumlayıcıyı alt süreç olarak açtığı için ebeveyne de bakılır.
$venvRoot = (Join-Path $PSScriptRoot ".venv\").ToLower()
$fromHere = {
    param($proc)
    if ($proc.ExecutablePath -and $proc.ExecutablePath.ToLower().StartsWith($venvRoot)) { return $true }
    $parent = $allProcs | Where-Object { $_.ProcessId -eq $proc.ParentProcessId } | Select-Object -First 1
    return [bool]($parent -and $parent.ExecutablePath -and $parent.ExecutablePath.ToLower().StartsWith($venvRoot))
}
$miraPids = @($allProcs | Where-Object {
        $_.CommandLine -match "mira\.(lan|server)" -and ((& $fromHere $_) -or ($owners -contains [int]$_.ProcessId))
    } | ForEach-Object { [int]$_.ProcessId })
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
# Mira jetonu Windows'un kullanıcı şifrelemesiyle (DPAPI) "dpapi:..." olarak saklar (mira\secret_store.py)
if ($tunnelToken -like "dpapi:*") {
    try {
        Add-Type -AssemblyName System.Security
        $blob = [Convert]::FromBase64String($tunnelToken.Substring(6))
        $plain = [System.Security.Cryptography.ProtectedData]::Unprotect($blob, $null, [System.Security.Cryptography.DataProtectionScope]::CurrentUser)
        $tunnelToken = [System.Text.Encoding]::UTF8.GetString($plain)
    } catch {
        Write-Host "  Uyarı: tünel jetonu çözülemedi (başka bilgisayardan kopyalanmış olabilir); Ayarla.bat ile yeniden gir." -ForegroundColor Yellow
        $tunnelToken = ""
    }
}
$tunnelConfig = Join-Path $PSScriptRoot "data\cloudflared.yml"
if ($tunnelToken -or (Test-Path $tunnelConfig)) {
    $cloudflared = (Get-Command cloudflared -ErrorAction SilentlyContinue).Source
    foreach ($p in @("${env:ProgramFiles(x86)}\cloudflared\cloudflared.exe", "$env:ProgramFiles\cloudflared\cloudflared.exe")) {
        if (-not $cloudflared -and (Test-Path $p)) { $cloudflared = $p }
    }
    if ($cloudflared) {
        $pidFile = Join-Path $PSScriptRoot "data\cloudflared.pid"
        $watchPidFile = Join-Path $PSScriptRoot "data\cloudflared-watch.pid"
        # Önceki başlatmanın bekçisi ve tüneli (yalnızca Mira'nın başlattıkları; başka cloudflared'lere dokunma).
        # Önce bekçi kapatılır, yoksa kapatılan tüneli hemen yeniden açar.
        if (Test-Path $watchPidFile) {
            $oldWatch = [int](Get-Content $watchPidFile -ErrorAction SilentlyContinue | Select-Object -First 1)
            $w = Get-CimInstance Win32_Process -Filter "ProcessId=$oldWatch" -ErrorAction SilentlyContinue
            if ($w -and $w.CommandLine -match "tunnel\.ps1") { Stop-Process -Id $oldWatch -Force -ErrorAction SilentlyContinue }
        }
        if (Test-Path $pidFile) {
            $oldPid = [int](Get-Content $pidFile -ErrorAction SilentlyContinue | Select-Object -First 1)
            $old = Get-CimInstance Win32_Process -Filter "ProcessId=$oldPid" -ErrorAction SilentlyContinue
            if ($old -and $old.Name -eq "cloudflared.exe") { Stop-Process -Id $oldPid -Force -ErrorAction SilentlyContinue }
        }
        New-Item -ItemType Directory -Force (Split-Path $pidFile) | Out-Null
        # Bekçi: internet gelene kadar bekler, tüneli açar, kapanırsa yeniden açar (tunnel.ps1)
        $watchArgs = @("-NoProfile", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden", "-File", "`"$(Join-Path $PSScriptRoot 'tunnel.ps1')`"",
            "-Cloudflared", "`"$cloudflared`"", "-PidFile", "`"$pidFile`"")
        if (-not $tunnelToken) { $watchArgs += @("-Config", "`"$tunnelConfig`"") }
        if ($tunnelToken) { $env:TUNNEL_TOKEN = $tunnelToken }  # komut satırında görünmesin
        $watch = Start-Process -FilePath "powershell" -ArgumentList $watchArgs -WindowStyle Hidden -PassThru
        if ($tunnelToken) { Remove-Item Env:TUNNEL_TOKEN }
        Set-Content -Path $watchPidFile -Value $watch.Id
        Write-Host "  Uzak erişim tüneli başlatıldı (internet gelince bağlanır, koparsa yeniden açılır)" -ForegroundColor Green
    } else {
        Write-Host "  Uyarı: tünel ayarlı ama cloudflared kurulu değil (winget install Cloudflare.cloudflared)." -ForegroundColor Yellow
    }
}

if ($lanMode) {
    # Telefon asistanı için ek HTTPS dinleyici (aynı Wi-Fi). Bu modda kod değişikliğinde otomatik yenileme yok.
    & $venvPy -m mira.lan
} elseif ($Dev) {
    # Geliştirme: kod değişince yenilenir (uvicorn sunucuyu ayrı bir işçi süreçte çalıştırır)
    & $venvPy -m uvicorn mira.server:app --host 127.0.0.1 --port $port --reload --reload-dir mira
} else {
    & $venvPy -m uvicorn mira.server:app --host 127.0.0.1 --port $port
}
