# Instaleaza pachetul incarcat din interfata (Administrare > Actualizare). Ruleaza ca SYSTEM, din sarcina ERP-Update.
# Verifica din nou semnatura cu codul versiunii active, apoi foloseste update.ps1: copie a bazei, migrari, revenire automata.
param([string]$Root = 'C:\ERP')
$ErrorActionPreference = 'Stop'
$incoming = Join-Path $Root 'incoming'
$statusFile = Join-Path $Root 'update-status.json'

function Write-State([string]$state, [string]$release, [string]$message) {
    [pscustomobject]@{ state = $state; release = $release; message = $message; time = (Get-Date).ToString('s') } |
        ConvertTo-Json | Set-Content $statusFile -Encoding UTF8
}

$zip = Get-ChildItem $incoming -Filter 'erp-*.zip' -ErrorAction SilentlyContinue | Sort-Object Name | Select-Object -Last 1
if (-not $zip) { return }
$release = $zip.BaseName
$signature = "$($zip.FullName).sig"
$log = Join-Path $Root "logs\update-$release.log"
try {
    Write-State 'installing' $release 'Se verifica semnatura pachetului.'
    $env:ERP_ENV_FILE = Join-Path $Root '.env'
    $current = Join-Path $Root 'current'
    Push-Location (Join-Path $current 'backend')
    try {
        & (Join-Path $current 'venv\Scripts\python.exe') manage.py verify_release $zip.FullName $signature *>> $log
        if ($LASTEXITCODE -ne 0) { throw 'Semnatura pachetului nu este valida. Nu am instalat nimic.' }
    } finally { Pop-Location }
    Write-State 'installing' $release 'Se instaleaza. Aplicatia reporneste in cateva minute.'
    & (Join-Path $Root 'update.ps1') -Zip $zip.FullName *>> $log
    Write-State 'done' $release "Versiunea $release este activa."
} catch {
    Write-State 'failed' $release "$_ Detalii: logs\update-$release.log"
} finally {
    Remove-Item -LiteralPath $zip.FullName, $signature -Force -ErrorAction SilentlyContinue
    Get-ChildItem $incoming -Filter '*.partial' -ErrorAction SilentlyContinue | Remove-Item -Force -ErrorAction SilentlyContinue
}
