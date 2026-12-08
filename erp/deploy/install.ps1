# Prima instalare pe server. Ruleaza ca administrator:
# .\install.ps1 -Zip C:\ERP-kit\erp-....zip -Python C:\Python313\python.exe -Address 192.168.154.10
param(
    [Parameter(Mandatory = $true)][string]$Zip,
    [Parameter(Mandatory = $true)][string]$Python,
    [Parameter(Mandatory = $true)][string]$Address,
    [string]$Root = 'C:\ERP',
    [int]$Port = 8000,
    [switch]$NoService
)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'common.ps1')
$version = & $Python -c "import sys; print(sys.version_info >= (3, 13))"
if ($version -ne 'True') { throw 'Este nevoie de Python 3.13 sau mai nou.' }
foreach ($dir in 'data', 'backups', 'releases', 'logs') { New-Item -ItemType Directory -Force -Path (Join-Path $Root $dir) | Out-Null }
Set-Content (Join-Path $Root 'python.txt') $Python -Encoding ASCII

$envFile = Join-Path $Root '.env'
if (-not (Test-Path $envFile)) {
    $bytes = New-Object byte[] 48
    [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    $secret = [Convert]::ToBase64String($bytes)
    $data = (Join-Path $Root 'data\erp.sqlite3').Replace('\', '/')
    @(
        '# Fisier cu secrete. Nu il copia si nu il trimite.'
        'DJANGO_DEBUG=0'
        "DJANGO_SECRET_KEY=$secret"
        "DJANGO_ALLOWED_HOSTS=$Address,localhost,127.0.0.1"
        '# 0 doar pentru reteaua interna, fara HTTPS. Nu expune portul pe internet.'
        'DJANGO_SSL_REDIRECT=0'
        "DATABASE_URL=sqlite:///$data"
        "ERP_PORT=$Port"
        "ERP_PID_FILE=$(Join-Path $Root 'erp.pid')"
        "ERP_LOG_FILE=$(Join-Path $Root 'logs\erp.log')"
        'EFACTURA_URL='
        'EFACTURA_USERNAME='
        'EFACTURA_PASSWORD='
    ) | Set-Content $envFile -Encoding ASCII
}
$fresh = -not (Test-Path (Join-Path $Root 'data\erp.sqlite3'))

$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if ($NoService) {
    Write-Host 'Fara pornire automata si fara regula de firewall.'
} elseif ($admin) {
    $app = Join-Path $Root 'current\venv\Scripts\python.exe'
    $serve = Join-Path $Root 'current\backend\serve.py'
    $action = New-ScheduledTaskAction -Execute $app -Argument "`"$serve`" `"$envFile`"" -WorkingDirectory (Join-Path $Root 'current\backend')
    $options = New-ScheduledTaskSettingsSet -RestartCount 5 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit ([TimeSpan]::Zero) -AllowStartIfOnBatteries
    # SID in loc de nume: pe Windows in rusa contul se numeste altfel.
    $principal = New-ScheduledTaskPrincipal -UserId 'S-1-5-18' -LogonType ServiceAccount -RunLevel Highest
    Register-ScheduledTask -TaskName 'ERP' -Action $action -Trigger (New-ScheduledTaskTrigger -AtStartup) -Settings $options -Principal $principal -Force | Out-Null
    if (-not (Get-NetFirewallRule -DisplayName 'ERP' -ErrorAction SilentlyContinue)) {
        New-NetFirewallRule -DisplayName 'ERP' -Direction Inbound -Protocol TCP -LocalPort $Port -RemoteAddress LocalSubnet -Action Allow | Out-Null
    }
} else {
    throw 'Deschide PowerShell ca administrator. Altfel aplicatia nu porneste singura si portul ramane inchis.'
}

& (Join-Path $PSScriptRoot 'update.ps1') -Zip $Zip -Root $Root
if ($fresh) { & (Join-Path $Root 'manage.ps1') seed_demo }
Write-Host "Instalat. Adresa: http://${Address}:$Port"
Write-Host "Creeaza contul: cd $Root; .\manage.ps1 createsuperuser"
