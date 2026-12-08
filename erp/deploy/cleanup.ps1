# Ordine pe server: sterge doar ce nu mai foloseste nimic. Implicit doar arata; -Apply chiar sterge.
#   .\cleanup.ps1            ce s-ar sterge
#   .\cleanup.ps1 -Apply     sterge
# Ruleaza automat la sfarsitul fiecarei actualizari (update.ps1). Copiile zilnice le roteste backup.ps1.
param([string]$Root = 'C:\ERP', [string]$Kit = 'C:\ERP-kit', [switch]$Apply, [int]$KeepBeforeUpdate = 10, [int]$LogDays = 90)
$ErrorActionPreference = 'Stop'

$current = $null
$link = Join-Path $Root 'current'
if (Test-Path $link) { $current = Split-Path @((Get-Item $link).Target)[0] -Leaf }
$previous = $null
$state = Join-Path $Root 'last-update.json'
if (Test-Path $state) { $previous = (Get-Content $state -Raw | ConvertFrom-Json).previous }

$doomed = [Collections.Generic.List[object]]::new()
function Mark($items, [string]$why) { foreach ($item in @($items)) { if ($item) { $doomed.Add([pscustomobject]@{ Path = $item.FullName; Why = $why }) } } }

# Versiuni: raman cea activa si cea de revenire (update.ps1 -Rollback).
Mark (Get-ChildItem (Join-Path $Root 'releases') -Directory -ErrorAction SilentlyContinue |
    Where-Object { $_.Name -notin @($current, $previous) }) 'versiune veche'
# Pachete instalate: dupa instalare nu mai sunt necesare; ramane doar cel mai nou.
Mark (Get-ChildItem $Kit -Filter 'erp-*.zip*' -File -ErrorAction SilentlyContinue | Sort-Object Name -Descending | Select-Object -Skip 1) 'pachet deja instalat'
# Incarcari intrerupte din interfata.
Mark (Get-ChildItem (Join-Path $Root 'incoming') -Filter '*.partial' -File -ErrorAction SilentlyContinue |
    Where-Object LastWriteTime -lt (Get-Date).AddDays(-1)) 'incarcare intrerupta'
# Copiile facute inainte de actualizari: raman cele mai noi.
Mark (Get-ChildItem (Join-Path $Root 'backups') -Filter '*-inainte-de-erp-*' -File -ErrorAction SilentlyContinue |
    Sort-Object Name -Descending | Select-Object -Skip $KeepBeforeUpdate) 'copie veche dinainte de actualizare'
# Jurnalele actualizarilor.
Mark (Get-ChildItem (Join-Path $Root 'logs') -Filter 'update-*.log' -File -ErrorAction SilentlyContinue |
    Where-Object LastWriteTime -lt (Get-Date).AddDays(-$LogDays)) 'jurnal vechi'

if (-not $doomed.Count) { Write-Host 'Nimic de sters.'; return }
foreach ($item in $doomed) {
    if ($Apply) { Remove-Item -LiteralPath $item.Path -Recurse -Force }
    Write-Host ("{0} {1}  ({2})" -f ($(if ($Apply) { 'Sters:' } else { 'De sters:' })), $item.Path, $item.Why)
}
if (-not $Apply) { Write-Host 'Nimic nu a fost sters. Ruleaza cu -Apply ca sa stergi.' }
