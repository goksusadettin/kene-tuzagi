# TickTrap - Mosquitto Broker Başlatma Betiği (Windows PowerShell)
$ErrorActionPreference = "Stop"

$ConfPath = Join-Path $PSScriptRoot "..\mqtt\mosquitto.conf"
$ConfPath = (Resolve-Path $ConfPath).Path

$MosquittoCandidates = @(
  "mosquitto",
  "C:\Program Files\mosquitto\mosquitto.exe",
  "C:\Program Files (x86)\mosquitto\mosquitto.exe"
)

$MosquittoExe = $null
foreach ($candidate in $MosquittoCandidates) {
  if ($candidate -eq "mosquitto") {
    $cmd = Get-Command mosquitto -ErrorAction SilentlyContinue
    if ($cmd) { $MosquittoExe = $cmd.Source; break }
  } elseif (Test-Path $candidate) {
    $MosquittoExe = $candidate
    break
  }
}

if (-not $MosquittoExe) {
  Write-Error "Mosquitto bulunamadı! Lütfen https://mosquitto.org/download/ adresinden kurun."
  exit 1
}

# Windows'un varsayılan arka plan Mosquitto servisi çalışıyorsa uyar
$mosqSvc = Get-Service -Name mosquitto -ErrorAction SilentlyContinue
if ($mosqSvc -and $mosqSvc.Status -eq 'Running') {
  Write-Warning "DİKKAT: Windows'un arka plan 'mosquitto' servisi şu an çalışıyor (127.0.0.1:1883 ve ::1:1883 portlarını tutuyor)!"
  Write-Warning "Çakışma olmaması için Yönetici PowerShell ile 'Stop-Service mosquitto' çalıştırmanız önerilir."
}

Write-Host "[TickTrap] Mosquitto başlatılıyor..." -ForegroundColor Cyan
Write-Host "  Yürütülebilir : $MosquittoExe"
Write-Host "  Yapılandırma  : $ConfPath"
Write-Host "  TCP Port      : 1883 | WebSocket Port: 9001" -ForegroundColor Green

& $MosquittoExe -c $ConfPath -v
