# Verificare pe server. Doar citeste: nu instaleaza si nu schimba nimic.
# Nu deschide baza 1C si nu citeste parole. Rezultatul: server-check.txt, langa script.
param([string]$OneCPath = 'D:\1C\Baza', [int]$Port = 8000)
$out = Join-Path $PSScriptRoot 'server-check.txt'
function Section($title) { "`r`n== $title ==" }
$report = & {
    Section 'Windows'
    $os = Get-WmiObject Win32_OperatingSystem
    "$($os.Caption) | versiune $($os.Version) | $($os.OSArchitecture)"
    "PowerShell $($PSVersionTable.PSVersion)"
    "RAM total GB: $([math]::Round($os.TotalVisibleMemorySize / 1MB, 1)) | liber GB: $([math]::Round($os.FreePhysicalMemory / 1MB, 1))"
    $admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
    "Rulat ca administrator: $admin"
    Section 'Discuri'
    Get-WmiObject Win32_LogicalDisk -Filter 'DriveType=3' | ForEach-Object {
        "$($_.DeviceID) liber GB: $([math]::Round($_.FreeSpace / 1GB, 1)) din $([math]::Round($_.Size / 1GB, 1))"
    }
    Section 'Python'
    foreach ($name in 'python', 'py') {
        $found = Get-Command $name -ErrorAction SilentlyContinue
        if ($found) { "$name -> $($found.Source)"; & $name --version } else { "$name lipseste" }
    }
    Section "Portul $Port"
    $used = netstat -ano | Select-String ":$Port\s.*LISTENING"
    if ($used) { $used } else { 'liber' }
    Section 'Servicii'
    Get-Service | Where-Object { $_.Name -match '1C|Firebird|postgres|W3SVC' -or $_.DisplayName -match '1C|Firebird|PostgreSQL' } |
        ForEach-Object { "$($_.Name) | $($_.DisplayName) | $($_.Status)" }
    Section '1C instalat'
    foreach ($dir in 'C:\Program Files\1cv8', 'C:\Program Files (x86)\1cv8', 'C:\Program Files (x86)\1Cv77') {
        if (Test-Path $dir) { $dir; Get-ChildItem $dir -Directory | ForEach-Object { "  $($_.Name)" } }
    }
    Section "Dosarul 1C: $OneCPath"
    if (Test-Path -LiteralPath $OneCPath) {
        Get-ChildItem -LiteralPath $OneCPath | Sort-Object LastWriteTime -Descending | Select-Object -First 30 | ForEach-Object {
            "$($_.LastWriteTime.ToString('yyyy-MM-dd HH:mm')) | $([math]::Round($_.Length / 1MB, 1)) MB | $($_.Name)"
        }
    } else { 'nu exista' }
}
$report | Out-File -FilePath $out -Encoding utf8
$report
"`r`nSalvat in $out"
