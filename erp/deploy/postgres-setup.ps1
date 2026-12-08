# Instaleaza PostgreSQL si muta datele din SQLite. Ruleaza ca administrator:
# .\postgres-setup.ps1 -Archive C:\ERP-kit\postgresql-17.8-1-windows-x64-binaries.zip
# PostgreSQL asculta doar pe 127.0.0.1, deci nu cere reguli de firewall.
# Daca o verificare esueaza, aplicatia ramane pe SQLite. Fisierul SQLite nu se sterge.
param(
    [Parameter(Mandatory = $true)][string]$Archive,
    [string]$Root = 'C:\ERP',
    [int]$Port = 5432
)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'common.ps1')
$service = 'ERP-PostgreSQL'
$envFile = Join-Path $Root '.env'
$settings = Read-EnvFile $envFile
if ($settings['DATABASE_URL'] -match '^postgres') { throw 'Aplicatia foloseste deja PostgreSQL.' }
$pgRoot = Join-Path $Root 'pgsql'
$bin = Join-Path $pgRoot 'bin'
$data = Join-Path $Root 'pgdata'
$python = Join-Path $Root 'current\venv\Scripts\python.exe'
$backend = Join-Path $Root 'current\backend'
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'

function New-Secret {
    $bytes = New-Object byte[] 32
    [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    ($bytes | ForEach-Object { $_.ToString('x2') }) -join ''
}
function Invoke-Manage([string[]]$arguments) {
    Push-Location $backend
    try { & $python manage.py @arguments } finally { Pop-Location }
    if ($LASTEXITCODE -ne 0) { throw "A esuat: manage.py $($arguments -join ' ')" }
}

if (Get-Service $service -ErrorAction SilentlyContinue) { throw "Serviciul $service exista deja." }
if (Test-Path $data) { throw "Folderul $data exista deja." }
if (Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue) { throw "Portul $Port este ocupat." }

Write-Host '== Fisiere PostgreSQL'
Add-Type -AssemblyName System.IO.Compression.FileSystem
$zip = [IO.Compression.ZipFile]::OpenRead($Archive)
try {
    foreach ($entry in $zip.Entries) {
        if ($entry.FullName -notmatch '^pgsql/(bin|lib|share)/' -or $entry.Name -eq '') { continue }
        $target = Join-Path $Root ($entry.FullName -replace '/', '\')
        New-Item -ItemType Directory -Force -Path (Split-Path $target) | Out-Null
        [IO.Compression.ZipFileExtensions]::ExtractToFile($entry, $target, $true)
    }
} finally { $zip.Dispose() }

$adminPassword = New-Secret
$appPassword = New-Secret
$passwordFile = Join-Path $Root 'pg-init.tmp'
try {
    Set-Content $passwordFile $adminPassword -Encoding ASCII -NoNewline
    Invoke-Checked 'Initializare baza' {
        & (Join-Path $bin 'initdb.exe') -D $data -U postgres -E UTF8 --locale-provider=icu --icu-locale=ro-RO --locale=C `
            --auth=scram-sha-256 --pwfile=$passwordFile | Out-Null
    }
} finally { Remove-Item $passwordFile -Force -ErrorAction SilentlyContinue }
Add-Content (Join-Path $data 'postgresql.conf') "`nlisten_addresses = '127.0.0.1'`nport = $Port`n"

Write-Host '== Serviciu'
# SID in loc de nume: pe Windows in rusa contul se numeste altfel.
& icacls $data /grant '*S-1-5-20:(OI)(CI)F' /T /Q | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'Nu pot da drepturi pe folderul bazei.' }
Invoke-Checked 'Inregistrare serviciu' { & (Join-Path $bin 'pg_ctl.exe') register -N $service -D $data -S auto }
Invoke-Checked 'Cont serviciu' { & sc.exe config $service obj= 'NT AUTHORITY\NetworkService' | Out-Null }
Start-Service $service

$env:PGPASSWORD = $adminPassword
$psql = Join-Path $bin 'psql.exe'
Invoke-Checked 'Utilizator baza' { & $psql -h 127.0.0.1 -p $Port -U postgres -v ON_ERROR_STOP=1 -q -c "CREATE ROLE erp LOGIN CREATEDB PASSWORD '$appPassword'" }
Invoke-Checked 'Baza erp' { & $psql -h 127.0.0.1 -p $Port -U postgres -v ON_ERROR_STOP=1 -q -c 'CREATE DATABASE erp OWNER erp TEMPLATE template0' }
Remove-Item Env:PGPASSWORD
Set-EnvValues $envFile @{ ERP_PG_ADMIN_PASSWORD = $adminPassword }

$url = "postgres://erp:$appPassword@127.0.0.1:$Port/erp"
$export = Join-Path $Root "backups\$stamp-sqlite-export.json"
$oldCounts = Join-Path $Root "backups\$stamp-randuri-sqlite.json"
$newCounts = Join-Path $Root "backups\$stamp-randuri-postgres.json"
$envCopy = "$envFile.inainte-de-postgres"
$env:ERP_ENV_FILE = $envFile
$env:PYTHONUTF8 = '1'

Stop-App $Root
Copy-Item $envFile $envCopy -Force
Copy-Item (Join-Path $Root 'data\erp.sqlite3') (Join-Path $Root "backups\$stamp-inainte-de-postgres.sqlite3")
try {
    Write-Host '== Export din SQLite'
    Invoke-Manage @('db_counts', '--output', $oldCounts)
    Invoke-Manage @('dumpdata', '--natural-foreign', '--exclude', 'contenttypes', '--exclude', 'auth.permission', '--exclude', 'sessions', '--exclude', 'admin.logentry', '--output', $export, '-v', '0')

    Write-Host '== Import in PostgreSQL'
    $env:DATABASE_URL = $url
    Invoke-Manage @('migrate', '--noinput', '-v', '0')
    Invoke-Manage @('loaddata', $export, '-v', '0')
    Invoke-Manage @('db_counts', '--output', $newCounts)
    $before = (Get-Content $oldCounts -Raw)
    $after = (Get-Content $newCounts -Raw)
    if ($before -cne $after) { throw "Numarul de randuri difera. Vezi $oldCounts si $newCounts." }
    Write-Host 'Randuri identice in cele doua baze.'

    Set-EnvValues $envFile @{ DATABASE_URL = $url }
    Remove-Item Env:DATABASE_URL
    Start-App $Root
    if (-not (Test-App ([int]$settings['ERP_PORT']))) { throw 'Aplicatia nu raspunde pe PostgreSQL.' }
} catch {
    $reason = $_
    Write-Host "Eroare: $reason. Aplicatia revine pe SQLite."
    Remove-Item Env:DATABASE_URL -ErrorAction SilentlyContinue
    Stop-App $Root
    Copy-Item $envCopy $envFile -Force
    Start-App $Root
    throw $reason
}
Remove-Item $export, $envCopy -Force
Write-Host 'PostgreSQL este activ. Fisierul SQLite a ramas in data si in backups.'
