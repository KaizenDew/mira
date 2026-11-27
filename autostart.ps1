# Mira'yı Windows açılışında (oturum açınca) otomatik başlatır. Kapatmak için: .\autostart.ps1 -Off
param([switch]$Off)
$ErrorActionPreference = "Stop"
$link = Join-Path ([Environment]::GetFolderPath("Startup")) "Mira.lnk"

if ($Off) {
    Remove-Item $link -ErrorAction SilentlyContinue
    Write-Host "Mira artık açılışta başlamayacak."
    return
}

$shell = New-Object -ComObject WScript.Shell
$s = $shell.CreateShortcut($link)
$s.TargetPath = Join-Path $env:SystemRoot "System32\WindowsPowerShell\v1.0\powershell.exe"
# Konsol penceresi görünmez; sunucu, telefon bağlantısı (LAN modu), mini HUD ve tarayıcı start.ps1 ile açılır
$s.Arguments = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$(Join-Path $PSScriptRoot 'start.ps1')`""
$s.WorkingDirectory = $PSScriptRoot
$s.WindowStyle = 7
$s.Description = "Mira asistanı"
$s.Save()
Write-Host "Mira açılışta otomatik başlayacak: $link"
