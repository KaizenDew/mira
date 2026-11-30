# Mira — yeni bir Windows bilgisayara (ör. evdeki) tek tıkla kurulum.
# Kur.bat'a çift tıkla. Eksikse Git, Python 3.12 ve Node.js LTS'i winget ile kurar, projeyi hazırlar,
# API anahtarlarını sorar, masaüstüne kısayol koyar, açılışta başlatmayı sorar ve Mira'yı başlatır. Tekrar çalıştırmak güvenlidir (günceller).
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

# ---- 4) API anahtarları (.env). Boş bırakılan alan sonra .env'den ya da web arayüzünün ayarlarından girilebilir.
$envPath = Join-Path $root ".env"
if (-not (Test-Path $envPath)) { Copy-Item (Join-Path $root ".env.example") $envPath }
$envText = [IO.File]::ReadAllText($envPath)

function Set-EnvValue([string]$Name, [string]$Value) {
    $line = "$Name=$Value"
    $re = [regex]"(?m)^[ \t]*#?[ \t]*$Name[ \t]*=[^\r\n]*"
    if ($re.IsMatch($script:envText)) {
        # İlk eşleşen satırı (yorum satırı da olabilir) değiştir; anahtar '$' içerse de olduğu gibi yazılır
        $script:envText = $re.Replace($script:envText, [Text.RegularExpressions.MatchEvaluator]({ param($m) $line }.GetNewClosure()), 1)
    } else {
        $script:envText = $script:envText.TrimEnd() + "`r`n$line`r`n"
    }
}

# 4a) Yapay zekâ: istediğin kadar sağlayıcı. İlk girilen ana sağlayıcı olur, diğerleri yedek.
$providers = @(
    @{ Id = "anthropic"; Name = "Anthropic Claude";        Url = "https://console.anthropic.com/settings/keys" },
    @{ Id = "openai";    Name = "OpenAI (ChatGPT)";        Url = "https://platform.openai.com/api-keys" },
    @{ Id = "gemini";    Name = "Google Gemini (ücretsiz katman, canlı ses ve ekranı görme)"; Url = "https://aistudio.google.com/apikey" },
    @{ Id = "nvidia";    Name = "NVIDIA NIM (ücretsiz)";   Url = "https://build.nvidia.com" },
    @{ Id = "groq";      Name = "Groq (çok hızlı)";        Url = "https://console.groq.com/keys" },
    @{ Id = "openrouter";Name = "OpenRouter (yüzlerce model tek anahtar)"; Url = "https://openrouter.ai/keys" },
    @{ Id = "deepseek";  Name = "DeepSeek";                Url = "https://platform.deepseek.com/api_keys" },
    @{ Id = "mistral";   Name = "Mistral AI";              Url = "https://console.mistral.ai/api-keys" },
    @{ Id = "xai";       Name = "xAI Grok";                Url = "https://console.x.ai" }
)
$configured = @()
foreach ($p in $providers) {
    $var = ($p.Id.ToUpper()) + "_API_KEY"
    if ($envText -match "(?m)^\s*$var\s*=\s*(?!nvapi-BURAYA)\S{8,}") { $configured += $p.Id }
}
Write-Host "`n[?] Yapay zekâ sağlayıcıları. Mira birini ana model, kalanları yedek olarak kullanır (biri düşerse ötekine geçer)." -ForegroundColor Yellow
if ($configured.Count -gt 0) { Write-Host "    Zaten girilmiş: $($configured -join ', ')" -ForegroundColor Gray }
for ($i = 0; $i -lt $providers.Count; $i++) { Write-Host ("    {0}) {1}" -f ($i + 1), $providers[$i].Name) }
Write-Host "    Ayrıca: Ollama (bu bilgisayarda, internetsiz) için 'o' yaz." -ForegroundColor Gray
$pick = (Read-Host "    Hangilerini ekleyelim? (ör. 1,3 — boş Enter: atla)").Trim()
$order = @()
foreach ($tok in ($pick -split "[,\s]+" | Where-Object { $_ })) {
    if ($tok -eq "o") {
        Set-EnvValue "OLLAMA_ENABLED" "true"
        $m = (Read-Host "    Ollama modeli (boş: qwen3:8b)").Trim()
        if ($m) { Set-EnvValue "OLLAMA_MODEL" $m }
        $order += "ollama"; continue
    }
    $n = 0
    if (-not [int]::TryParse($tok, [ref]$n) -or $n -lt 1 -or $n -gt $providers.Count) { continue }
    $p = $providers[$n - 1]
    Write-Host "    $($p.Name) anahtarı: $($p.Url)" -ForegroundColor Gray
    $k = (Read-Host "    Anahtarı yapıştır").Trim()
    if ($k) { Set-EnvValue (($p.Id.ToUpper()) + "_API_KEY") $k; $order += $p.Id }
}
if ($order.Count -gt 0 -and ($envText -notmatch "(?m)^\s*AI_PROVIDER\s*=\s*\S+")) { Set-EnvValue "AI_PROVIDER" $order[0] }
if ($order -contains "anthropic" -and ($envText -notmatch "(?m)^\s*AI_CODE_PROVIDER\s*=\s*\S+")) {
    $c = (Read-Host "    Kod istekleri Claude'a gitsin mi? (E/h)").Trim().ToLower()
    if ($c -ne "h") { Set-EnvValue "AI_CODE_PROVIDER" "anthropic" }
}

