# HTTPS in reteaua interna, cu Caddy si o autoritate de certificare locala.
# Ruleaza ca administrator: .\https-setup.ps1 -Archive C:\ERP-kit\caddy_2.11.9_windows_amd64.zip -Address 192.168.154.10
# Portul 8000 ramane deschis pana rulezi .\https-setup.ps1 -CloseHttp, dupa ce ai verificat HTTPS.
param(
    [string]$Archive,
    [string]$Address,
    [string]$Root = 'C:\ERP',
    [switch]$CloseHttp
)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'common.ps1')
$envFile = Join-Path $Root '.env'
$settings = Read-EnvFile $envFile

if ($CloseHttp) {
    Set-EnvValues $envFile @{ ERP_HOST = '127.0.0.1' }
    Stop-App $Root
    Start-App $Root
    if (-not (Test-App ([int]$settings['ERP_PORT']))) { throw 'Aplicatia nu raspunde.' }
    Write-Host 'Aplicatia asculta doar local. Accesul din retea trece numai prin HTTPS.'
    return
}
if (-not $Archive -or -not $Address) { throw 'Alege -Archive si -Address.' }

$caddyHome = Join-Path $Root 'caddy'
New-Item -ItemType Directory -Force -Path $caddyHome | Out-Null
Expand-Archive -LiteralPath $Archive -DestinationPath $caddyHome -Force
$config = Join-Path $caddyHome 'Caddyfile'
@(
    '{'
    '    storage file_system {'
    "        root $($caddyHome.Replace('\', '/'))/data"
    '    }'
    '    skip_install_trust'
    '}'
    "https://$Address {"
    '    tls internal'
    '    header -Server'
    "    reverse_proxy 127.0.0.1:$($settings['ERP_PORT'])"
    '}'
) | Set-Content $config -Encoding ASCII

$caddy = Join-Path $caddyHome 'caddy.exe'
Invoke-Checked 'Verificare configurare' { cmd /c "$caddy validate --config $config --adapter caddyfile >nul 2>&1" }
$action = New-ScheduledTaskAction -Execute $caddy -Argument "run --config `"$config`" --adapter caddyfile" -WorkingDirectory $caddyHome
$options = New-ScheduledTaskSettingsSet -RestartCount 5 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit ([TimeSpan]::Zero) -AllowStartIfOnBatteries
$principal = New-ScheduledTaskPrincipal -UserId 'S-1-5-18' -LogonType ServiceAccount -RunLevel Highest
Register-ScheduledTask -TaskName 'ERP-HTTPS' -Action $action -Trigger (New-ScheduledTaskTrigger -AtStartup) -Settings $options -Principal $principal -Force | Out-Null
Start-ScheduledTask -TaskName 'ERP-HTTPS'

$certificate = Join-Path $caddyHome 'data\pki\authorities\local\root.crt'
for ($i = 0; $i -lt 15 -and -not (Test-Path $certificate); $i++) { Start-Sleep -Seconds 1 }
if (-not (Test-Path $certificate)) { throw 'Caddy nu a creat certificatul.' }
$hosts = @($settings['DJANGO_ALLOWED_HOSTS'] -split ',')
if ($Address -notin $hosts) { Set-EnvValues $envFile @{ DJANGO_ALLOWED_HOSTS = (($hosts + $Address) -join ',') } }
Set-EnvValues $envFile @{ DJANGO_CSRF_ORIGINS = "https://$Address" }
Stop-App $Root
Start-App $Root
Copy-Item $certificate (Join-Path $Root 'DM-certificat.crt') -Force
Write-Host "HTTPS pornit: https://$Address"
Write-Host "Certificatul pentru calculatoarele din retea: $(Join-Path $Root 'DM-certificat.crt')"
Write-Host 'Portul 443 trebuie deschis in firewall de administratorul serverului.'
