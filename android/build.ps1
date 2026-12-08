# Mira Android uygulamasini derler. Araclar %LOCALAPPDATA% altinda aranir.
#   .\build.ps1            kendi telefonun icin (bilgisayarin sabit anahtariyla imzalanir)
#   .\build.ps1 -Release   GitHub'a konacak APK (yayin anahtariyla imzalanir, sifre sorulur)
param([switch]$Release)
$ErrorActionPreference = "Stop"
$tools = Join-Path $env:LOCALAPPDATA "Programs\mira-build-tools"
$jdk = Get-ChildItem (Join-Path $tools "jdk") -Directory -Filter "jdk-17*" -ErrorAction SilentlyContinue | Select-Object -First 1
$gradle = Join-Path $tools "gradle\gradle-8.11.1\bin\gradle.bat"
# SDK baska bir klasordeyse ANDROID_HOME (ya da ANDROID_SDK_ROOT) ile gosterilebilir
# Claude masaüstü uygulamasının içinden kurulan SDK, Windows'un yönlendirmesiyle uygulamanın kendi klasörüne düşer
$appSdk = Get-ChildItem (Join-Path $env:LOCALAPPDATA "Packages") -Directory -Filter "Claude_*" -ErrorAction SilentlyContinue |
    ForEach-Object { Join-Path $_.FullName "LocalCache\Local\Android\Sdk" }
$sdk = @($env:ANDROID_HOME, $env:ANDROID_SDK_ROOT, (Join-Path $env:LOCALAPPDATA "Android\Sdk")) + @($appSdk) |
    Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1
$missing = @()
if (-not $jdk) { $missing += "JDK 17 ($tools\jdk)" }
if (-not (Test-Path $gradle)) { $missing += "Gradle 8.11.1 ($gradle)" }
if (-not $sdk) { $missing += "Android SDK ($env:LOCALAPPDATA\Android\Sdk ya da ANDROID_HOME)" }
if ($missing) {
    throw "Derleme araclari bulunamadi: $($missing -join ', '). android\README.md dosyasina bak."
}

# "Hey Mira" ses modeli (Vosk, ~40 MB) uygulamaya gomulur; yoksa bir kere indirilir.
$model = Join-Path $PSScriptRoot "app\src\main\assets\vosk-model"
if (-not (Test-Path (Join-Path $model "am\final.mdl"))) {
    $name = "vosk-model-small-en-us-0.15"
    $zip = Join-Path $env:TEMP "$name.zip"
    $tmp = Join-Path $env:TEMP "mira-vosk"
    Write-Host "Hey Mira ses modeli indiriliyor (~40 MB)..."
    Invoke-WebRequest "https://alphacephei.com/vosk/models/$name.zip" -OutFile $zip
    if (Test-Path $tmp) { Remove-Item $tmp -Recurse -Force }
    Expand-Archive $zip -DestinationPath $tmp
    New-Item -ItemType Directory -Force (Split-Path $model) | Out-Null
    if (Test-Path $model) { Remove-Item $model -Recurse -Force }
    Move-Item (Join-Path $tmp $name) $model
    Remove-Item (Join-Path $model "README") -ErrorAction SilentlyContinue
    Remove-Item $zip, $tmp -Recurse -Force
}

# Sabit imza anahtari: telefon yeni surumu silmeden, verileri koruyarak uzerine kurabilsin.
# Ilk derlemede bilgisayarin hata ayiklama anahtari kopyalanir (telefondaki surum de onunla imzali).
# Bu dosyayi sakla: kaybolursa telefondaki uygulamayi bir kere silip yeniden kurmak gerekir.
$signing = Join-Path $PSScriptRoot "signing\mira.keystore"
if (-not (Test-Path $signing)) {
    $debugKey = Join-Path $env:USERPROFILE ".android\debug.keystore"
    if (Test-Path $debugKey) {
        New-Item -ItemType Directory -Force (Split-Path $signing) | Out-Null
        Copy-Item $debugKey $signing
        Write-Host "Imza anahtari sabitlendi: $signing"
    }
}

