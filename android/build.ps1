# Mira Android uygulamasini derler. Araclar %LOCALAPPDATA% altinda aranir.
$ErrorActionPreference = "Stop"
$tools = Join-Path $env:LOCALAPPDATA "Programs\mira-build-tools"
$jdk = Get-ChildItem (Join-Path $tools "jdk") -Directory -Filter "jdk-17*" -ErrorAction SilentlyContinue | Select-Object -First 1
$gradle = Join-Path $tools "gradle\gradle-8.11.1\bin\gradle.bat"
$sdk = Join-Path $env:LOCALAPPDATA "Android\Sdk"
if (-not $jdk -or -not (Test-Path $gradle) -or -not (Test-Path $sdk)) {
    throw "Derleme araclari bulunamadi (JDK 17, Gradle 8.11.1, Android SDK). android\README.md dosyasina bak."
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
}
Write-Host "APK: $(Join-Path $PSScriptRoot 'app\build\outputs\apk\release\app-release.apk')"
