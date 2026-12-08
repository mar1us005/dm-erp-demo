# Actualizare pe server: .\update.ps1 -Zip C:\ERP-kit\erp-....zip
# Face copie a bazei inainte. Daca aplicatia noua nu porneste, revine singura.
# Revenire manuala: .\update.ps1 -Rollback (pierde datele introduse dupa ultima actualizare).
param([string]$Zip, [string]$Root = 'C:\ERP', [switch]$Rollback, [switch]$Force)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'common.ps1')
$envFile = Join-Path $Root '.env'
$settings = Read-EnvFile $envFile
$port = [int]$settings['ERP_PORT']
$state = Join-Path $Root 'last-update.json'
$env:ERP_ENV_FILE = $envFile

function Restore-Previous($last) {
    Stop-App $Root
    if ($last.backup) { Restore-Database $Root $settings $last.backup }
    if ($last.previous) { Set-Current $Root $last.previous; Start-App $Root }
}

if ($Rollback) {
    if (-not (Test-Path $state)) { throw 'Nu exista o actualizare de anulat.' }
    $last = Get-Content $state -Raw | ConvertFrom-Json
    if (-not $last.previous) { throw 'Nu exista o versiune anterioara.' }
    if (-not $Force) {
        Write-Host "Revii la $($last.previous). Datele introduse dupa actualizare se pierd."
        if ((Read-Host 'Scrie DA ca sa continui') -cne 'DA') { throw 'Anulat.' }
    }
    Restore-Previous $last
    if (-not (Test-App $port)) { throw 'Versiunea anterioara nu raspunde. Vezi logs\erp.log.' }
    Remove-Item $state -Force
    Write-Host "Revenit la $($last.previous)."
    return
}

if (-not $Zip -or -not (Test-Path -LiteralPath $Zip)) { throw 'Alege arhiva cu -Zip.' }
$release = [IO.Path]::GetFileNameWithoutExtension($Zip)
$target = Join-Path $Root "releases\$release"
if (Test-Path $target) { throw "Versiunea $release exista deja." }
$python = (Get-Content (Join-Path $Root 'python.txt') -Raw).Trim()
$previous = $null
$link = Join-Path $Root 'current'
if (Test-Path $link) { $previous = Split-Path @((Get-Item $link).Target)[0] -Leaf }

# Aplicatia veche merge in continuare cat se pregateste cea noua.
try {
    Expand-Archive -LiteralPath $Zip -DestinationPath $target
    $venvPython = Join-Path $target 'venv\Scripts\python.exe'
    Invoke-Checked 'Mediu Python' { & $python -m venv (Join-Path $target 'venv') }
    Invoke-Checked 'Pachete' { & $venvPython -m pip install -q --disable-pip-version-check --no-index --find-links (Join-Path $target 'wheels') -r (Join-Path $target 'backend\requirements.txt') }
    Push-Location (Join-Path $target 'backend')
    try { Invoke-Checked 'Fisiere statice' { & $venvPython manage.py collectstatic --noinput -v 0 } } finally { Pop-Location }
} catch {
    if (Test-Path $target) { Remove-Item $target -Recurse -Force }
    throw
}

Stop-App $Root
$backup = Backup-Database $Root $settings "inainte-de-$release"
$last = [pscustomobject]@{ previous = $previous; backup = $backup; release = $release }
try {
    Push-Location (Join-Path $target 'backend')
    try { Invoke-Checked 'Migrari' { & $venvPython manage.py migrate --noinput -v 0 } } finally { Pop-Location }
    Set-Current $Root $release
    Start-App $Root
    if (-not (Test-App $port)) { throw 'Aplicatia noua nu raspunde.' }
} catch {
    $reason = $_
    Write-Host "Eroare: $reason. Revin la versiunea anterioara."
    Restore-Previous $last
    if ($previous) { Remove-Item $target -Recurse -Force }
    throw $reason
}
$last | ConvertTo-Json | Set-Content $state -Encoding ASCII
foreach ($name in 'update.ps1', 'common.ps1', 'manage.ps1', 'backup.ps1', 'https-setup.ps1', 'apply-update.ps1', 'cleanup.ps1') { Copy-Item (Join-Path $target "deploy\$name") $Root -Force }
# Actualizarea din interfata: sarcina ERP-Update ruleaza la cerere, ca SYSTEM; aplicatia doar o porneste.
New-Item -ItemType Directory -Force -Path (Join-Path $Root 'incoming') | Out-Null
if (-not (Get-ScheduledTask -TaskName 'ERP-Update' -ErrorAction SilentlyContinue)) {
    $action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$(Join-Path $Root 'apply-update.ps1')`" -Root `"$Root`"" -WorkingDirectory $Root
    $principal = New-ScheduledTaskPrincipal -UserId 'S-1-5-18' -LogonType ServiceAccount -RunLevel Highest
    $options = New-ScheduledTaskSettingsSet -ExecutionTimeLimit (New-TimeSpan -Hours 1) -AllowStartIfOnBatteries -MultipleInstances IgnoreNew
    Register-ScheduledTask -TaskName 'ERP-Update' -Action $action -Principal $principal -Settings $options -Force | Out-Null
}
& (Join-Path $Root 'cleanup.ps1') -Root $Root -Apply
Write-Host "Versiunea activa: $release"
