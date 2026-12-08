# Ruleaza pe PC. Verifica proiectul si face arhiva pentru server in erp\releases.
# -Push trimite apoi pachetul direct pe server si urmareste instalarea (deploy\push.ps1), fara RDP.
param([switch]$Push)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$python = Join-Path $root 'backend\.venv\Scripts\python.exe'
function Run([string]$what, [scriptblock]$work) {
    Write-Host "== $what"
    & $work
    if ($LASTEXITCODE -ne 0) { throw "A esuat: $what" }
}
Push-Location (Join-Path $root 'backend')
try {
    Run 'Reguli cod' { & $python -m ruff check . }
    Run 'Teste' { & $python -m pytest -q }
    Run 'Migrari complete' { & $python manage.py makemigrations --check }
} finally { Pop-Location }
Push-Location (Join-Path $root 'frontend')
try {
    Run 'Reguli interfata' { npm run lint }
    Run 'Teste interfata' { npm test }
    Run 'Interfata' { npm run build }
} finally { Pop-Location }

$version = 'erp-' + (Get-Date -Format 'yyyyMMdd-HHmmss')
$stage = Join-Path ([IO.Path]::GetTempPath()) $version
New-Item -ItemType Directory -Force -Path $stage | Out-Null
try {
    robocopy (Join-Path $root 'backend') (Join-Path $stage 'backend') /E /NFL /NDL /NJH /NJS /NP `
        /XD .venv __pycache__ tests staticfiles .pytest_cache .ruff_cache `
        /XF *.sqlite3 *.pyc dev-credentials.txt .env pytest.ini ruff.toml requirements-dev.txt | Out-Null
    if ($LASTEXITCODE -ge 8) { throw 'Copierea codului a esuat.' }
    robocopy (Join-Path $root 'frontend\dist') (Join-Path $stage 'frontend\dist') /E /NFL /NDL /NJH /NJS /NP | Out-Null
    if ($LASTEXITCODE -ge 8) { throw 'Copierea interfetei a esuat.' }
    Copy-Item (Join-Path $root 'deploy') (Join-Path $stage 'deploy') -Recurse
    # Instalatorul pentru calculatoare intra in pachet: DM il da la descarcare din meniul Ajutor.
    Run 'Instalator calculatoare' { & (Join-Path $root 'deploy\build-client.ps1') -Out (Join-Path $stage 'client\DM-Setup.exe') }
    Run 'Pachete Python' { & $python -m pip wheel -q --disable-pip-version-check -r (Join-Path $root 'backend\requirements.txt') -w (Join-Path $stage 'wheels') }
    Set-Content -Path (Join-Path $stage 'version.txt') -Value $version -Encoding ASCII
    $target = Join-Path $root 'releases'
    New-Item -ItemType Directory -Force -Path $target | Out-Null
    $zip = Join-Path $target "$version.zip"
    Compress-Archive -Path (Join-Path $stage '*') -DestinationPath $zip
    Run 'Semnatura' { & $python (Join-Path $root 'deploy\sign_release.py') sign $zip }
    # Pe acest calculator raman doar ultimele 3 pachete.
    Get-ChildItem $target -Filter 'erp-*.zip' | Sort-Object Name -Descending | Select-Object -Skip 3 |
        ForEach-Object { Remove-Item -LiteralPath $_.FullName, "$($_.FullName).sig" -Force -ErrorAction SilentlyContinue }
    Write-Host "Gata: $zip si $zip.sig"
} finally { Remove-Item $stage -Recurse -Force }
if ($Push) { & (Join-Path $PSScriptRoot 'push.ps1') -Zip $zip }
$global:LASTEXITCODE = 0
