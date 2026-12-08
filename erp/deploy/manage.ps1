# Comenzi Django pe server: .\manage.ps1 createsuperuser
$root = $PSScriptRoot
$env:ERP_ENV_FILE = Join-Path $root '.env'
Push-Location (Join-Path $root 'current\backend')
try { & (Join-Path $root 'current\venv\Scripts\python.exe') manage.py @args } finally { Pop-Location }
