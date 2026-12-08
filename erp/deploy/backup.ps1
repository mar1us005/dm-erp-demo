# Copia zilnica a bazei. O copie conteaza doar daca poate fi restaurata,
# asa ca fiecare copie este restaurata de proba intr-o baza temporara.
# Pornire automata, ruleaza o data ca administrator: .\backup.ps1 -Register
# Locul al doilea se alege in .env: ERP_BACKUP_COPY=F:\ERP-backups
param([string]$Root = 'C:\ERP', [int]$Keep = 30, [switch]$Register)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'common.ps1')

if ($Register) {
    $script = Join-Path $Root 'backup.ps1'
    $action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$script`" -Root `"$Root`""
    $options = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -ExecutionTimeLimit (New-TimeSpan -Hours 2)
    $principal = New-ScheduledTaskPrincipal -UserId 'S-1-5-18' -LogonType ServiceAccount -RunLevel Highest
    Register-ScheduledTask -TaskName 'ERP-Backup' -Action $action -Trigger (New-ScheduledTaskTrigger -Daily -At 2am) -Settings $options -Principal $principal -Force | Out-Null
    Write-Host 'Copia zilnica este programata la 02:00.'
    return
}

$settings = Read-EnvFile (Join-Path $Root '.env')
$status = Join-Path $Root 'logs\backup-status.json'
$result = [ordered]@{ time = (Get-Date).ToString('s'); ok = $false; file = ''; size = 0; restored = $false; copy = ''; message = '' }
try {
    $db = Get-PostgresInfo $settings
    if (-not $db) { throw 'Aplicatia nu foloseste PostgreSQL.' }
    $file = Backup-Database $Root $settings 'zilnic'
    $result.file = Split-Path $file -Leaf
    $result.size = (Get-Item $file).Length

    $check = 'erp_restore_check'
    $bin = Join-Path $Root 'pgsql\bin'
    $connection = @('-h', $db.Host, '-p', $db.Port, '-U', $db.User)
    $env:PGPASSWORD = $db.Password
    try {
        & (Join-Path $bin 'dropdb.exe') @connection --if-exists $check
        & (Join-Path $bin 'createdb.exe') @connection -T template0 $check
        if ($LASTEXITCODE -ne 0) { throw 'Nu pot crea baza de verificare.' }
        & (Join-Path $bin 'pg_restore.exe') @connection -d $check --no-owner $file
        if ($LASTEXITCODE -ne 0) { throw 'Restaurarea de proba a esuat.' }
        $query = "SELECT (SELECT count(*) FROM documents_document) || '/' || (SELECT count(*) FROM catalog_product) || '/' || (SELECT count(*) FROM partners_partner)"
        $live = & (Join-Path $bin 'psql.exe') @connection -d $db.Name -At -c $query
        $copy = & (Join-Path $bin 'psql.exe') @connection -d $check -At -c $query
        if (-not $live -or $live -ne $copy) { throw "Copia nu corespunde bazei: $copy fata de $live." }
        $result.restored = $true
    } finally {
        & (Join-Path $bin 'dropdb.exe') @connection --if-exists $check
        Remove-Item Env:PGPASSWORD
    }

    $target = $settings['ERP_BACKUP_COPY']
    if (-not $target) { throw 'ERP_BACKUP_COPY lipseste din .env. Copia exista doar pe acest disc.' }
    New-Item -ItemType Directory -Force -Path $target | Out-Null
    Copy-Item $file $target -Force
    # Secretele aplicatiei: criptate cu DPAPI, se pot citi doar pe acest server (vezi docs/instalare-server.md).
    Add-Type -AssemblyName System.Security
    $secret = [Security.Cryptography.ProtectedData]::Protect([IO.File]::ReadAllBytes((Join-Path $Root '.env')), $null, 'LocalMachine')
    [IO.File]::WriteAllBytes((Join-Path $target 'env-copie.bin'), $secret)
    Remove-Item (Join-Path $target 'env-copie.txt') -Force -ErrorAction SilentlyContinue
    $result.copy = $target
    foreach ($folder in (Join-Path $Root 'backups'), $target) {
        Get-ChildItem $folder -Filter '*-zilnic.dump' | Sort-Object Name -Descending | Select-Object -Skip $Keep | Remove-Item -Force
    }
    $result.ok = $true
    $result.message = 'Copia a fost creata, restaurata de proba si copiata.'
} catch {
    $result.message = "$_"
} finally {
    $result | ConvertTo-Json | Set-Content $status -Encoding UTF8
}
if (-not $result.ok) { throw $result.message }
Write-Host $result.message
