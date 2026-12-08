# Mira — Tek Komutla Kurulum Scripti (Windows)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
# Çıktı bir dosyaya yönlendirildiğinde (kurulum kaydı) Türkçe harfler bozulmasın
try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch {}

Write-Host "`n========================================" -ForegroundColor Cyan
Write-Host "  MIRA - Kurulum Başlatılıyor" -ForegroundColor Cyan
Write-Host "========================================`n" -ForegroundColor Cyan

# Mira Python 3.12 ile test edilir (CI). Daha eskisi yarı yolda bozulabilir: kabul etme.
# Dönen değer: çalıştırılacak program ve önüne eklenecek argümanlar (ör. "py" + "-3.12").
function Find-Python {
    $candidates = @(@("py", "-3.13"), @("py", "-3.12"), @("python"), @("python3"))
    foreach ($c in $candidates) {
        $cmd = $c[0]; $pre = @($c | Select-Object -Skip 1)
        try {
            $out = & $cmd @pre --version 2>&1
            if ($LASTEXITCODE -eq 0 -and "$out" -match "Python 3\.(1[2-9]|[2-9][0-9])\b") {
                $found = @($cmd) + $pre
                return , $found
            }
        } catch {}
    }
    $paths = @(
        "$env:LOCALAPPDATA\Programs\Python\Python313\python.exe",
        "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe",
        "C:\Program Files\Python313\python.exe",
        "C:\Program Files\Python312\python.exe"
    )
    foreach ($p in $paths) {
        if (Test-Path $p) { return , @($p) }
    }
    return $null
}

$py = Find-Python
if (-not $py) {
    Write-Host "[!] Python 3.12 ya da daha yenisi bulunamadı." -ForegroundColor Yellow
    if (Get-Command winget -ErrorAction SilentlyContinue) {
        Write-Host "[*] winget ile Python 3.12 kuruluyor..." -ForegroundColor Cyan
        winget install --id Python.Python.3.12 -e --source winget --accept-package-agreements --accept-source-agreements --silent
        # winget yeni programı bu pencerenin PATH'ine eklemez
        $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [Environment]::GetEnvironmentVariable("Path", "User")
        $py = Find-Python
    }
    if (-not $py) {
        Write-Host "[X] Lütfen https://www.python.org/downloads/ adresinden Python 3.12+ kurup tekrar çalıştırın." -ForegroundColor Red
        exit 1
    }
}

Write-Host "[+] Python bulundu: $($py -join ' ')" -ForegroundColor Green

if (-not (Test-Path ".venv")) {
    Write-Host "[*] Sanal ortam (.venv) oluşturuluyor..." -ForegroundColor Cyan
    $pyExe = $py[0]; $pyPre = @($py | Select-Object -Skip 1)
    & $pyExe @pyPre -m venv .venv
}

$venvPy = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
Write-Host "[*] Python bağımlılıkları kuruluyor (requirements.txt)..." -ForegroundColor Cyan
& $venvPy -m pip install --upgrade pip -q
& $venvPy -m pip install -r requirements.txt -c constraints.txt
if ($LASTEXITCODE -ne 0) {
    Write-Host "[X] Python paketleri kurulamadı (internet bağlantısını kontrol edip tekrar çalıştır)." -ForegroundColor Red
    exit 1
}

if (Get-Command npm -ErrorAction SilentlyContinue) {
    Write-Host "[*] React Web HUD kuruluyor ve derleniyor (web/)..." -ForegroundColor Cyan
    Push-Location (Join-Path $PSScriptRoot "web")
    # package-lock.json varken 'npm ci' her bilgisayarda birebir aynı sürümleri kurar
    if (Test-Path "package-lock.json") { npm ci } else { npm install }
    npm run build
    $webOk = $LASTEXITCODE -eq 0
    Pop-Location
    if (-not $webOk) { Write-Host "[!] Web arayüzü derlenemedi; yukarıdaki hataya bak." -ForegroundColor Yellow }
} else {
    Write-Host "[!] Node.js/npm bulunamadı. React HUD'u derlemek için Node.js 20+ kurup 'cd web; npm install; npm run build' çalıştırın." -ForegroundColor Yellow
}

if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    Write-Host "`n[+] Ayar dosyası oluşturuldu: $PSScriptRoot\.env" -ForegroundColor Green
}

Write-Host "`n[+] Kurulum tamamlandı! Başlatmak için: .\start.ps1" -ForegroundColor Green
Write-Host "    İlk açılışta Ayarlar > Yapay zekâ bölümünden bir anahtar gir (en kolayı ücretsiz Gemini anahtarı" -ForegroundColor White
Write-Host "    ya da internetsiz Ollama). Yeniden başlatmak gerekmez.`n" -ForegroundColor White