# Yayin anahtari (GitHub APK'lari): sifre yalnizca bu derlemenin ortam degiskeninde durur, dosyaya yazilmaz.
# Normal derlemede kullanilmaz; boylece kendi telefonuna giden APK hep ayni sabit anahtarla imzali kalir.
$clearPassword = $false
if ($Release) {
    $releaseKey = if ($env:MIRA_RELEASE_KEYSTORE) { $env:MIRA_RELEASE_KEYSTORE } else { Join-Path $PSScriptRoot "signing\release.keystore" }
    if (-not (Test-Path $releaseKey)) {
        throw "Yayin anahtari bulunamadi: $releaseKey. Olusturmak icin android\README.md > 'GitHub icin yayin APK'si' bolumune bak."
    }
    if (-not $env:MIRA_RELEASE_PASSWORD) {
        $secure = Read-Host "Yayin anahtarinin sifresi" -AsSecureString
        $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
        try { $env:MIRA_RELEASE_PASSWORD = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr) }
        finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr) }
        $clearPassword = $true
    }
} else {
    Remove-Item Env:MIRA_RELEASE_PASSWORD -ErrorAction SilentlyContinue
}

$env:JAVA_HOME = $jdk.FullName
$env:ANDROID_HOME = $sdk
# Bazi Windows kurulumlarinda Java, kullanici klasorundeki yerel soketlere baglanamiyor
# ("Unable to establish loopback connection"). Var olmayan bir klasor verilince TCP'ye duser.
$env:JAVA_TOOL_OPTIONS = "-Djdk.net.unixdomain.tmpdir=C:\mira-yok-boyle-klasor"

# Derleme bilgisayari kasmasin: dusuk oncelik (alt surecler devralir) ve cekirdeklerin yarisi
$self = Get-Process -Id $PID
$priority = $self.PriorityClass
$self.PriorityClass = "BelowNormal"
$workers = [Math]::Max(2, [int]([Environment]::ProcessorCount / 2))
try {
    # Java'nin bilgi satirlari stderr'e gider; cikti yonlendirilince derleme hatasi sanilmasin
    $ErrorActionPreference = "Continue"
    & $gradle -p $PSScriptRoot --no-daemon --console=plain --max-workers=$workers testReleaseUnitTest assembleRelease
    if ($LASTEXITCODE -ne 0) { throw "Derleme basarisiz." }
} finally {
    $self.PriorityClass = $priority
    if ($clearPassword) { Remove-Item Env:MIRA_RELEASE_PASSWORD -ErrorAction SilentlyContinue }
}

$out = Join-Path $PSScriptRoot "app\build\outputs\apk\release"
if (-not $Release) {
    Write-Host "APK: $(Join-Path $out 'app-release.apk')"
    return
}

# Yayin APK'si android\dist\ altina tasinir: bilgisayarin telefona sundugu guncelleme klasorunde
# kalirsa telefon farkli imzali bu dosyayi kurmaya calisir ve reddeder.
$ErrorActionPreference = "Stop"
$meta = Get-Content (Join-Path $out "output-metadata.json") -Raw | ConvertFrom-Json
$version = $meta.elements[0].versionName
$dist = Join-Path $PSScriptRoot "dist"
New-Item -ItemType Directory -Force $dist | Out-Null
$apk = Join-Path $dist "Mira-$version.apk"
Move-Item (Join-Path $out "app-release.apk") $apk -Force
Remove-Item (Join-Path $out "output-metadata.json")
$hash = (Get-FileHash $apk -Algorithm SHA256).Hash.ToLower()
Set-Content "$apk.sha256" "$hash  Mira-$version.apk" -Encoding ascii

$apksigner = Get-ChildItem (Join-Path $sdk "build-tools") -Directory | Sort-Object { [version]$_.Name } -Descending |
    ForEach-Object { Join-Path $_.FullName "apksigner.bat" } | Where-Object { Test-Path $_ } | Select-Object -First 1
if ($apksigner) {
    $ErrorActionPreference = "Continue"
    & $apksigner verify --print-certs $apk | Select-String "certificate DN|SHA-256" | ForEach-Object { Write-Host "  $_" }
    if ($LASTEXITCODE -ne 0) { throw "APK imzasi dogrulanamadi." }
}
Write-Host "Yayin APK'si: $apk"
Write-Host "SHA-256: $hash"
Write-Host "Not: telefonuna guncelleme sunmak icin sonra normal .\build.ps1 ile bir kez daha derle."
