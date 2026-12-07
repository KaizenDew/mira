# Mira — yeni bir Windows bilgisayara (ör. evdeki) tek tıkla kurulum.
# Kur.bat'a çift tıkla. Eksikse Git, Python 3.12 ve Node.js LTS'i winget ile kurar, projeyi hazırlar,
# kolay kurulum sihirbazını açar (Ayarla.bat), masaüstüne kısayol koyar ve Mira'yı başlatır. Tekrar çalıştırmak güvenlidir (günceller).
#   Kur.bat -NoStart         kurulumdan sonra başlatma
#   Kur.bat -Dir D:\mira     proje bu dosyanın yanında değilse nereye indirileceği
param([switch]$NoStart, [string]$Dir = (Join-Path $HOME "mira"))
$ErrorActionPreference = "Stop"
$Repo = "https://github.com/KaizenDew/mira.git"

function Update-Path {
    # winget kurduğu programı bu pencerenin PATH'ine eklemez; yeniden oku
    $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [Environment]::GetEnvironmentVariable("Path", "User")
}

function Install-WithWinget([string]$Id, [string]$Name) {
    if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
        Write-Host "[X] winget bulunamadı. $Name programını elle kurup tekrar dene (Microsoft Store > 'Uygulama Yükleyicisi' winget'i getirir)." -ForegroundColor Red
        return
    }
    Write-Host "[*] $Name kuruluyor (winget)..." -ForegroundColor Cyan
    winget install --id $Id -e --source winget --accept-package-agreements --accept-source-agreements --silent
    Update-Path
}

function Invoke-Git {
    # git ilerleme mesajlarını stderr'e yazar; PowerShell 5.1 bunu hata sanmasın
    $old = $ErrorActionPreference; $ErrorActionPreference = "Continue"
    try { & git @args 2>&1 | ForEach-Object { "$_" } } finally { $ErrorActionPreference = $old }
}

Write-Host "`n========================================" -ForegroundColor Cyan
Write-Host "  MIRA - Bilgisayara kurulum" -ForegroundColor Cyan
Write-Host "========================================`n" -ForegroundColor Cyan

# ---- 1) Proje: bu dosya projenin içindeyse onu kullan, değilse GitHub'dan indir
$root = $PSScriptRoot
if (-not (Test-Path (Join-Path $root "setup.ps1"))) {
    if (-not (Get-Command git -ErrorAction SilentlyContinue)) { Install-WithWinget "Git.Git" "Git" }
    if (-not (Get-Command git -ErrorAction SilentlyContinue)) { exit 1 }
    if (Test-Path (Join-Path $Dir ".git")) {
        Write-Host "[*] Proje güncelleniyor: $Dir" -ForegroundColor Cyan
        Invoke-Git -C $Dir pull --ff-only | Out-Host
    } else {
        Write-Host "[*] Proje indiriliyor: $Repo -> $Dir (GitHub girişi istenebilir)" -ForegroundColor Cyan
        Invoke-Git clone $Repo $Dir | Out-Host
        if (-not (Test-Path (Join-Path $Dir "setup.ps1"))) { Write-Host "[X] Proje indirilemedi." -ForegroundColor Red; exit 1 }
    }
    $root = $Dir
} elseif ((Test-Path (Join-Path $root ".git")) -and (Get-Command git -ErrorAction SilentlyContinue)) {
    $dirty = (& git -C $root status --porcelain 2>$null)
    if (-not $dirty) {
        Write-Host "[*] Son sürüm alınıyor (git pull)..." -ForegroundColor Cyan
        Invoke-Git -C $root pull --ff-only | Out-Host
    }
}
Set-Location $root

# ---- 2) Node.js (web arayüzünü derlemek için). Python'u setup.ps1 kendisi kurar.
if (-not (Get-Command npm -ErrorAction SilentlyContinue)) { Install-WithWinget "OpenJS.NodeJS.LTS" "Node.js LTS" }

# ---- 3) Python ortamı, paketler, web derlemesi
& (Join-Path $root "setup.ps1")
if (-not (Test-Path (Join-Path $root ".venv\Scripts\python.exe"))) {
    Write-Host "[X] Python ortamı kurulamadı; yukarıdaki hataya bak." -ForegroundColor Red
    exit 1
}

# ---- 4) Kolay kurulum sihirbazı: yapay zekâ anahtarı, ses, şehir, Google, Spotify, telefon, yedek, açılış.
# Her adım Enter ile atlanabilir; sonra Ayarla.bat ile ya da web arayüzünün Ayarlar bölümünden yapılır.
$envPath = Join-Path $root ".env"
if (-not (Test-Path $envPath)) { Copy-Item (Join-Path $root ".env.example") $envPath }
& (Join-Path $root ".venv\Scripts\python.exe") -m mira.kurulum --kurulum-icinde

# ---- 5) Kısayollar: masaüstü + (istenirse) Windows açılışında otomatik başlatma
$psExe = Join-Path $env:SystemRoot "System32\WindowsPowerShell\v1.0\powershell.exe"
$startArgs = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$(Join-Path $root 'start.ps1')`""
$shell = New-Object -ComObject WScript.Shell
$lnk = $shell.CreateShortcut((Join-Path ([Environment]::GetFolderPath("Desktop")) "Mira.lnk"))
$lnk.TargetPath = $psExe
$lnk.Arguments = $startArgs
$lnk.WorkingDirectory = $root
$lnk.WindowStyle = 7
$lnk.Description = "Mira asistanı"
$lnk.Save()
Write-Host "[+] Masaüstüne 'Mira' kısayolu kondu." -ForegroundColor Green

# Açılışta başlatma sihirbazda soruldu (Ayarla.bat ile değişir). Açıksa yolu güncel kalsın diye yenile.
if (Test-Path (Join-Path ([Environment]::GetFolderPath("Startup")) "Mira.lnk")) { & (Join-Path $root "autostart.ps1") | Out-Null }

# ---- 6) Başlat
Write-Host "`n[+] Kurulum tamam. Mira: $root" -ForegroundColor Green
Write-Host "    Kapatmak/açmak: masaüstündeki 'Mira' kısayolu. Açılışta başlatma: .\autostart.ps1 (aç) / .\autostart.ps1 -Off (kapat)" -ForegroundColor Gray
Write-Host "    Çoklu ekran: Mira hangi ekranda çalışıyorsan onu görür; 'iki ekrana da bak' ya da '2. ekrana bak' diyebilirsin." -ForegroundColor Gray
if (-not $NoStart) {
    Write-Host "[*] Mira başlatılıyor, tarayıcı birazdan açılacak..." -ForegroundColor Cyan
    Start-Process -FilePath $psExe -ArgumentList $startArgs -WorkingDirectory $root -WindowStyle Hidden
}