# 4b) Yedek: yerel, bulut ya da ikisi birden
if ($envText -notmatch "(?m)^\s*BACKUP_MODE\s*=\s*\S+") {
    $cloud = @()
    if ($env:OneDrive -and (Test-Path $env:OneDrive)) { $cloud += "OneDrive" }
    foreach ($d in @("$HOME\Google Drive", "$HOME\My Drive")) { if (Test-Path $d) { $cloud += "Google Drive"; break } }
    if (Test-Path (Join-Path $env:LOCALAPPDATA "Dropbox\info.json")) { $cloud += "Dropbox" }
    $found = if ($cloud.Count) { "bulunan bulut: " + ($cloud -join ", ") } else { "bulut klasörü bulunamadı; Google'a bağlanırsan doğrudan Google Drive'a yüklenir" }
    Write-Host "`n[?] Hafıza yedeği nereye alınsın? ($found)" -ForegroundColor Yellow
    Write-Host "    1) Bu bilgisayar (yerel)"
    Write-Host "    2) Bulut"
    Write-Host "    3) İkisi birden (önerilen)"
    $b = (Read-Host "    Seçim (boş: 3)").Trim()
    $mode = switch ($b) { "1" { "local" } "2" { "cloud" } default { "both" } }
    Set-EnvValue "BACKUP_MODE" $mode
    if ($mode -ne "local" -and $cloud.Count -eq 0) {
        Set-EnvValue "BACKUP_CLOUD" "gdrive"
        Write-Host "    Kurulumdan sonra Google'a bağlan (http://127.0.0.1:8765/api/google/login); yedek Drive'daki 'Mira-Yedek' klasörüne gider." -ForegroundColor Gray
    }
}
[IO.File]::WriteAllText($envPath, $envText, (New-Object Text.UTF8Encoding($false)))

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

# Açılışta başlatma yalnızca kullanıcı isterse açılır. Daha önce açıldıysa (güncelleme) sormadan yenilenir.
$startupLink = Join-Path ([Environment]::GetFolderPath("Startup")) "Mira.lnk"
if (Test-Path $startupLink) {
    & (Join-Path $root "autostart.ps1")
} else {
    $a = (Read-Host "`n[?] Windows açılınca Mira otomatik başlasın mı? (e/H)").Trim().ToLower()
    if ($a -in @("e", "evet", "y", "yes")) {
        & (Join-Path $root "autostart.ps1")
    } else {
        Write-Host "    Otomatik başlatma kapalı. Sonra açmak için: .\autostart.ps1" -ForegroundColor Gray
    }
}

# ---- 6) Başlat
Write-Host "`n[+] Kurulum tamam. Mira: $root" -ForegroundColor Green
Write-Host "    Kapatmak/açmak: masaüstündeki 'Mira' kısayolu. Açılışta başlatma: .\autostart.ps1 (aç) / .\autostart.ps1 -Off (kapat)" -ForegroundColor Gray
Write-Host "    Çoklu ekran: Mira hangi ekranda çalışıyorsan onu görür; 'iki ekrana da bak' ya da '2. ekrana bak' diyebilirsin." -ForegroundColor Gray
if (-not $NoStart) {
    Write-Host "[*] Mira başlatılıyor, tarayıcı birazdan açılacak..." -ForegroundColor Cyan
    Start-Process -FilePath $psExe -ArgumentList $startArgs -WorkingDirectory $root -WindowStyle Hidden
}
