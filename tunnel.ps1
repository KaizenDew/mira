# Cloudflare tünelini açık tutar (start.ps1 gizli olarak başlatır; elle çalıştırmak gerekmez).
# - Windows açılışında Wi-Fi henüz yokken cloudflared bağlanamayıp kapanıyordu ve uzak erişim gün
#   boyu kapalı kalıyordu: önce internet (DNS) beklenir.
# - cloudflared herhangi bir nedenle kapanırsa (ağ değişti, bağlantı koptu) 10 saniye sonra yeniden açılır.
# Jeton varsa TUNNEL_TOKEN ortam değişkeniyle gelir; komut satırında görünmez.
param(
    [Parameter(Mandatory = $true)][string]$Cloudflared,
    [Parameter(Mandatory = $true)][string]$PidFile,
    [string]$Config = ""
)
$ErrorActionPreference = "Continue"

$cfArgs = @("tunnel", "--no-autoupdate")
if ($Config) { $cfArgs += @("--config", "`"$Config`"") }
$cfArgs += "run"

while ($true) {
    while ($true) {
        try { [void][System.Net.Dns]::GetHostAddresses("region1.v2.argotunnel.com"); break } catch { Start-Sleep -Seconds 3 }
    }
    $tunnel = Start-Process -FilePath $Cloudflared -ArgumentList $cfArgs -WindowStyle Hidden -PassThru
    Set-Content -Path $PidFile -Value $tunnel.Id
    $tunnel.WaitForExit()
    Start-Sleep -Seconds 10
}
