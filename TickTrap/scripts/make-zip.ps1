# TickTrap projesini node_modules ve dist klasörleri hariç tek bir ZIP dosyası olarak paketler
$ErrorActionPreference = "Stop"

$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$WorkspaceDir = Split-Path $ProjectRoot -Parent
$ZipPath = Join-Path $WorkspaceDir "TickTrap.zip"
$StagingDir = Join-Path $env:TEMP "TickTrap_zip_staging_$([guid]::NewGuid().ToString('N'))"
$StagingTarget = Join-Path $StagingDir "TickTrap"

if (Test-Path $ZipPath) {
  Remove-Item $ZipPath -Force
}

New-Item -ItemType Directory -Path $StagingTarget -Force | Out-Null

# robocopy ile node_modules, dist ve .git hariç kopyala
$null = robocopy $ProjectRoot $StagingTarget /E /XD node_modules dist .git .vite coverage /XF *.log /NFL /NDL /NJH /NJS /NC /NS
if ($LASTEXITCODE -ge 8) {
  Remove-Item $StagingDir -Recurse -Force -ErrorAction SilentlyContinue
  throw "Robocopy hatası: $LASTEXITCODE"
}

Add-Type -AssemblyName System.IO.Compression.FileSystem
[System.IO.Compression.ZipFile]::CreateFromDirectory($StagingDir, $ZipPath, [System.IO.Compression.CompressionLevel]::Optimal, $false)
Remove-Item $StagingDir -Recurse -Force

Write-Host "[TickTrap] ZIP paketi oluşturuldu: $ZipPath" -ForegroundColor Green
