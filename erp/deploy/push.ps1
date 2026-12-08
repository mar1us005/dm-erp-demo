# Ruleaza pe PC. Trimite pachetul semnat direct pe server, prin HTTPS, si urmareste instalarea. Fara RDP.
#   .\push.ps1                 trimite cel mai nou pachet din erp\releases
#   .\push.ps1 -Zip <cale>     trimite un pachet anume
#   .\push.ps1 -NewKey         face cheia de publicare si arata comanda de rulat o data pe server
# Cheia sta doar pe acest PC (%USERPROFILE%\.dm\deploy.key); pe server ajunge doar amprenta ei.
# Pachetul se instaleaza doar daca semnatura e buna si versiunea e mai noua decat cea activa.
param(
    [string]$Server = 'https://192.168.154.10/',
    [string]$Zip,
    [switch]$NewKey,
    [int]$WaitMinutes = 15
)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$keyFile = Join-Path $env:USERPROFILE '.dm\deploy.key'
$url = $Server.TrimEnd('/') + '/api/system/deploy/'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

function Get-Sha256([string]$text) {
    $sha = [Security.Cryptography.SHA256]::Create()
    try { -join ($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($text)) | ForEach-Object { $_.ToString('x2') }) }
    finally { $sha.Dispose() }
}

if ($NewKey) {
    if (Test-Path $keyFile) { throw "Exista deja $keyFile. Sterge-l intai daca vrei o cheie noua (cea veche nu va mai merge)." }
    New-Item -ItemType Directory -Force -Path (Split-Path $keyFile) | Out-Null
    $bytes = New-Object byte[] 32
    $random = [Security.Cryptography.RandomNumberGenerator]::Create()
    try { $random.GetBytes($bytes) } finally { $random.Dispose() }
    $key = [Convert]::ToBase64String($bytes).TrimEnd('=').Replace('+', '-').Replace('/', '_')
    Set-Content -Path $keyFile -Value $key -Encoding ASCII -NoNewline
    # Doar utilizatorul curent poate citi cheia.
    icacls $keyFile /inheritance:r /grant:r "$($env:USERNAME):F" | Out-Null
    Write-Host "Cheia de publicare este in $keyFile (nu o trimite nimanui)."
    Write-Host 'Ruleaza o singura data pe server, in C:\ERP, ca administrator:'
    Write-Host ''
    Write-Host "    .\manage.ps1 deploy_key --hash $(Get-Sha256 $key)"
    return
}

if (-not (Test-Path $keyFile)) { throw "Lipseste cheia de publicare. Ruleaza intai: .\push.ps1 -NewKey" }
$key = (Get-Content $keyFile -Raw).Trim()
if (-not $Zip) {
    $latest = Get-ChildItem (Join-Path $root 'releases') -Filter 'erp-*.zip' | Sort-Object Name | Select-Object -Last 1
    if (-not $latest) { throw 'Nu exista niciun pachet in erp\releases. Ruleaza intai publish.ps1.' }
    $Zip = $latest.FullName
}
$signature = "$Zip.sig"
if (-not (Test-Path $signature)) { throw "Lipseste semnatura $signature." }
$release = [IO.Path]::GetFileNameWithoutExtension($Zip)
$headers = @{ 'X-Deploy-Key' = $key }

function Get-State {
    try { return Invoke-RestMethod -Uri $url -Headers $headers -TimeoutSec 15 } catch { return $null }
}

$before = Get-State
if (-not $before) { throw "Serverul $url nu raspunde sau nu primeste cheia. Verifica reteaua, certificatul DM si comanda deploy_key de pe server." }
Write-Host "Pe server: $($before.current). Trimit $release ($([math]::Round((Get-Item $Zip).Length / 1MB, 1)) MB)..."

# Cheia merge intr-un fisier de antet, nu pe linia de comanda (unde s-ar vedea in lista de procese).
$headerFile = [IO.Path]::GetTempFileName()
$answer = [IO.Path]::GetTempFileName()
try {
    Set-Content -Path $headerFile -Value "X-Deploy-Key: $key" -Encoding ASCII
    & "$env:SystemRoot\System32\curl.exe" -sS --ssl-revoke-best-effort --max-time 600 -o $answer -w '%{http_code}' `
        -H "@$headerFile" -F "package=@$Zip" -F "signature=@$signature" $url | Set-Variable code
    $text = [IO.File]::ReadAllText($answer, [Text.Encoding]::UTF8)
} finally {
    Remove-Item $headerFile, $answer -Force -ErrorAction SilentlyContinue
}
if ($code -ne '202') {
    $detail = try { ($text | ConvertFrom-Json).detail } catch { $text }
    throw "Serverul a refuzat pachetul (cod $code): $detail"
}
Write-Host 'Pachetul a ajuns si semnatura e buna. Instalarea porneste pe server.'

$deadline = (Get-Date).AddMinutes($WaitMinutes)
$last = ''
while ((Get-Date) -lt $deadline) {
    Start-Sleep -Seconds 10
    $state = Get-State
    if (-not $state) { if ($last -ne 'restart') { Write-Host '  (aplicatia reporneste...)'; $last = 'restart' }; continue }
    $line = "$($state.state): $($state.message)"
    if ($line -ne $last) { Write-Host "  $line"; $last = $line }
    if ($state.current -eq $release) { Write-Host "Gata. Versiunea activa: $release"; $global:LASTEXITCODE = 0; return }
    if ($state.state -eq 'failed' -and $state.release -eq $release) { throw "Instalarea a esuat: $($state.message)" }
}
throw "Dupa $WaitMinutes minute versiunea activa nu este $release. Verifica pe server C:\ERP\logs\update-$release.log."
