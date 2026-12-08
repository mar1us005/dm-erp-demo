# Functii comune pentru instalare si actualizare.
function Read-EnvFile([string]$path) {
    $values = @{}
    foreach ($line in Get-Content -LiteralPath $path) {
        if ($line -match '^\s*([^#=\s]+)\s*=(.*)$') { $values[$Matches[1]] = $Matches[2].Trim() }
    }
    $values
}
function Invoke-Checked([string]$what, [scriptblock]$work) {
    Write-Host "== $what"
    & $work
    if ($LASTEXITCODE -ne 0) { throw "A esuat: $what" }
}
function Get-AppTask { Get-ScheduledTask -TaskName 'ERP' -ErrorAction SilentlyContinue }
function Stop-FromPid([string]$pidFile) {
    if (Test-Path $pidFile) {
        $process = Get-Process -Id ([int](Get-Content $pidFile)) -ErrorAction SilentlyContinue
        if ($process) { Stop-Process -Id $process.Id -Force; $process.WaitForExit(10000) | Out-Null }
        Remove-Item $pidFile -Force
    }
}
function Get-WorkerTask { Get-ScheduledTask -TaskName 'ERP-1C' -ErrorAction SilentlyContinue }
function Stop-App([string]$root) {
    if (Get-AppTask) { Stop-ScheduledTask -TaskName 'ERP' -ErrorAction SilentlyContinue }
    if (Get-WorkerTask) { Stop-ScheduledTask -TaskName 'ERP-1C' -ErrorAction SilentlyContinue }
    Stop-FromPid (Join-Path $root 'erp.pid')
    Stop-FromPid (Join-Path $root 'erp-1c.pid')
}
function Start-App([string]$root) {
    if (Get-WorkerTask) { Start-ScheduledTask -TaskName 'ERP-1C' }
    if (Get-AppTask) { Start-ScheduledTask -TaskName 'ERP'; return }
    $python = Join-Path $root 'current\venv\Scripts\python.exe'
    $serve = Join-Path $root 'current\backend\serve.py'
    $envFile = Join-Path $root '.env'
    Start-Process -FilePath $python -ArgumentList "`"$serve`"", "`"$envFile`"" -WindowStyle Hidden -WorkingDirectory (Join-Path $root 'current\backend')
}
function Test-App([int]$port) {
    for ($i = 0; $i -lt 30; $i++) {
        Start-Sleep -Seconds 1
        try {
            $page = Invoke-WebRequest "http://127.0.0.1:$port/" -UseBasicParsing -TimeoutSec 5
            if ($page.Content -match '/static/assets/[^"]+\.js') {
                $script = Invoke-WebRequest "http://127.0.0.1:$port$($Matches[0])" -UseBasicParsing -TimeoutSec 5
                if ($script.StatusCode -eq 200) { return $true }
            }
        } catch { }
    }
    $false
}
function Set-Current([string]$root, [string]$release) {
    $link = Join-Path $root 'current'
    if (Test-Path $link) { cmd /c rmdir "$link" | Out-Null }
    New-Item -ItemType Junction -Path $link -Target (Join-Path $root "releases\$release") | Out-Null
}
function Set-EnvValues([string]$path, [hashtable]$values) {
    $lines = @(Get-Content -LiteralPath $path | Where-Object { $_ -notmatch ('^\s*(' + (($values.Keys | ForEach-Object { [regex]::Escape($_) }) -join '|') + ')\s*=') })
    $lines += $values.Keys | ForEach-Object { "$_=$($values[$_])" }
    Set-Content -LiteralPath $path -Value $lines -Encoding ASCII
}
function Get-PostgresInfo($settings) {
    if ($settings['DATABASE_URL'] -notmatch '^postgres(?:ql)?://([^:]+):([^@]+)@([^:/]+):(\d+)/(.+)$') { return $null }
    @{ User = $Matches[1]; Password = $Matches[2]; Host = $Matches[3]; Port = $Matches[4]; Name = $Matches[5] }
}
function Backup-Database([string]$root, $settings, [string]$label) {
    $stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
    $db = Get-PostgresInfo $settings
    if (-not $db) {
        $database = Join-Path $root 'data\erp.sqlite3'
        if (-not (Test-Path $database)) { return $null }
        $file = Join-Path $root "backups\$stamp-$label.sqlite3"
        Copy-Item $database $file
        return $file
    }
    $file = Join-Path $root "backups\$stamp-$label.dump"
    $env:PGPASSWORD = $db.Password
    try { & (Join-Path $root 'pgsql\bin\pg_dump.exe') -h $db.Host -p $db.Port -U $db.User -Fc -f $file $db.Name }
    finally { Remove-Item Env:PGPASSWORD }
    if ($LASTEXITCODE -ne 0) { throw 'Copia bazei a esuat.' }
    $file
}
function Restore-Database([string]$root, $settings, [string]$file) {
    $db = Get-PostgresInfo $settings
    if (-not $db) { Copy-Item $file (Join-Path $root 'data\erp.sqlite3') -Force; return }
    $env:PGPASSWORD = $db.Password
    try { & (Join-Path $root 'pgsql\bin\pg_restore.exe') -h $db.Host -p $db.Port -U $db.User -d $db.Name --clean --if-exists --no-owner $file }
    finally { Remove-Item Env:PGPASSWORD }
    if ($LASTEXITCODE -ne 0) { throw 'Restaurarea bazei a esuat.' }
}
