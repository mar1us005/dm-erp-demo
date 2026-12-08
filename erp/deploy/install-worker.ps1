# Agentul care comanda 1C. Ruleaza ca administrator, dupa o actualizare.
# 1C 7.7 se blocheaza ca SYSTEM, deci agentul ruleaza in sesiunea unui utilizator Windows.
# Sesiunea trebuie sa ramana deschisa; deconectarea din RDP nu o inchide.
param(
    [Parameter(Mandatory = $true)][string]$User,
    [Parameter(Mandatory = $true)][string]$BasePath,
    [string]$OneCUser = 'Admin',
    [string]$RevenueAccount = '',
    [string]$CostAccount = '',
    [string]$GoodsAccount = '217.1',
    [string]$Root = 'C:\ERP'
)
$ErrorActionPreference = 'Stop'
$envFile = Join-Path $Root '.env'
$names = 'ONEC_BASE_PATH', 'ONEC_USER', 'ONEC_REVENUE_ACCOUNT', 'ONEC_COST_ACCOUNT', 'ONEC_GOODS_ACCOUNT', 'ERP_WORKER_PID_FILE', 'ERP_WORKER_LOG_FILE'
$kept = Get-Content $envFile | Where-Object { $line = $_; -not ($names | Where-Object { $line -like "$_=*" }) }
$new = @(
    "ONEC_BASE_PATH=$BasePath"
    "ONEC_USER=$OneCUser"
    "ONEC_REVENUE_ACCOUNT=$RevenueAccount"
    "ONEC_COST_ACCOUNT=$CostAccount"
    "ONEC_GOODS_ACCOUNT=$GoodsAccount"
    "ERP_WORKER_PID_FILE=$(Join-Path $Root 'erp-1c.pid')"
    "ERP_WORKER_LOG_FILE=$(Join-Path $Root 'logs\erp-1c.log')"
)
@($kept) + $new | Set-Content $envFile -Encoding UTF8

$python = Join-Path $Root 'current\venv\Scripts\pythonw.exe'
$worker = Join-Path $Root 'current\backend\worker.py'
$action = New-ScheduledTaskAction -Execute $python -Argument "`"$worker`" `"$envFile`"" -WorkingDirectory (Join-Path $Root 'current\backend')
$options = New-ScheduledTaskSettingsSet -RestartCount 5 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit ([TimeSpan]::Zero) -AllowStartIfOnBatteries -MultipleInstances IgnoreNew
$principal = New-ScheduledTaskPrincipal -UserId $User -LogonType Interactive -RunLevel Highest
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $User
Register-ScheduledTask -TaskName 'ERP-1C' -Action $action -Trigger $trigger -Settings $options -Principal $principal -Force | Out-Null
Stop-ScheduledTask -TaskName 'ERP' -ErrorAction SilentlyContinue
$pidFile = Join-Path $Root 'erp.pid'
if (Test-Path $pidFile) { Stop-Process -Id ([int](Get-Content $pidFile)) -Force -ErrorAction SilentlyContinue }
Start-ScheduledTask -TaskName 'ERP'
Start-ScheduledTask -TaskName 'ERP-1C'
Write-Host 'Agentul 1C este pornit.'
