# Construieste DM-Setup.exe (instalarea DM pe calculatoarele din retea) din deploy\client\DMSetup.cs, cu csc.exe din
# .NET Framework 4, care exista pe orice Windows 10/11: nu trebuie instalat nimic. Rezultatul: releases\DM-Setup.exe.
# Adresa serverului se poate schimba cu -Server.
# Amprenta certificatului se ia de pe server (C:\ERP\DM-certificat.crt), nu din retea: un certificat strecurat pe drum
# ar ajunge altfel in lista de incredere a fiecarui calculator. La un certificat nou se da -Thumbprint cu amprenta noua.
# -Networks sunt retelele din regula de firewall ERP-HTTPS a serverului; instalatorul spune omului daca reteaua lui
# nu e printre ele. Le tii la zi cand se schimba regula.
param(
    [string]$Server = "https://192.168.154.10/",
    [string]$Thumbprint = "0000000000000000000000000000000000000000",
    [string[]]$Networks = @("192.168.154.0/24", "192.168.160.0/24", "192.168.161.0/24", "192.168.171.0/24", "192.168.200.0/24"),
    [string]$Out = ""
)
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
$client = Join-Path $PSScriptRoot "client"
$work = Join-Path $env:TEMP "dm-client-build"
$out = if ($Out) { $Out } else { Join-Path $root "releases\DM-Setup.exe" }
$csc = Join-Path $env:WINDIR "Microsoft.NET\Framework64\v4.0.30319\csc.exe"
if (-not (Test-Path $csc)) { $csc = Join-Path $env:WINDIR "Microsoft.NET\Framework\v4.0.30319\csc.exe" }
if (-not (Test-Path $csc)) { throw "Nu am gasit csc.exe din .NET Framework 4." }
if (-not $Server.EndsWith("/")) { $Server = "$Server/" }
if (Test-Path $work) { Remove-Item $work -Recurse -Force }
New-Item -ItemType Directory -Force -Path $work, (Split-Path $out) | Out-Null

# Certificatul HTTPS al serverului intra in instalator: calculatorul il are inainte de prima deschidere a DM.
$certificate = Join-Path $work "dm.crt"
& curl.exe -sk --fail -o $certificate ($Server.TrimEnd("/") + "/api/certificate/")
if ($LASTEXITCODE -ne 0 -or -not (Test-Path $certificate)) { throw "Nu am putut lua certificatul de la $Server." }
$authority = New-Object System.Security.Cryptography.X509Certificates.X509Certificate2 $certificate
if ($authority.Thumbprint -ne $Thumbprint.ToUpper()) {
    throw "Certificatul primit de la $Server are amprenta $($authority.Thumbprint), nu $Thumbprint. Nu se pune in instalator."
}
# In instalator intra doar certificatul verificat, rescris din obiect: un fisier cu mai multe certificate ar trece altfel
# de verificare cu primul si ar duce pe calculatoare si pe celelalte.
[IO.File]::WriteAllBytes($certificate, $authority.Export([System.Security.Cryptography.X509Certificates.X509ContentType]::Cert))
Write-Host "Certificat: $($authority.Subject), amprenta $($authority.Thumbprint), valabil pana la $($authority.NotAfter.ToString('dd.MM.yyyy'))"

# Build.cs: adresa, amprenta, retelele si versiunea (data construirii) intra in program.
$now = Get-Date
$version = $now.ToString("yyyy.MM.dd")
$fileVersion = "$version.$($now.ToString('HHmm').TrimStart('0'))"
if ($fileVersion.EndsWith(".")) { $fileVersion += "0" }
function Quote([string]$text) { '"' + $text.Replace('\', '\\').Replace('"', '\"') + '"' }
$networkList = ($Networks | ForEach-Object { Quote $_ }) -join ", "
$build = @"
using System.Reflection;
[assembly: AssemblyVersion("$fileVersion")]
[assembly: AssemblyFileVersion("$fileVersion")]
[assembly: AssemblyInformationalVersion("$version")]
namespace DmSetup
{
    static class Build
    {
        public const string Server = $(Quote $Server);
        public const string Thumbprint = $(Quote $authority.Thumbprint);
        public const string Version = $(Quote $version);
        public const string Built = $(Quote $now.ToString('dd.MM.yyyy HH:mm'));
        public static readonly string[] Networks = { $networkList };
    }
}
"@
$buildFile = Join-Path $work "Build.cs"
[IO.File]::WriteAllText($buildFile, $build, (New-Object Text.UTF8Encoding $true))

if (Test-Path $out) { Remove-Item $out -Force }
$icon = Join-Path $client "dm.ico"
$arguments = @(
    "/nologo", "/target:winexe", "/optimize+", "/codepage:65001", "/platform:anycpu",
    "/out:$out",
    "/win32icon:$icon",
    "/win32manifest:$(Join-Path $client 'DM-Setup.manifest')",
    "/r:System.dll", "/r:System.Core.dll", "/r:System.Drawing.dll", "/r:System.Windows.Forms.dll", "/r:Microsoft.CSharp.dll",
    "/resource:$certificate,dm.crt",
    "/resource:$icon,dm.ico",
    (Join-Path $client "DMSetup.cs"), $buildFile
)
& $csc @arguments
if ($LASTEXITCODE -ne 0 -or -not (Test-Path $out)) { throw "Compilarea DM-Setup.exe a esuat." }
Remove-Item $work -Recurse -Force
Write-Output "Gata: $out ($([math]::Round((Get-Item $out).Length / 1KB)) KB), versiunea $version, server $Server"
