// DM-Setup.exe: instalarea DM pe un calculator din retea, cu fereastra proprie si verificarea legaturii cu serverul.
// Se compileaza cu csc.exe din .NET Framework 4 (exista pe orice Windows 10/11), deci C# 5: fara $"", ?. sau =>
// pe membri. Build.cs (adresa, amprenta, retelele permise, versiunea) il scrie deploy\build-client.ps1.
// Nu cere drepturi de administrator: certificatul intra la utilizatorul curent, iconitele pe Desktop si in Start,
// iar DM apare in "Aplicatii instalate" (HKCU) cu Dezinstalare.
// Parametri: /quiet (fara ferestre; cod 0 bine, 2 instalat cu avertismente, 1 eroare), /uninstall,
// /server:https://adresa/ (alt server), /keepcert (la dezinstalare pastreaza certificatul).
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Text;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Net;
using System.Net.NetworkInformation;
using System.Net.Security;
using System.Net.Sockets;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Security.Cryptography.X509Certificates;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

[assembly: AssemblyTitle("DM - instalare")]
[assembly: AssemblyDescription("Instalarea DM pe calculatoarele DEMOTRADE")]
[assembly: AssemblyCompany("DEMOTRADE")]
[assembly: AssemblyProduct("DM")]
[assembly: AssemblyCopyright("Proiect realizat de Marius Dicusară")]
[assembly: System.Runtime.Versioning.TargetFramework(".NETFramework,Version=v4.8", FrameworkDisplayName = ".NET Framework 4.8")]

namespace DmSetup
{
    static class Program
    {
        [STAThread]
        static int Main(string[] args)
        {
            var options = Options.Parse(args);
            if (options.Quiet) return Quiet.Run(options);
            Native.SetProcessDPIAware();
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            var form = new SetupForm(options);
            Application.Run(form);
            return form.ExitCode;
        }
    }

    class Options
    {
        public bool Quiet, Uninstall, KeepCertificate;
        public string Server = Build.Server;

        public static Options Parse(string[] args)
        {
            var o = new Options();
            foreach (var raw in args)
            {
                var a = raw.Trim();
                var low = a.ToLowerInvariant().TrimStart('/', '-');
                if (low == "quiet" || low == "q" || low == "s" || low == "silent") o.Quiet = true;
                else if (low == "uninstall" || low == "remove") o.Uninstall = true;
                else if (low == "keepcert") o.KeepCertificate = true;
                else if (low.StartsWith("server:") || low.StartsWith("server=")) o.Server = a.Substring(a.IndexOfAny(new[] { ':', '=' }) + 1);
            }
            Uri uri;
            if (!Uri.TryCreate(o.Server, UriKind.Absolute, out uri) || (uri.Scheme != "https" && uri.Scheme != "http")) o.Server = Build.Server;
            if (!o.Server.EndsWith("/")) o.Server += "/";
            return o;
        }
    }

    enum Mark { Pending, Running, Ok, Warn, Fail, Skip }

    // Rezultatul verificarii legaturii; Problem e propozitia pe care o citeste omul.
    class Diagnosis
    {
        public string Host;
        public int Port;
        public IPAddress HostIp, Ip;
        public string Adapter = "", Gateway = "", Network = "";
        public bool HasNetwork, Allowed;
        public string PortState = "";  // ok, refused, timeout, unreachable, error, skip
        public string PortError = "";
        public long PortMs;
        public bool PingTried, PingOk;
        public string CertState = "";  // ok, mismatch, tls, skip
        public string CertInfo = "";
        public int HttpStatus;
        public string HttpError = "";
        public string ProblemTitle, Problem;
        public bool Fine { get { return PortState == "ok" && CertState == "ok" && HttpStatus == 200; } }
    }

    class InstallResult
    {
        public bool CertificateOk = true;
        public string CertificateProblem;
        public string Browser;
        public string Error;
    }

    class Existing
    {
        public bool Present;
        public string When = "";
        public string Server = "";
    }

    static class Engine
    {
        const string UninstallKey = @"Software\Microsoft\Windows\CurrentVersion\Uninstall\DM";
        public static readonly string Home = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "DM");
        public static string DesktopLink { get { return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), "DM.lnk"); } }
        public static string StartLink { get { return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs), "DM.lnk"); } }

        static X509Certificate2 authority;
        public static X509Certificate2 Authority
        {
            get { if (authority == null) authority = new X509Certificate2(Resource("dm.crt")); return authority; }
        }

        public static byte[] Resource(string name)
        {
            using (var s = Assembly.GetExecutingAssembly().GetManifestResourceStream(name))
            {
                var m = new MemoryStream();
                s.CopyTo(m);
                return m.ToArray();
            }
        }

        public static Existing FindExisting()
        {
            var e = new Existing();
            using (var key = Registry.CurrentUser.OpenSubKey(UninstallKey))
            {
                if (key != null)
                {
                    e.Present = true;
                    var date = key.GetValue("InstallDate") as string;
                    DateTime d;
                    if (date != null && DateTime.TryParseExact(date, "yyyyMMdd", CultureInfo.InvariantCulture, DateTimeStyles.None, out d)) e.When = d.ToString("dd.MM.yyyy");
                    e.Server = (key.GetValue("URLInfoAbout") as string) ?? "";
                }
            }
            var serverFile = Path.Combine(Home, "server.txt");
            if (File.Exists(DesktopLink) || File.Exists(StartLink) || File.Exists(serverFile)) e.Present = true;
            if (e.Present && e.When == "" && File.Exists(serverFile)) e.When = File.GetLastWriteTime(serverFile).ToString("dd.MM.yyyy");
            if (e.Present && e.Server == "" && File.Exists(serverFile)) e.Server = File.ReadAllText(serverFile).Trim().TrimStart('\uFEFF');
            return e;
        }

        // ---------- Verificarea legaturii ----------

        public static Diagnosis Check(string server, Action<int, Mark, string> step)
        {
            var d = new Diagnosis();
            var uri = new Uri(server);
            d.Host = uri.Host;
            d.Port = uri.Port;

            step(0, Mark.Running, "caut rețeaua folosită spre server");
            IPAddress hostIp;
            if (!IPAddress.TryParse(uri.Host, out hostIp))
            {
                try { hostIp = Dns.GetHostAddresses(uri.Host).FirstOrDefault(a => a.AddressFamily == AddressFamily.InterNetwork); }
                catch (SocketException) { hostIp = null; }
            }
            d.HostIp = hostIp;
            if (hostIp != null)
            {
                try
                {
                    using (var u = new Socket(AddressFamily.InterNetwork, SocketType.Dgram, ProtocolType.Udp))
                    {
                        u.Connect(hostIp, d.Port);
                        d.Ip = ((IPEndPoint)u.LocalEndPoint).Address;
                    }
                }
                catch (SocketException) { d.Ip = null; }
            }
            d.HasNetwork = d.Ip != null && !d.Ip.Equals(IPAddress.Any);
            if (hostIp == null)
            {
                step(0, Mark.Fail, "numele " + uri.Host + " nu se găsește în rețea");
                d.ProblemTitle = "Adresa serverului nu se găsește";
                d.Problem = "Numele " + uri.Host + " nu se poate traduce într-o adresă. Verifică adresa serverului sau folosește direct adresa IP.";
                for (int i = 1; i < 4; i++) step(i, Mark.Skip, "nu s-a verificat");
                return d;
            }
            if (!d.HasNetwork)
            {
                step(0, Mark.Fail, "calculatorul nu are drum spre " + hostIp);
                for (int i = 1; i < 4; i++) step(i, Mark.Skip, "nu s-a verificat");
                Diagnose(d);
                return d;
            }
            DescribeAdapter(d);
            d.Allowed = Build.Networks.Any(n => InNetwork(d.Ip, n));
            step(0, d.Allowed ? Mark.Ok : Mark.Warn, d.Ip + " · " + d.Adapter + " · " + (d.Allowed ? "rețea permisă" : "rețeaua nu e în lista serverului"));

            step(1, Mark.Running, "încerc " + hostIp + ":" + d.Port);
            TcpClient tcp = null;
            var watch = Stopwatch.StartNew();
            try
            {
                tcp = new TcpClient(AddressFamily.InterNetwork);
                var ar = tcp.BeginConnect(hostIp, d.Port, null, null);
                if (!ar.AsyncWaitHandle.WaitOne(5000)) d.PortState = "timeout";
                else
                {
                    try { tcp.EndConnect(ar); d.PortState = "ok"; }
                    catch (SocketException ex)
                    {
                        if (ex.SocketErrorCode == SocketError.ConnectionRefused) d.PortState = "refused";
                        else if (ex.SocketErrorCode == SocketError.NetworkUnreachable || ex.SocketErrorCode == SocketError.HostUnreachable) d.PortState = "unreachable";
                        else if (ex.SocketErrorCode == SocketError.TimedOut) d.PortState = "timeout";
                        else { d.PortState = "error"; d.PortError = ex.Message; }
                    }
                }
                d.PortMs = watch.ElapsedMilliseconds;
                if (d.PortState != "ok")
                {
                    d.PingTried = true;
                    try { d.PingOk = new Ping().Send(hostIp, 1500).Status == IPStatus.Success; } catch (PingException) { d.PingOk = false; }
                    string why = d.PortState == "refused" ? "serverul refuză legătura"
                        : d.PortState == "unreachable" ? "rețeaua nu are drum până la server"
                        : d.PortState == "timeout" ? "nu răspunde în 5 secunde"
                        : d.PortError;
                    step(1, Mark.Fail, why + (d.PingOk ? " (serverul răspunde la ping)" : ""));
                    step(2, Mark.Skip, "nu s-a verificat");
                    step(3, Mark.Skip, "nu s-a verificat");
                    Diagnose(d);
                    return d;
                }
                step(1, Mark.Ok, "răspunde în " + Math.Max(1, d.PortMs) + " ms");

                step(2, Mark.Running, "citesc certificatul serverului");
                X509Certificate2 leaf = null;
                var received = new X509Certificate2Collection();
                using (var ssl = new SslStream(tcp.GetStream(), false, (s, cert, chain, errors) =>
                {
                    if (cert != null) leaf = new X509Certificate2(cert);
                    if (chain != null) foreach (var el in chain.ChainElements) received.Add(el.Certificate);
                    return true;
                }))
                {
                    ssl.ReadTimeout = 8000;
                    ssl.WriteTimeout = 8000;
                    try { ssl.AuthenticateAsClient(uri.Host); }
                    catch (Exception ex)
                    {
                        d.CertState = "tls";
                        d.CertInfo = ex.Message;
                        step(2, Mark.Fail, "legătura HTTPS nu a pornit");
                        step(3, Mark.Skip, "nu s-a verificat");
                        Diagnose(d);
                        return d;
                    }
                    if (leaf == null || !SignedByAuthority(leaf, received))
                    {
                        d.CertState = "mismatch";
                        d.CertInfo = leaf == null ? "fără certificat" : leaf.Issuer;
                        step(2, Mark.Fail, "alt certificat decât cel al DM");
                        step(3, Mark.Skip, "nu s-a verificat");
                        Diagnose(d);
                        return d;
                    }
                    d.CertState = "ok";
                    d.CertInfo = "emis de " + leaf.Issuer + ", valabil până la " + leaf.NotAfter.ToString("dd.MM.yyyy HH:mm");
                    step(2, Mark.Ok, "amprenta autorității DM verificată");

                    step(3, Mark.Running, "deschid pagina DM");
                    try
                    {
                        var request = Encoding.ASCII.GetBytes("GET " + uri.PathAndQuery + " HTTP/1.1\r\nHost: " + uri.Host + "\r\nUser-Agent: DM-Setup/" + Build.Version + "\r\nConnection: close\r\n\r\n");
                        ssl.Write(request);
                        ssl.Flush();
                        var buffer = new byte[2048];
                        var head = new StringBuilder();
                        while (head.ToString().IndexOf("\r\n", StringComparison.Ordinal) < 0 && head.Length < 4096)
                        {
                            int n = ssl.Read(buffer, 0, buffer.Length);
                            if (n <= 0) break;
                            head.Append(Encoding.ASCII.GetString(buffer, 0, n));
                        }
                        var m = Regex.Match(head.ToString(), @"^HTTP/\d(?:\.\d)? (\d{3})");
                        if (m.Success) d.HttpStatus = int.Parse(m.Groups[1].Value);
                        else d.HttpError = "răspuns necunoscut";
                    }
                    catch (Exception ex) { d.HttpError = ex.Message; }
                }
                if (d.HttpStatus == 200) step(3, Mark.Ok, "DM răspunde");
                else step(3, Mark.Fail, d.HttpStatus > 0 ? "serverul a răspuns cu codul " + d.HttpStatus : "fără răspuns: " + d.HttpError);
            }
            finally
            {
                if (tcp != null) tcp.Close();
            }
            Diagnose(d);
            return d;
        }

        // Lantul certificatului primit trebuie sa se termine in autoritatea DM din instalator, nu in alta.
        static bool SignedByAuthority(X509Certificate2 leaf, X509Certificate2Collection received)
        {
            using (var chain = new X509Chain())
            {
                chain.ChainPolicy.RevocationMode = X509RevocationMode.NoCheck;
                chain.ChainPolicy.VerificationFlags = X509VerificationFlags.AllowUnknownCertificateAuthority;
                chain.ChainPolicy.ExtraStore.Add(Authority);
                foreach (var c in received) chain.ChainPolicy.ExtraStore.Add(c);
                chain.Build(leaf);
                if (chain.ChainElements.Count == 0) return false;
                var root = chain.ChainElements[chain.ChainElements.Count - 1].Certificate;
                return string.Equals(root.Thumbprint, Authority.Thumbprint, StringComparison.OrdinalIgnoreCase);
            }
        }

        static void DescribeAdapter(Diagnosis d)
        {
            foreach (var nic in NetworkInterface.GetAllNetworkInterfaces())
            {
                IPInterfaceProperties props;
                try { props = nic.GetIPProperties(); } catch (NetworkInformationException) { continue; }
                foreach (var a in props.UnicastAddresses)
                {
                    if (!a.Address.Equals(d.Ip)) continue;
                    d.Adapter = nic.NetworkInterfaceType == NetworkInterfaceType.Wireless80211 ? "Wi-Fi"
                        : nic.NetworkInterfaceType == NetworkInterfaceType.Ethernet ? "cablu"
                        : nic.NetworkInterfaceType == NetworkInterfaceType.Ppp || nic.NetworkInterfaceType == NetworkInterfaceType.Tunnel ? "VPN"
                        : nic.Name;
                    if (nic.Description.IndexOf("VPN", StringComparison.OrdinalIgnoreCase) >= 0 || nic.Description.IndexOf("WireGuard", StringComparison.OrdinalIgnoreCase) >= 0) d.Adapter = "VPN";
                    var gw = props.GatewayAddresses.FirstOrDefault(g => g.Address.AddressFamily == AddressFamily.InterNetwork);
                    if (gw != null) d.Gateway = gw.Address.ToString();
                    if (a.IPv4Mask != null)
                    {
                        var mask = ToUInt(a.IPv4Mask);
                        int bits = 0;
                        for (uint m = mask; m != 0; m <<= 1) bits++;
                        d.Network = FromUInt(ToUInt(d.Ip) & mask) + "/" + bits;
                    }
                }
            }
            if (d.Adapter == "") d.Adapter = "rețea";
            if (d.Network == "") d.Network = FromUInt(ToUInt(d.Ip) & 0xFFFFFF00u) + "/24";
        }

        static uint ToUInt(IPAddress ip)
        {
            var b = ip.GetAddressBytes();
            return ((uint)b[0] << 24) | ((uint)b[1] << 16) | ((uint)b[2] << 8) | b[3];
        }

        static string FromUInt(uint v)
        {
            return string.Format("{0}.{1}.{2}.{3}", v >> 24, (v >> 16) & 255, (v >> 8) & 255, v & 255);
        }

        static bool InNetwork(IPAddress ip, string cidr)
        {
            var parts = cidr.Split('/');
            IPAddress net;
            if (parts.Length != 2 || !IPAddress.TryParse(parts[0], out net)) return false;
            int bits = int.Parse(parts[1]);
            uint mask = bits == 0 ? 0 : uint.MaxValue << (32 - bits);
            return (ToUInt(ip) & mask) == (ToUInt(net) & mask);
        }

        // Propozitia pentru om: ce nu merge si cui sa-i spuna.
        static void Diagnose(Diagnosis d)
        {
            string server = d.HostIp + ":" + d.Port;
            string net = d.Network == "" ? "rețeaua acestui calculator" : "rețeaua " + d.Network;
            if (!d.HasNetwork)
            {
                d.ProblemTitle = "Calculatorul nu e în rețea";
                d.Problem = "Nu am găsit nicio legătură spre " + d.HostIp + ". Verifică cablul sau Wi-Fi-ul firmei și apasă „Încearcă din nou”.";
            }
            else if (d.PortState == "refused")
            {
                d.ProblemTitle = "DM e oprit pe server";
                d.Problem = "Serverul " + d.HostIp + " e pornit, dar portul " + d.Port + " refuză legătura: serviciul HTTPS al DM (Caddy) nu rulează. Anunță administratorul DM.";
            }
            else if (d.PortState == "unreachable")
            {
                d.ProblemTitle = "Rețeaua nu are drum până la server";
                d.Problem = "Din " + net + " nu există rută spre " + d.HostIp + ". Cere administratorului rețelei să lege " + net + " de serverul " + server + ".";
            }
            else if (d.PortState == "timeout" && !d.Allowed)
            {
                d.ProblemTitle = "Rețeaua nu e lăsată să intre la DM";
                d.Problem = "Calculatorul e în " + net + ", care nu e în regula de firewall a serverului (ERP-HTTPS, portul " + d.Port + "). Cere administratorului să adauge " + d.Network + " în regula ERP-HTTPS și, dacă trece prin FortiGate, să lase " + d.Network + " spre " + server + ".";
            }
            else if (d.PortState == "timeout" && d.PingOk)
            {
                d.ProblemTitle = "Portul " + d.Port + " e blocat pe drum";
                d.Problem = "Serverul se vede în rețea (răspunde la ping), dar portul " + d.Port + " nu răspunde. Îl oprește un firewall: FortiGate sau cel de pe acest calculator. Cere administratorului rețelei să lase " + d.Ip + " (" + net + ") spre " + server + ".";
            }
            else if (d.PortState == "timeout")
            {
                d.ProblemTitle = "Serverul nu răspunde din această rețea";
                d.Problem = "Din " + net + " serverul " + d.HostIp + " nu răspunde deloc. Probabil rețeaua nu are rută până la server sau FortiGate oprește legătura. Cere administratorului rețelei să lase " + d.Network + " spre " + server + ".";
            }
            else if (d.PortState == "error")
            {
                d.ProblemTitle = "Legătura cu serverul a eșuat";
                d.Problem = "Windows a spus: " + d.PortError;
            }
            else if (d.CertState == "mismatch")
            {
                d.ProblemTitle = "Răspunde alt certificat decât cel al DM";
                d.Problem = "La " + server + " a răspuns un certificat emis de „" + d.CertInfo + "”, nu cel al DM. Poate fi un antivirus sau un filtru care verifică HTTPS, ori alt server la aceeași adresă. Certificatul DM se instalează oricum doar pe cel verificat; anunță administratorul DM.";
            }
            else if (d.CertState == "tls")
            {
                d.ProblemTitle = "Legătura HTTPS nu a pornit";
                d.Problem = "Portul " + d.Port + " răspunde, dar HTTPS nu s-a putut deschide (" + d.CertInfo + "). Poate fi un filtru de rețea sau Caddy pornit greșit. Anunță administratorul DM.";
            }
            else if (d.HttpStatus == 502 || d.HttpStatus == 503 || d.HttpStatus == 504)
            {
                d.ProblemTitle = "DM e oprit pe server";
                d.Problem = "HTTPS merge, dar aplicația DM din spatele lui nu răspunde (codul " + d.HttpStatus + "). Anunță administratorul DM.";
            }
            else if (d.HttpStatus != 200)
            {
                d.ProblemTitle = "DM a răspuns neobișnuit";
                d.Problem = d.HttpStatus > 0 ? "Pagina DM a răspuns cu codul " + d.HttpStatus + "." : "Pagina DM nu a răspuns: " + d.HttpError;
            }
        }

        public static string Report(Diagnosis d, string server, string extra)
        {
            var r = new StringBuilder();
            r.AppendLine("DM — raport de instalare");
            r.AppendLine("Data: " + DateTime.Now.ToString("dd.MM.yyyy HH:mm:ss"));
            r.AppendLine("Instalator: versiunea " + Build.Version);
            r.AppendLine("Calculator: " + Environment.MachineName + ", utilizator " + Environment.UserName);
            r.AppendLine("Windows: " + Environment.OSVersion.VersionString);
            r.AppendLine("Server: " + server);
            if (d != null)
            {
                r.AppendLine("Adresa calculatorului: " + (d.Ip == null ? "—" : d.Ip.ToString()) + " (" + d.Adapter + "), rețeaua " + d.Network + ", poarta " + (d.Gateway == "" ? "—" : d.Gateway));
                r.AppendLine("Rețea permisă pe server: " + (d.Allowed ? "da" : "nu") + " (" + string.Join(", ", Build.Networks) + ")");
                r.AppendLine("Portul " + d.Port + ": " + d.PortState + (d.PortState == "ok" ? " în " + d.PortMs + " ms" : "") + (d.PortError != "" ? " — " + d.PortError : ""));
                if (d.PingTried) r.AppendLine("Ping: " + (d.PingOk ? "răspunde" : "nu răspunde"));
                r.AppendLine("Certificat: " + (d.CertState == "" ? "nu s-a verificat" : d.CertState) + (d.CertInfo != "" ? " — " + d.CertInfo : ""));
                r.AppendLine("Pagina DM: " + (d.HttpStatus > 0 ? "codul " + d.HttpStatus : (d.HttpError != "" ? d.HttpError : "nu s-a verificat")));
                r.AppendLine();
                r.AppendLine(d.Fine ? "Concluzie: legătura cu serverul e în regulă." : "Concluzie: " + d.ProblemTitle + ". " + d.Problem);
            }
            if (!string.IsNullOrEmpty(extra)) { r.AppendLine(); r.AppendLine(extra); }
            return r.ToString();
        }

        // ---------- Instalarea ----------

        public static string FindBrowser()
        {
            var pf86 = Environment.GetFolderPath(Environment.SpecialFolder.ProgramFilesX86);
            var pf = Environment.GetEnvironmentVariable("ProgramW6432") ?? Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles);
            var local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
            var candidates = new List<string> {
                Path.Combine(pf86, @"Microsoft\Edge\Application\msedge.exe"),
                Path.Combine(pf, @"Microsoft\Edge\Application\msedge.exe"),
                AppPath("msedge.exe"),
                Path.Combine(pf, @"Google\Chrome\Application\chrome.exe"),
                Path.Combine(pf86, @"Google\Chrome\Application\chrome.exe"),
                Path.Combine(local, @"Google\Chrome\Application\chrome.exe"),
                AppPath("chrome.exe"),
            };
            return candidates.FirstOrDefault(c => !string.IsNullOrEmpty(c) && File.Exists(c));
        }

        static string AppPath(string exe)
        {
            foreach (var hive in new[] { Registry.CurrentUser, Registry.LocalMachine })
            {
                using (var k = hive.OpenSubKey(@"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\" + exe))
                {
                    if (k != null) { var v = k.GetValue("") as string; if (!string.IsNullOrEmpty(v)) return v.Trim('"'); }
                }
            }
            return null;
        }

        public static string BrowserName(string path)
        {
            if (path == null) return "";
            return path.EndsWith("msedge.exe", StringComparison.OrdinalIgnoreCase) ? "Microsoft Edge" : "Google Chrome";
        }

        static bool InStore(StoreLocation location)
        {
            var store = new X509Store(StoreName.Root, location);
            try
            {
                store.Open(OpenFlags.ReadOnly);
                return store.Certificates.Find(X509FindType.FindByThumbprint, Authority.Thumbprint, false).Count > 0;
            }
            catch (System.Security.Cryptography.CryptographicException) { return false; }
            finally { store.Close(); }
        }

        public static bool CertificatePresent { get { return InStore(StoreLocation.CurrentUser) || InStore(StoreLocation.LocalMachine); } }

        public static InstallResult Install(string server, Action<int, Mark, string> step)
        {
            var result = new InstallResult();
            try
            {
                // 0. Certificatul: exact cel verificat la construire, la utilizatorul curent. Windows cere confirmarea.
                if (CertificatePresent) step(0, Mark.Ok, "era deja instalat");
                else
                {
                    step(0, Mark.Running, "Windows îți cere confirmarea: răspunde „Da”");
                    try
                    {
                        var store = new X509Store(StoreName.Root, StoreLocation.CurrentUser);
                        store.Open(OpenFlags.ReadWrite);
                        try { store.Add(Authority); } finally { store.Close(); }
                    }
                    catch (System.Security.Cryptography.CryptographicException) { }
                    if (CertificatePresent) step(0, Mark.Ok, "instalat în lista de încredere");
                    else
                    {
                        result.CertificateOk = false;
                        result.CertificateProblem = "Certificatul DM nu a fost instalat (ai răspuns „Nu” sau Windows l-a refuzat). Fără el browserul spune că legătura nu e sigură. Pornește din nou instalarea și răspunde „Da”.";
                        step(0, Mark.Warn, "nu a fost instalat");
                    }
                }

                step(1, Mark.Running, "caut Microsoft Edge sau Google Chrome");
                result.Browser = FindBrowser();
                if (result.Browser == null)
                {
                    result.Error = "Nu am găsit Microsoft Edge sau Google Chrome pe acest calculator. Instalează unul dintre ele și pornește din nou instalarea.";
                    step(1, Mark.Fail, "nu există Edge sau Chrome");
                    step(2, Mark.Skip, "nu s-a făcut");
                    step(3, Mark.Skip, "nu s-a făcut");
                    return result;
                }
                Directory.CreateDirectory(Home);
                var icon = Path.Combine(Home, "dm.ico");
                File.WriteAllBytes(icon, Resource("dm.ico"));
                File.WriteAllText(Path.Combine(Home, "server.txt"), server, new UTF8Encoding(false));
                Shortcut(DesktopLink, result.Browser, server, icon);
                step(1, Mark.Ok, "se deschide cu " + BrowserName(result.Browser));

                step(2, Mark.Running, "pun iconița în meniul Start");
                Shortcut(StartLink, result.Browser, server, icon);
                step(2, Mark.Ok, "DM apare în meniul Start");

                step(3, Mark.Running, "înregistrez DM în Windows");
                Register(server, icon);
                step(3, Mark.Ok, "în Setări → Aplicații, cu Dezinstalare");
            }
            catch (Exception ex)
            {
                result.Error = "Instalarea s-a oprit: " + ex.Message;
            }
            return result;
        }

        static void Shortcut(string path, string browser, string server, string icon)
        {
            Directory.CreateDirectory(Path.GetDirectoryName(path));
            var type = Type.GetTypeFromProgID("WScript.Shell");
            dynamic shell = Activator.CreateInstance(type);
            try
            {
                dynamic link = shell.CreateShortcut(path);
                link.TargetPath = browser;
                link.Arguments = "--app=" + server + " --new-window";
                link.IconLocation = icon + ",0";
                link.Description = "DM - evidența DEMOTRADE";
                link.WorkingDirectory = Path.GetDirectoryName(browser);
                link.Save();
                Marshal.FinalReleaseComObject(link);
            }
            finally { Marshal.FinalReleaseComObject(shell); }
        }

        static void Register(string server, string icon)
        {
            var self = Assembly.GetExecutingAssembly().Location;
            var target = Path.Combine(Home, "DM-Setup.exe");
            if (!string.Equals(Path.GetFullPath(self), Path.GetFullPath(target), StringComparison.OrdinalIgnoreCase)) File.Copy(self, target, true);
            using (var key = Registry.CurrentUser.CreateSubKey(UninstallKey))
            {
                key.SetValue("DisplayName", "DM");
                key.SetValue("DisplayVersion", Build.Version);
                key.SetValue("Publisher", "DEMOTRADE");
                key.SetValue("DisplayIcon", icon);
                key.SetValue("InstallLocation", Home);
                key.SetValue("InstallDate", DateTime.Now.ToString("yyyyMMdd"));
                key.SetValue("URLInfoAbout", server);
                key.SetValue("UninstallString", "\"" + target + "\" /uninstall");
                key.SetValue("QuietUninstallString", "\"" + target + "\" /uninstall /quiet");
                key.SetValue("NoModify", 1, RegistryValueKind.DWord);
                key.SetValue("NoRepair", 1, RegistryValueKind.DWord);
                key.SetValue("EstimatedSize", (int)Math.Max(1, new FileInfo(target).Length / 1024), RegistryValueKind.DWord);
            }
        }

        public static string Uninstall(bool keepCertificate, Action<int, Mark, string> step)
        {
            string warning = null;
            step(0, Mark.Running, "șterg iconițele");
            foreach (var link in new[] { DesktopLink, StartLink }) if (File.Exists(link)) File.Delete(link);
            step(0, Mark.Ok, "șterse de pe Desktop și din Start");

            if (keepCertificate) step(1, Mark.Skip, "păstrat la cerere");
            else if (!InStore(StoreLocation.CurrentUser)) step(1, Mark.Ok, InStore(StoreLocation.LocalMachine) ? "e pus de administrator pentru tot calculatorul; rămâne" : "nu era instalat");
            else
            {
                step(1, Mark.Running, "Windows îți cere confirmarea: răspunde „Da”");
                try
                {
                    var store = new X509Store(StoreName.Root, StoreLocation.CurrentUser);
                    store.Open(OpenFlags.ReadWrite);
                    try { foreach (var c in store.Certificates.Find(X509FindType.FindByThumbprint, Authority.Thumbprint, false)) store.Remove(c); }
                    finally { store.Close(); }
                }
                catch (System.Security.Cryptography.CryptographicException) { }
                if (InStore(StoreLocation.CurrentUser))
                {
                    warning = "Certificatul DM a rămas (ai răspuns „Nu”). Nu strică nimic; îl poți șterge pornind din nou dezinstalarea.";
                    step(1, Mark.Warn, "a rămas instalat");
                }
                else step(1, Mark.Ok, "scos din lista de încredere");
            }

            step(2, Mark.Running, "scot DM din lista de aplicații");
            Registry.CurrentUser.DeleteSubKeyTree(UninstallKey, false);
            step(2, Mark.Ok, "scos din Setări → Aplicații");

            step(3, Mark.Running, "șterg fișierele DM");
            var self = Assembly.GetExecutingAssembly().Location;
            bool runningFromHome = self.StartsWith(Home + "\\", StringComparison.OrdinalIgnoreCase);
            if (Directory.Exists(Home))
            {
                foreach (var file in Directory.GetFiles(Home, "*", SearchOption.AllDirectories))
                {
                    if (string.Equals(file, self, StringComparison.OrdinalIgnoreCase)) continue;
                    try { File.Delete(file); } catch (IOException) { } catch (UnauthorizedAccessException) { }
                }
                if (runningFromHome)
                {
                    // Programul nu se poate sterge cat ruleaza: dosarul pleaca la cateva secunde dupa inchidere.
                    var cmd = new ProcessStartInfo("cmd.exe", "/c ping 127.0.0.1 -n 4 > nul & rmdir /s /q \"" + Home + "\"");
                    cmd.CreateNoWindow = true;
                    cmd.UseShellExecute = false;
                    cmd.WindowStyle = ProcessWindowStyle.Hidden;
                    Process.Start(cmd);
                }
                else
                {
                    // Explorer sau antivirusul pot tine dosarul ocupat o clipa dupa stergerea iconitei.
                    for (int i = 0; i < 10 && Directory.Exists(Home); i++)
                    {
                        try { Directory.Delete(Home, true); }
                        catch (IOException) { Thread.Sleep(300); }
                        catch (UnauthorizedAccessException) { Thread.Sleep(300); }
                    }
                }
            }
            if (!runningFromHome && Directory.Exists(Home)) step(3, Mark.Warn, "dosarul " + Home + " a rămas; îl poți șterge de mână");
            else step(3, Mark.Ok, "dosarul " + Home + " șters");
            return warning;
        }

        public static void Log(string text)
        {
            try
            {
                Directory.CreateDirectory(Home);
                File.WriteAllText(Path.Combine(Home, "instalare.log"), text, new UTF8Encoding(true));
            }
            catch (IOException) { }
            catch (UnauthorizedAccessException) { }
        }

        public static void Open(string browser, string server)
        {
            if (browser == null) return;
            try { Process.Start(browser, "--app=" + server + " --new-window"); } catch (System.ComponentModel.Win32Exception) { }
        }
    }

    static class Quiet
    {
        public static int Run(Options o)
        {
            Action<int, Mark, string> none = (i, m, s) => { };
            if (o.Uninstall)
            {
                var warning = Engine.Uninstall(o.KeepCertificate, none);
                return warning == null ? 0 : 2;
            }
            var d = Engine.Check(o.Server, none);
            var r = Engine.Install(o.Server, none);
            var extra = r.Error ?? r.CertificateProblem ?? "Instalat: iconița DM pe Desktop și în Start (" + Engine.BrowserName(r.Browser) + ").";
            Engine.Log(Engine.Report(d, o.Server, extra));
            if (r.Error != null) return 1;
            return r.CertificateOk && d.Fine ? 0 : 2;
        }
    }

    static class Native
    {
        [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
        [DllImport("user32.dll")] public static extern bool ReleaseCapture();
        [DllImport("user32.dll")] public static extern IntPtr SendMessage(IntPtr hWnd, int msg, IntPtr wParam, IntPtr lParam);
        [DllImport("dwmapi.dll")] public static extern int DwmSetWindowAttribute(IntPtr hwnd, int attr, ref int value, int size);
    }

    // ================= Interfata =================

    enum Page { Welcome, Existing, Check, Install, Done, Uninstall, Removed }

    class Row
    {
        public string Title, Detail;
        public Mark State;
        public double Since;
        public Row(string title, string detail) { Title = title; Detail = detail; }
    }

    class Button
    {
        public string Id, Text;
        public int Kind;   // 0 principal, 1 secundar, 2 legatura, 3 secundar rosu
        public Action Click;
        public RectangleF Rect;
        public float Hover;
        public Button(string id, string text, int kind, Action click) { Id = id; Text = text; Kind = kind; Click = click; }
    }

    class Particle
    {
        public float Angle, Speed, Size;
        public Color Color;
    }

    class SetupForm : Form
    {
        // Culorile DM (frontend/src/styles/tokens.css).
        static readonly Color Ink = Hex("141416"), InkSoft = Hex("6b6f78"), InkFaint = Hex("a3a6ad"), Line = Hex("e3e5e9");
        static readonly Color Violet = Hex("6e4aff"), VioletLight = Hex("8c70ff"), VioletSoft = Hex("eeeaff"), VioletInk = Hex("4b2fd1");
        static readonly Color Green = Hex("1f7a46"), GreenSoft = Hex("e5f5ec"), Red = Hex("c4282d"), RedSoft = Hex("fdecec");
        static readonly Color Amber = Hex("d98a00"), WarnInk = Hex("7a4800"), WarnSoft = Hex("fff3dc"), WarnLine = Hex("f0d9a8");
        static readonly Color Desk = Hex("f6f7f9"), Panel = Hex("141416"), DemoTradeRed = Hex("e31e24");

        const float W = 880, H = 580, Side = 272;
        float scale = 1f;
        readonly Options options;
        readonly Stopwatch clock = Stopwatch.StartNew();
        readonly System.Windows.Forms.Timer timer = new System.Windows.Forms.Timer();
        readonly Font fTitle, fBig, fText, fTextBold, fSmall, fSmallBold, fTiny, fButton, fBrand;
        readonly List<KeyValuePair<Color, GraphicsPath>> demotrade = new List<KeyValuePair<Color, GraphicsPath>>();

        Page page;
        double pageStart;
        bool uninstallMode, busy, openDm = true;
        List<Row> rows = new List<Row>();
        List<Button> buttons = new List<Button>();
        Existing existing;
        Diagnosis diagnosis;
        InstallResult result;
        string removeWarning;
        string toast; double toastAt = -10;
        readonly List<Particle> particles = new List<Particle>();
        RectangleF checkboxRect, minRect, closeRect;
        string hoverWindowButton;
        PointF mouse;
        public int ExitCode;

        public SetupForm(Options options)
        {
            this.options = options;
            FormBorderStyle = FormBorderStyle.None;
            StartPosition = FormStartPosition.CenterScreen;
            Text = "DM - instalare";
            ShowInTaskbar = true;
            KeyPreview = true;
            DoubleBuffered = true;
            SetStyle(ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer | ControlStyles.UserPaint | ControlStyles.ResizeRedraw, true);
            try { Icon = new Icon(new MemoryStream(Engine.Resource("dm.ico"))); } catch (ArgumentException) { }
            using (var g = CreateGraphics()) scale = g.DpiX / 96f;
            ClientSize = new Size((int)Math.Round(W * scale), (int)Math.Round(H * scale));
            BackColor = Color.White;

            var display = Family("Segoe UI Variable Display Semibold", "Segoe UI Semibold", "Segoe UI");
            var displayLight = Family("Segoe UI Variable Display", "Segoe UI");
            var textFamily = Family("Segoe UI Variable Text", "Segoe UI");
            var textBold = Family("Segoe UI Variable Text Semibold", "Segoe UI Semibold", "Segoe UI");
            fTitle = new Font(display, 27f, FontStyle.Regular, GraphicsUnit.Pixel);
            fBig = new Font(displayLight, 15.5f, FontStyle.Regular, GraphicsUnit.Pixel);
            fText = new Font(textFamily, 14.5f, FontStyle.Regular, GraphicsUnit.Pixel);
            fTextBold = new Font(textBold, 14.5f, FontStyle.Regular, GraphicsUnit.Pixel);
            fSmall = new Font(textFamily, 12.5f, FontStyle.Regular, GraphicsUnit.Pixel);
            fSmallBold = new Font(textBold, 12.5f, FontStyle.Regular, GraphicsUnit.Pixel);
            fTiny = new Font(textFamily, 11.5f, FontStyle.Regular, GraphicsUnit.Pixel);
            fButton = new Font(textBold, 14f, FontStyle.Regular, GraphicsUnit.Pixel);
            fBrand = new Font(display, 24f, FontStyle.Regular, GraphicsUnit.Pixel);
            LoadDemoTrade();

            existing = Engine.FindExisting();
            if (options.Uninstall) { uninstallMode = true; Go(Page.Existing); }
            else Go(existing.Present ? Page.Existing : Page.Welcome);

            timer.Interval = 15;
            timer.Tick += delegate { Tick(); };
            timer.Start();
        }

        static FontFamily Family(params string[] names)
        {
            var installed = new InstalledFontCollection().Families;
            foreach (var n in names)
                foreach (var f in installed)
                    if (string.Equals(f.Name, n, StringComparison.OrdinalIgnoreCase)) return f;
            return FontFamily.GenericSansSerif;
        }

        static Color Hex(string h)
        {
            return Color.FromArgb(Convert.ToInt32(h.Substring(0, 2), 16), Convert.ToInt32(h.Substring(2, 2), 16), Convert.ToInt32(h.Substring(4, 2), 16));
        }

        static Color A(Color c, double alpha)
        {
            return Color.FromArgb(Math.Max(0, Math.Min(255, (int)(alpha * 255))), c);
        }

        static Color Mix(Color a, Color b, float t)
        {
            t = Math.Max(0, Math.Min(1, t));
            return Color.FromArgb((int)(a.A + (b.A - a.A) * t), (int)(a.R + (b.R - a.R) * t), (int)(a.G + (b.G - a.G) * t), (int)(a.B + (b.B - a.B) * t));
        }

        double Now { get { return clock.Elapsed.TotalSeconds; } }
        static double Clamp(double v) { return v < 0 ? 0 : v > 1 ? 1 : v; }
        static double EaseOut(double t) { t = Clamp(t); return 1 - Math.Pow(1 - t, 3); }
        static double EaseBack(double t) { t = Clamp(t); const double c = 1.70158; return 1 + (c + 1) * Math.Pow(t - 1, 3) + c * Math.Pow(t - 1, 2); }

        // Sigla DemoTrade din SVG (doar M, L, Z): textul inchis devine alb pe banda intunecata, rosul ramane.
        void LoadDemoTrade()
        {
            try
            {
                var svg = Encoding.UTF8.GetString(Engine.Resource("demotrade.svg"));
                foreach (Match p in Regex.Matches(svg, "<path([^>]*)>"))
                {
                    var attrs = p.Groups[1].Value;
                    var dm = Regex.Match(attrs, "\\sd=\"([^\"]*)\"");
                    var fm = Regex.Match(attrs, "fill=\"([^\"]*)\"");
                    var fill = fm.Success ? fm.Groups[1].Value : "#000000";
                    if (!dm.Success || fill == "none") continue;
                    var color = fill.Equals("#e31e24", StringComparison.OrdinalIgnoreCase) ? DemoTradeRed : Color.FromArgb(235, 255, 255, 255);
                    var path = new GraphicsPath(FillMode.Winding);
                    var points = new List<PointF>();
                    var tokens = Regex.Matches(dm.Groups[1].Value, @"[MLZmlz]|-?(?:\d+\.?\d*|\.\d+)");
                    char cmd = 'M';
                    float? x = null;
                    foreach (Match t in tokens)
                    {
                        var v = t.Value;
                        if (char.IsLetter(v[0]))
                        {
                            cmd = char.ToUpperInvariant(v[0]);
                            if (cmd == 'Z' || cmd == 'M') { if (points.Count > 1) path.AddPolygon(points.ToArray()); points.Clear(); }
                            continue;
                        }
                        float n = float.Parse(v, CultureInfo.InvariantCulture);
                        if (x == null) { x = n; continue; }
                        points.Add(new PointF(x.Value, n));
                        x = null;
                    }
                    if (points.Count > 1) path.AddPolygon(points.ToArray());
                    demotrade.Add(new KeyValuePair<Color, GraphicsPath>(color, path));
                }
            }
            catch (Exception) { demotrade.Clear(); }
        }

        protected override CreateParams CreateParams
        {
            get { var cp = base.CreateParams; cp.ClassStyle |= 0x00020000; return cp; }  // umbra ferestrei
        }

        protected override void OnHandleCreated(EventArgs e)
        {
            base.OnHandleCreated(e);
            int round = 2;
            try { Native.DwmSetWindowAttribute(Handle, 33, ref round, 4); } catch (DllNotFoundException) { } catch (EntryPointNotFoundException) { }
        }

        // ---------- Pagini si fluxul ----------

        void Go(Page p)
        {
            page = p;
            pageStart = Now;
            buttons = new List<Button>();
            switch (p)
            {
                case Page.Welcome:
                    buttons.Add(new Button("start", "Începe instalarea", 0, StartCheck));
                    break;
                case Page.Existing:
                    if (uninstallMode)
                    {
                        buttons.Add(new Button("back", "Renunță", 1, delegate { Close(); }));
                        buttons.Add(new Button("remove", "Dezinstalează", 0, StartUninstall));
                    }
                    else
                    {
                        buttons.Add(new Button("remove", "Dezinstalează", 3, delegate { uninstallMode = true; StartUninstall(); }));
                        buttons.Add(new Button("repair", "Repară", 0, StartCheck));
                    }
                    break;
                case Page.Done:
                    openDm = result != null && result.Error == null && result.Browser != null && diagnosis != null && diagnosis.Fine;
                    buttons.Add(new Button("close", "Închide", 0, Finish));
                    MakeParticles();
                    break;
                case Page.Removed:
                    buttons.Add(new Button("close", "Închide", 0, delegate { Close(); }));
                    MakeParticles();
                    break;
            }
        }

        void StartCheck()
        {
            Go(Page.Check);
            rows = new List<Row> {
                new Row("Rețeaua calculatorului", "în așteptare"),
                new Row("Serverul DM, portul " + new Uri(options.Server).Port, "în așteptare"),
                new Row("Certificatul DM", "în așteptare"),
                new Row("Aplicația DM", "în așteptare"),
            };
            busy = true;
            var t = new Thread(delegate ()
            {
                var d = Engine.Check(options.Server, Step);
                Thread.Sleep(250);
                BeginInvoke((MethodInvoker)delegate
                {
                    diagnosis = d;
                    busy = false;
                    if (d.Fine)
                    {
                        buttons.Add(new Button("install", existing.Present ? "Repară acum" : "Instalează", 0, StartInstall));
                    }
                    else
                    {
                        buttons.Add(new Button("copy", "Copiază raportul", 2, CopyReport));
                        buttons.Add(new Button("retry", "Încearcă din nou", 1, StartCheck));
                        buttons.Add(new Button("install", "Instalează oricum", 0, StartInstall));
                    }
                });
            });
            t.IsBackground = true;
            t.Start();
        }

        void StartInstall()
        {
            Go(Page.Install);
            rows = new List<Row> {
                new Row("Certificatul DM", "în așteptare"),
                new Row("Iconița DM pe Desktop", "în așteptare"),
                new Row("Iconița DM în meniul Start", "în așteptare"),
                new Row("DM în lista de aplicații Windows", "în așteptare"),
            };
            busy = true;
            var t = new Thread(delegate ()
            {
                var r = Engine.Install(options.Server, Step);
                var extra = r.Error ?? r.CertificateProblem ?? "Instalat: iconița DM pe Desktop și în Start (" + Engine.BrowserName(r.Browser) + ").";
                Engine.Log(Engine.Report(diagnosis, options.Server, extra));
                Thread.Sleep(700);
                BeginInvoke((MethodInvoker)delegate
                {
                    result = r;
                    busy = false;
                    ExitCode = r.Error != null ? 1 : (r.CertificateOk && diagnosis != null && diagnosis.Fine ? 0 : 2);
                    Go(Page.Done);
                });
            });
            t.IsBackground = true;
            t.Start();
        }

        void StartUninstall()
        {
            Go(Page.Uninstall);
            rows = new List<Row> {
                new Row("Iconițele DM", "în așteptare"),
                new Row("Certificatul DM", "în așteptare"),
                new Row("Lista de aplicații Windows", "în așteptare"),
                new Row("Fișierele DM", "în așteptare"),
            };
            busy = true;
            var t = new Thread(delegate ()
            {
                string warning = null;
                try { warning = Engine.Uninstall(options.KeepCertificate, Step); }
                catch (Exception ex) { warning = "Dezinstalarea s-a oprit: " + ex.Message; }
                Thread.Sleep(700);
                BeginInvoke((MethodInvoker)delegate
                {
                    removeWarning = warning;
                    busy = false;
                    ExitCode = warning == null ? 0 : 2;
                    Go(Page.Removed);
                });
            });
            t.IsBackground = true;
            t.Start();
        }

        // Pasii vin din firul de lucru; fiecare ramane vizibil macar o clipa, ca omul sa vada ce se intampla.
        void Step(int index, Mark state, string detail)
        {
            if (state != Mark.Running) Thread.Sleep(380);
            BeginInvoke((MethodInvoker)delegate
            {
                if (index < 0 || index >= rows.Count) return;
                rows[index].State = state;
                rows[index].Detail = detail;
                rows[index].Since = Now;
            });
        }

        void CopyReport()
        {
            try
            {
                Clipboard.SetText(Engine.Report(diagnosis, options.Server, null));
                toast = "Raportul e copiat. Lipește-l (Ctrl+V) în mesajul către administrator.";
            }
            catch (ExternalException) { toast = "Nu am putut copia raportul; încearcă din nou."; }
            toastAt = Now;
        }

        void Finish()
        {
            if (openDm && result != null) Engine.Open(result.Browser, options.Server);
            Close();
        }

        void MakeParticles()
        {
            particles.Clear();
            var rnd = new Random();
            var colors = new[] { Violet, VioletLight, Green, Amber, Ink, DemoTradeRed };
            for (int i = 0; i < 34; i++)
            {
                particles.Add(new Particle {
                    Angle = (float)(rnd.NextDouble() * Math.PI * 2),
                    Speed = 40 + (float)rnd.NextDouble() * 70,
                    Size = 3 + (float)rnd.NextDouble() * 4,
                    Color = colors[rnd.Next(colors.Length)],
                });
            }
        }

        // ---------- Mouse si tastatura ----------

        void Tick()
        {
            foreach (var b in buttons)
            {
                float target = b.Rect.Contains(mouse) ? 1f : 0f;
                b.Hover += (target - b.Hover) * 0.22f;
            }
            Invalidate();
        }

        PointF Logical(Point p) { return new PointF(p.X / scale, p.Y / scale); }

        bool Interactive { get { return Now - pageStart > 0.25; } }

        protected override void OnMouseMove(MouseEventArgs e)
        {
            base.OnMouseMove(e);
            mouse = Logical(e.Location);
            hoverWindowButton = minRect.Contains(mouse) ? "min" : closeRect.Contains(mouse) ? "close" : null;
            bool hand = buttons.Any(b => b.Rect.Contains(mouse)) || hoverWindowButton != null || (page == Page.Done && checkboxRect.Contains(mouse));
            Cursor = hand ? Cursors.Hand : Cursors.Default;
        }

        protected override void OnMouseLeave(EventArgs e)
        {
            base.OnMouseLeave(e);
            mouse = new PointF(-1, -1);
            hoverWindowButton = null;
        }

        protected override void OnMouseDown(MouseEventArgs e)
        {
            base.OnMouseDown(e);
            if (e.Button != MouseButtons.Left) return;
            var p = Logical(e.Location);
            if (closeRect.Contains(p)) { TryClose(); return; }
            if (minRect.Contains(p)) { WindowState = FormWindowState.Minimized; return; }
            if (page == Page.Done && checkboxRect.Contains(p) && result != null && result.Browser != null) { openDm = !openDm; return; }
            foreach (var b in buttons.ToArray())
            {
                if (b.Rect.Contains(p)) { if (Interactive) b.Click(); return; }
            }
            // Oriunde altundeva fereastra se muta cu mouse-ul.
            Native.ReleaseCapture();
            Native.SendMessage(Handle, 0xA1, (IntPtr)2, IntPtr.Zero);
        }

        protected override void OnKeyDown(KeyEventArgs e)
        {
            base.OnKeyDown(e);
            if (e.KeyCode == Keys.Escape) TryClose();
            else if (e.KeyCode == Keys.Enter && Interactive)
            {
                var primary = buttons.LastOrDefault(b => b.Kind == 0);
                if (primary != null) primary.Click();
            }
            else if (e.KeyCode == Keys.Space && page == Page.Done && result != null && result.Browser != null) openDm = !openDm;
        }

        void TryClose()
        {
            if (busy) return;
            if (page == Page.Done) { Finish(); return; }
            Close();
        }

        protected override void OnFormClosing(FormClosingEventArgs e)
        {
            if (busy && e.CloseReason == CloseReason.UserClosing) e.Cancel = true;
            base.OnFormClosing(e);
        }

        // ---------- Desenul ----------

        protected override void OnPaint(PaintEventArgs e)
        {
            var g = e.Graphics;
            g.SmoothingMode = SmoothingMode.AntiAlias;
            g.PixelOffsetMode = PixelOffsetMode.HighQuality;
            g.TextRenderingHint = TextRenderingHint.ClearTypeGridFit;
            g.CompositingQuality = CompositingQuality.HighQuality;
            g.ScaleTransform(scale, scale);
            g.Clear(Color.White);

            DrawSidebar(g);

            var content = new RectangleF(Side, 0, W - Side, H);
            double t = EaseOut((Now - pageStart) / 0.42);
            var state = g.Save();
            g.SetClip(content);
            g.TranslateTransform((float)((1 - t) * 26), 0);
            DrawPage(g);
            g.Restore(state);
            if (t < 1)
            {
                using (var veil = new SolidBrush(A(Color.White, 1 - t))) g.FillRectangle(veil, content);
            }
            DrawToast(g);
            DrawWindowButtons(g);
        }

        void DrawSidebar(Graphics g)
        {
            double now = Now;
            var side = new RectangleF(0, 0, Side, H);
            using (var b = new SolidBrush(Panel)) g.FillRectangle(b, side);
            var saved = g.Save();
            g.SetClip(side);

            // Doua lumini violet care plutesc incet.
            Glow(g, (float)(Side * 0.55 + Math.Sin(now * 0.45) * 60), (float)(H * 0.30 + Math.Cos(now * 0.33) * 50), 230, A(Violet, 0.42));
            Glow(g, (float)(Side * 0.25 + Math.Cos(now * 0.28) * 50), (float)(H * 0.82 + Math.Sin(now * 0.4) * 30), 200, A(VioletLight, 0.20));

            DrawCircuit(g, now);
            g.Restore(saved);

            DrawLogo(g, 32, 38, 54, now - 0.15);
            double title = EaseOut((now - 0.55) / 0.6);
            using (var b = new SolidBrush(A(Color.White, title)))
                g.DrawString("DM", fBrand, b, 96, 38 + (float)(1 - title) * 8);
            using (var b = new SolidBrush(A(Color.White, title * 0.6)))
                g.DrawString("Instalare pe calculator", fSmall, b, 98, 70 + (float)(1 - title) * 8);

            // Pasii.
            string[] steps = uninstallMode ? new[] { "Bun venit", "Dezinstalare", "Gata" } : new[] { "Bun venit", "Verificare", "Instalare", "Gata" };
            int current = uninstallMode
                ? (page == Page.Uninstall ? 1 : page == Page.Removed ? 2 : 0)
                : (page == Page.Check ? 1 : page == Page.Install ? 2 : page == Page.Done ? 3 : 0);
            float top = 150, gap = 46, cx = 44;
            for (int i = 0; i < steps.Length; i++)
            {
                double appear = EaseOut((now - 0.6 - i * 0.08) / 0.5);
                float y = top + i * gap;
                if (i < steps.Length - 1)
                {
                    using (var pen = new Pen(A(Color.White, 0.14 * appear), 2f)) g.DrawLine(pen, cx, y + 13, cx, y + gap - 13);
                    if (i < current)
                        using (var pen = new Pen(A(VioletLight, appear), 2f)) g.DrawLine(pen, cx, y + 13, cx, y + gap - 13);
                }
                var circle = new RectangleF(cx - 11, y - 11, 22, 22);
                if (i < current || (i == current && i == steps.Length - 1))
                {
                    using (var b = new SolidBrush(A(VioletLight, appear))) g.FillEllipse(b, circle);
                    using (var pen = new Pen(A(Color.White, appear), 2f) { StartCap = LineCap.Round, EndCap = LineCap.Round, LineJoin = LineJoin.Round })
                        g.DrawLines(pen, new[] { new PointF(cx - 4.5f, y + 0.5f), new PointF(cx - 1.2f, y + 3.8f), new PointF(cx + 5f, y - 3.5f) });
                }
                else if (i == current)
                {
                    double pulse = (now * 0.9) % 1.0;
                    float r = 11 + (float)(pulse * 9);
                    using (var pen = new Pen(A(VioletLight, (1 - pulse) * 0.55 * appear), 2f)) g.DrawEllipse(pen, cx - r, y - r, r * 2, r * 2);
                    using (var b = new SolidBrush(A(Color.White, appear))) g.FillEllipse(b, circle);
                    using (var b = new SolidBrush(A(Violet, appear))) g.FillEllipse(b, cx - 4, y - 4, 8, 8);
                }
                else
                {
                    using (var pen = new Pen(A(Color.White, 0.28 * appear), 1.6f)) g.DrawEllipse(pen, circle);
                }
                var color = i == current ? A(Color.White, appear) : i < current ? A(Color.White, 0.75 * appear) : A(Color.White, 0.42 * appear);
                using (var b = new SolidBrush(color))
                    g.DrawString(steps[i], i == current ? fTextBold : fText, b, cx + 24, y - 10 + (float)(1 - appear) * 6);
            }

            // Jos: sigla DemoTrade, autorul si versiunea.
            double foot = EaseOut((now - 0.9) / 0.7);
            if (demotrade.Count > 0)
            {
                var st = g.Save();
                float width = 138, s = width / 249.4f;
                g.TranslateTransform(32, H - 150 + (float)(1 - foot) * 8);
                g.ScaleTransform(s, s);
                foreach (var part in demotrade)
                    using (var b = new SolidBrush(A(part.Key, foot * part.Key.A / 255.0))) g.FillPath(b, part.Value);
                g.Restore(st);
            }
            using (var b = new SolidBrush(A(Color.White, 0.45 * foot))) g.DrawString("Proiect realizat de", fTiny, b, 31, H - 96);
            using (var b = new SolidBrush(A(Color.White, 0.92 * foot))) g.DrawString("Marius Dicusară", fSmallBold, b, 31, H - 80);
            using (var b = new SolidBrush(A(Color.White, 0.45 * foot))) g.DrawString("Versiunea " + Build.Version, fTiny, b, 31, H - 52);
        }

        static void Glow(Graphics g, float x, float y, float r, Color c)
        {
            using (var path = new GraphicsPath())
            {
                path.AddEllipse(x - r, y - r, r * 2, r * 2);
                using (var b = new PathGradientBrush(path))
                {
                    b.CenterColor = c;
                    b.SurroundColors = new[] { Color.FromArgb(0, c) };
                    g.FillPath(b, path);
                }
            }
        }

        // Un circuit discret in coltul de sus, ca pe formele DemoTrade; prin el trec impulsuri violet.
        static readonly PointF[][] Traces = {
            new[] { new PointF(Side, 22), new PointF(Side - 34, 22), new PointF(Side - 50, 38), new PointF(Side - 82, 38) },
            new[] { new PointF(Side, 54), new PointF(Side - 24, 54), new PointF(Side - 42, 72), new PointF(Side - 42, 104) },
            new[] { new PointF(Side, 88), new PointF(Side - 14, 88), new PointF(Side - 14, 122), new PointF(Side - 30, 138) },
            new[] { new PointF(Side, H - 190), new PointF(Side - 20, H - 190), new PointF(Side - 38, H - 172), new PointF(Side - 70, H - 172) },
            new[] { new PointF(Side, H - 160), new PointF(Side - 28, H - 160), new PointF(Side - 28, H - 128) },
        };

        void DrawCircuit(Graphics g, double now)
        {
            using (var pen = new Pen(A(Color.White, 0.09), 1.3f))
            using (var node = new Pen(A(Color.White, 0.16), 1.3f))
            {
                foreach (var tr in Traces)
                {
                    g.DrawLines(pen, tr);
                    var end = tr[tr.Length - 1];
                    g.DrawEllipse(node, end.X - 3, end.Y - 3, 6, 6);
                }
            }
            for (int i = 0; i < Traces.Length; i++)
            {
                double phase = (now * 0.32 + i * 0.37) % 1.8;
                if (phase > 1) continue;
                var p = Along(Traces[i], (float)phase);
                double alpha = Math.Sin(phase * Math.PI);
                Glow(g, p.X, p.Y, 9, A(VioletLight, 0.85 * alpha));
                using (var b = new SolidBrush(A(Color.White, 0.9 * alpha))) g.FillEllipse(b, p.X - 1.6f, p.Y - 1.6f, 3.2f, 3.2f);
            }
        }

        static PointF Along(PointF[] pts, float t)
        {
            float total = 0;
            for (int i = 1; i < pts.Length; i++) total += Dist(pts[i - 1], pts[i]);
            float want = total * t;
            for (int i = 1; i < pts.Length; i++)
            {
                float d = Dist(pts[i - 1], pts[i]);
                if (want <= d)
                {
                    float k = d == 0 ? 0 : want / d;
                    return new PointF(pts[i - 1].X + (pts[i].X - pts[i - 1].X) * k, pts[i - 1].Y + (pts[i].Y - pts[i - 1].Y) * k);
                }
                want -= d;
            }
            return pts[pts.Length - 1];
        }

        static float Dist(PointF a, PointF b) { return (float)Math.Sqrt((a.X - b.X) * (a.X - b.X) + (a.Y - b.Y) * (a.Y - b.Y)); }

        // Semnul DM (frontend/src/components/Logo.jsx): D se umple, cele doua arcade ale lui m se deseneaza.
        void DrawLogo(Graphics g, float x, float y, float size, double t)
        {
            var st = g.Save();
            g.TranslateTransform(x, y);
            g.ScaleTransform(size / 64f, size / 64f);
            double d = EaseBack(t / 0.45);
            if (t > 0)
            {
                var gs = g.Save();
                g.TranslateTransform(22, 32);
                g.ScaleTransform((float)Math.Max(0.01, d), (float)Math.Max(0.01, d));
                g.TranslateTransform(-22, -32);
                using (var path = new GraphicsPath())
                {
                    path.AddLine(6, 14, 13, 14);
                    path.AddArc(-5, 14, 36, 36, 270, 180);
                    path.AddLine(13, 50, 6, 50);
                    path.CloseFigure();
                    using (var b = new SolidBrush(A(Color.White, Clamp(t / 0.3)))) g.FillPath(b, path);
                }
                g.Restore(gs);
            }
            DrawArch(g, 34, Color.White, EaseOut((t - 0.25) / 0.55));
            DrawArch(g, 46, VioletLight, EaseOut((t - 0.5) / 0.55));
            g.Restore(st);
        }

        static void DrawArch(Graphics g, float x0, Color color, double progress)
        {
            if (progress <= 0) return;
            // Urca 28, arcul de raza 6.5 peste coarda de 12 (centrul la 24.5), coboara 28.
            var pts = new List<PointF> { new PointF(x0, 50), new PointF(x0, 22) };
            double start = Math.Atan2(-2.5, -6), sweep = 2 * Math.Asin(6 / 6.5);
            for (int i = 1; i <= 20; i++)
            {
                double a = start + sweep * i / 20.0;
                pts.Add(new PointF((float)(x0 + 6 + 6.5 * Math.Cos(a)), (float)(24.5 + 6.5 * Math.Sin(a))));
            }
            pts.Add(new PointF(x0 + 12, 50));
            float total = 0;
            for (int i = 1; i < pts.Count; i++) total += Dist(pts[i - 1], pts[i]);
            float want = total * (float)Clamp(progress);
            var drawn = new List<PointF> { pts[0] };
            for (int i = 1; i < pts.Count && want > 0; i++)
            {
                float d = Dist(pts[i - 1], pts[i]);
                if (d <= want) { drawn.Add(pts[i]); want -= d; }
                else
                {
                    float k = want / d;
                    drawn.Add(new PointF(pts[i - 1].X + (pts[i].X - pts[i - 1].X) * k, pts[i - 1].Y + (pts[i].Y - pts[i - 1].Y) * k));
                    want = 0;
                }
            }
            if (drawn.Count < 2) return;
            using (var pen = new Pen(color, 7f) { LineJoin = LineJoin.Round, StartCap = LineCap.Flat, EndCap = LineCap.Flat })
                g.DrawLines(pen, drawn.ToArray());
        }

        void DrawWindowButtons(Graphics g)
        {
            minRect = new RectangleF(W - 92, 0, 46, 38);
            closeRect = new RectangleF(W - 46, 0, 46, 38);
            if (hoverWindowButton == "min") using (var b = new SolidBrush(Hex("f1f2f4"))) g.FillRectangle(b, minRect);
            if (hoverWindowButton == "close") using (var b = new SolidBrush(Hex("e81123"))) g.FillRectangle(b, closeRect);
            using (var pen = new Pen(busy ? InkFaint : InkSoft, 1.2f))
                g.DrawLine(pen, minRect.X + 18, 19, minRect.X + 28, 19);
            using (var pen = new Pen(hoverWindowButton == "close" ? Color.White : (busy ? InkFaint : InkSoft), 1.2f))
            {
                g.DrawLine(pen, closeRect.X + 18, 14, closeRect.X + 28, 24);
                g.DrawLine(pen, closeRect.X + 28, 14, closeRect.X + 18, 24);
            }
        }

        // ---------- Continutul paginilor ----------

        const float X0 = Side + 52, CW = W - Side - 104;

        void DrawPage(Graphics g)
        {
            switch (page)
            {
                case Page.Welcome: DrawWelcome(g); break;
                case Page.Existing: DrawExisting(g); break;
                case Page.Check: DrawCheck(g); break;
                case Page.Install: DrawInstall(g); break;
                case Page.Done: DrawDone(g); break;
                case Page.Uninstall: DrawUninstall(g); break;
                case Page.Removed: DrawRemoved(g); break;
            }
            DrawButtons(g);
        }

        float Heading(Graphics g, string kicker, string title, string text)
        {
            float y = 64;
            if (kicker != null)
            {
                using (var b = new SolidBrush(VioletInk)) g.DrawString(kicker.ToUpperInvariant(), fSmallBold, b, X0 - 1, y);
                y += 24;
            }
            using (var b = new SolidBrush(Ink)) g.DrawString(title, fTitle, b, X0 - 2, y);
            y += 44;
            if (text != null) y += Wrapped(g, text, fBig, InkSoft, X0, y, CW) + 22;
            return y;
        }

        float Wrapped(Graphics g, string text, Font font, Color color, float x, float y, float w)
        {
            var size = g.MeasureString(text, font, (int)w);
            using (var b = new SolidBrush(color)) g.DrawString(text, font, b, new RectangleF(x, y, w, size.Height + 4));
            return size.Height;
        }

        float Appear(int i) { return (float)EaseOut((Now - pageStart - 0.12 - i * 0.07) / 0.45); }

        void DrawWelcome(Graphics g)
        {
            float y = Heading(g, "Bun venit", "Instalezi DM pe acest calculator",
                "Durează mai puțin de un minut și nu cere drepturi de administrator. Iată ce se întâmplă:");
            var items = new[] {
                new[] { "net", "Verific legătura cu serverul", "Dacă ceva nu merge, îți spun ce anume și ce să-i ceri administratorului." },
                new[] { "shield", "Pun certificatul DM", "Doar cel verificat. Windows îți cere o dată confirmarea: răspunzi „Da”." },
                new[] { "app", "Pun iconița DM", "Pe Desktop și în meniul Start. DM se deschide într-o fereastră proprie." },
            };
            for (int i = 0; i < items.Length; i++)
            {
                float a = Appear(i);
                float yy = y + (1 - a) * 10;
                var box = new RectangleF(X0, yy, 40, 40);
                using (var b = new SolidBrush(A(VioletSoft, a))) FillRound(g, b, box, 12);
                DrawIcon(g, items[i][0], box, A(VioletInk, a));
                using (var b = new SolidBrush(A(Ink, a))) g.DrawString(items[i][1], fTextBold, b, X0 + 56, yy + 1);
                Wrapped(g, items[i][2], fSmall, A(InkSoft, a), X0 + 56, yy + 21, CW - 56);
                y += 66;
            }
            float p = Appear(4);
            using (var b = new SolidBrush(A(InkSoft, p))) g.DrawString("Server:  " + options.Server.TrimEnd('/'), fSmall, b, X0, y + 6);
        }

        void DrawExisting(Graphics g)
        {
            string text;
            if (uninstallMode)
                text = "Se șterg iconițele DM, certificatul DM și DM din lista de aplicații. Datele tale din DM rămân pe server.";
            else
                text = "DM e deja pe acest calculator" + (existing.When != "" ? " (din " + existing.When + ")" : "") +
                       ". „Repară” verifică legătura și pune din nou certificatul și iconițele; „Dezinstalează” le șterge.";
            float y = Heading(g, uninstallMode ? "Dezinstalare" : "Deja instalat", uninstallMode ? "Dezinstalezi DM?" : "DM e deja instalat", text);
            float a = Appear(0);
            var card = new RectangleF(X0, y + (1 - a) * 10, CW, 92);
            using (var b = new SolidBrush(A(Desk, a))) FillRound(g, b, card, 18);
            DrawLogoBadge(g, card.X + 20, card.Y + 22, 48, a);
            using (var b = new SolidBrush(A(Ink, a))) g.DrawString("DM", fTextBold, b, card.X + 84, card.Y + 22);
            string where = existing.Server != "" ? existing.Server.TrimEnd('/') : options.Server.TrimEnd('/');
            using (var b = new SolidBrush(A(InkSoft, a)))
            {
                g.DrawString(where, fSmall, b, card.X + 84, card.Y + 44);
                g.DrawString(Engine.CertificatePresent ? "Certificatul DM e instalat" : "Certificatul DM lipsește", fSmall, b, card.X + 84, card.Y + 62);
            }
        }

        void DrawLogoBadge(Graphics g, float x, float y, float size, float a)
        {
            using (var b = new SolidBrush(A(Panel, a))) FillRound(g, b, new RectangleF(x, y, size, size), size * 0.25f);
            var st = g.Save();
            g.TranslateTransform(x + size * 0.1f, y + size * 0.1f);
            g.ScaleTransform(0.8f, 0.8f);
            DrawLogo(g, 0, 0, size, 5);
            g.Restore(st);
        }

        void DrawCheck(Graphics g)
        {
            var uri = new Uri(options.Server);
            float y = Heading(g, "Verificare", "Verific legătura cu serverul", uri.Host + "  ·  portul " + uri.Port);
            y = DrawRows(g, y - 8, 46);
            if (diagnosis == null) return;
            float a = (float)EaseOut((Now - pageStart - 0.1) / 0.5);
            if (diagnosis.Fine)
            {
                var card = new RectangleF(X0, y + 6, CW, 50);
                using (var b = new SolidBrush(GreenSoft)) FillRound(g, b, card, 14);
                using (var b = new SolidBrush(Green)) g.DrawString("Totul e în regulă: DM se poate deschide de pe acest calculator.", fSmallBold, b, card.X + 18, card.Y + 16);
            }
            else
            {
                var measure = g.MeasureString(diagnosis.Problem, fSmall, (int)(CW - 36));
                var card = new RectangleF(X0, y + 6, CW, measure.Height + 50);
                using (var b = new SolidBrush(WarnSoft)) FillRound(g, b, card, 14);
                using (var pen = new Pen(WarnLine, 1f)) DrawRound(g, pen, card, 14);
                using (var b = new SolidBrush(WarnInk)) g.DrawString(diagnosis.ProblemTitle, fTextBold, b, card.X + 18, card.Y + 13);
                Wrapped(g, diagnosis.Problem, fSmall, Hex("4a3a20"), card.X + 18, card.Y + 36, CW - 36);
            }
        }

        void DrawInstall(Graphics g)
        {
            float y = Heading(g, "Instalare", existing.Present ? "Repar DM" : "Instalez DM", "Câteva secunde. Dacă Windows te întreabă de certificat, răspunde „Da”.");
            int done = rows.Count(r => r.State != Mark.Pending && r.State != Mark.Running);
            DrawProgress(g, y - 8, done / (float)rows.Count);
            DrawRows(g, y + 14, 54);
        }

        void DrawUninstall(Graphics g)
        {
            float y = Heading(g, "Dezinstalare", "Dezinstalez DM", "Dacă Windows te întreabă de certificat, răspunde „Da”.");
            int done = rows.Count(r => r.State != Mark.Pending && r.State != Mark.Running);
            DrawProgress(g, y - 8, done / (float)rows.Count);
            DrawRows(g, y + 14, 54);
        }

        float shownProgress;

        void DrawProgress(Graphics g, float y, float value)
        {
            shownProgress += (value - shownProgress) * 0.12f;
            var track = new RectangleF(X0, y, CW, 6);
            using (var b = new SolidBrush(Hex("eef0f2"))) FillRound(g, b, track, 3);
            if (shownProgress > 0.005f)
            {
                var fill = new RectangleF(X0, y, Math.Max(6, CW * shownProgress), 6);
                using (var b = new LinearGradientBrush(new RectangleF(X0 - 1, y, CW + 2, 6), Violet, VioletLight, LinearGradientMode.Horizontal)) FillRound(g, b, fill, 3);
                // O lumina care trece peste bara.
                float sheen = (float)((Now * 0.7) % 1.4 - 0.2) * CW;
                var st = g.Save();
                using (var clip = RoundPath(fill, 3)) g.SetClip(clip, CombineMode.Intersect);
                using (var b = new LinearGradientBrush(new RectangleF(X0 + sheen - 40, y, 80, 6), Color.FromArgb(0, 255, 255, 255), Color.FromArgb(150, 255, 255, 255), LinearGradientMode.Horizontal))
                {
                    var blend = new ColorBlend { Colors = new[] { Color.FromArgb(0, 255, 255, 255), Color.FromArgb(150, 255, 255, 255), Color.FromArgb(0, 255, 255, 255) }, Positions = new[] { 0f, 0.5f, 1f } };
                    b.InterpolationColors = blend;
                    g.FillRectangle(b, X0 + sheen - 40, y, 80, 6);
                }
                g.Restore(st);
            }
        }

        float DrawRows(Graphics g, float y, float step)
        {
            for (int i = 0; i < rows.Count; i++)
            {
                var row = rows[i];
                float a = Appear(i);
                float yy = y + (1 - a) * 10;
                DrawMark(g, row, X0 + 13, yy + 14, a);
                var titleColor = row.State == Mark.Pending || row.State == Mark.Skip ? A(InkFaint, a) : A(Ink, a);
                using (var b = new SolidBrush(titleColor)) g.DrawString(row.Title, fTextBold, b, X0 + 38, yy + 2);
                var detailColor = row.State == Mark.Fail ? Red : row.State == Mark.Warn ? WarnInk : row.State == Mark.Running ? VioletInk : InkSoft;
                using (var b = new SolidBrush(A(detailColor, a))) g.DrawString(row.Detail, fSmall, b, new RectangleF(X0 + 38, yy + 23, CW - 38, 18), new StringFormat { Trimming = StringTrimming.EllipsisCharacter, FormatFlags = StringFormatFlags.NoWrap });
                y += step;
            }
            return y;
        }

        void DrawMark(Graphics g, Row row, float cx, float cy, float a)
        {
            double since = Now - row.Since;
            switch (row.State)
            {
                case Mark.Pending:
                case Mark.Skip:
                    using (var pen = new Pen(A(Line, a), 2f)) g.DrawEllipse(pen, cx - 11, cy - 11, 22, 22);
                    if (row.State == Mark.Skip) using (var pen = new Pen(A(InkFaint, a), 2f)) g.DrawLine(pen, cx - 4, cy, cx + 4, cy);
                    break;
                case Mark.Running:
                    using (var pen = new Pen(A(VioletSoft, a), 2.6f)) g.DrawEllipse(pen, cx - 11, cy - 11, 22, 22);
                    {
                        float angle = (float)(Now * 400 % 360);
                        float sweep = (float)(90 + 70 * Math.Sin(Now * 4));
                        using (var pen = new Pen(A(Violet, a), 2.6f) { StartCap = LineCap.Round, EndCap = LineCap.Round })
                            g.DrawArc(pen, cx - 11, cy - 11, 22, 22, angle, sweep);
                    }
                    break;
                default:
                    {
                        float s = (float)EaseBack(since / 0.38);
                        var color = row.State == Mark.Ok ? Green : row.State == Mark.Warn ? Amber : Red;
                        float r = 12 * Math.Max(0.01f, s);
                        using (var b = new SolidBrush(A(color, a))) g.FillEllipse(b, cx - r, cy - r, r * 2, r * 2);
                        double draw = EaseOut((since - 0.12) / 0.3);
                        if (draw <= 0) break;
                        using (var pen = new Pen(A(Color.White, a), 2.2f) { StartCap = LineCap.Round, EndCap = LineCap.Round, LineJoin = LineJoin.Round })
                        {
                            if (row.State == Mark.Ok) DrawPartial(g, pen, new[] { new PointF(cx - 5, cy + 0.5f), new PointF(cx - 1.5f, cy + 4), new PointF(cx + 5.5f, cy - 4) }, draw);
                            else if (row.State == Mark.Fail)
                            {
                                DrawPartial(g, pen, new[] { new PointF(cx - 4.5f, cy - 4.5f), new PointF(cx + 4.5f, cy + 4.5f) }, Clamp(draw * 2));
                                DrawPartial(g, pen, new[] { new PointF(cx + 4.5f, cy - 4.5f), new PointF(cx - 4.5f, cy + 4.5f) }, Clamp(draw * 2 - 1));
                            }
                            else
                            {
                                DrawPartial(g, pen, new[] { new PointF(cx, cy - 5.5f), new PointF(cx, cy + 1.5f) }, draw);
                                if (draw > 0.8) using (var b = new SolidBrush(A(Color.White, a))) g.FillEllipse(b, cx - 1.4f, cy + 3.6f, 2.8f, 2.8f);
                            }
                        }
                    }
                    break;
            }
        }

        static void DrawPartial(Graphics g, Pen pen, PointF[] pts, double t)
        {
            if (t <= 0) return;
            float total = 0;
            for (int i = 1; i < pts.Length; i++) total += Dist(pts[i - 1], pts[i]);
            float want = total * (float)Clamp(t);
            var drawn = new List<PointF> { pts[0] };
            for (int i = 1; i < pts.Length && want > 0; i++)
            {
                float d = Dist(pts[i - 1], pts[i]);
                if (d <= want) { drawn.Add(pts[i]); want -= d; }
                else { float k = want / d; drawn.Add(new PointF(pts[i - 1].X + (pts[i].X - pts[i - 1].X) * k, pts[i - 1].Y + (pts[i].Y - pts[i - 1].Y) * k)); want = 0; }
            }
            if (drawn.Count > 1) g.DrawLines(pen, drawn.ToArray());
        }

        void DrawBigCheck(Graphics g, float cx, float cy, Color color, bool warn)
        {
            double t = Now - pageStart;
            // Particule care pornesc din cerc si se sting.
            double pt = Clamp((t - 0.35) / 1.3);
            if (pt > 0 && pt < 1)
            {
                foreach (var p in particles)
                {
                    float dist = (float)(EaseOut(pt) * p.Speed) + 30;
                    float px = cx + (float)Math.Cos(p.Angle) * dist, py = cy + (float)Math.Sin(p.Angle) * dist + (float)(pt * pt * 30);
                    float size = p.Size * (float)(1 - pt * 0.6);
                    using (var b = new SolidBrush(A(p.Color, (1 - pt) * 0.9))) g.FillEllipse(b, px - size / 2, py - size / 2, size, size);
                }
            }
            float s = (float)EaseBack((t - 0.1) / 0.5);
            float r = 40 * Math.Max(0.01f, s);
            using (var b = new SolidBrush(A(color, 0.12))) g.FillEllipse(b, cx - r - 10, cy - r - 10, (r + 10) * 2, (r + 10) * 2);
            using (var b = new SolidBrush(color)) g.FillEllipse(b, cx - r, cy - r, r * 2, r * 2);
            double draw = EaseOut((t - 0.4) / 0.45);
            using (var pen = new Pen(Color.White, 5f) { StartCap = LineCap.Round, EndCap = LineCap.Round, LineJoin = LineJoin.Round })
            {
                if (warn)
                {
                    DrawPartial(g, pen, new[] { new PointF(cx, cy - 16), new PointF(cx, cy + 4) }, draw);
                    if (draw > 0.9) using (var b = new SolidBrush(Color.White)) g.FillEllipse(b, cx - 3.2f, cy + 10, 6.4f, 6.4f);
                }
                else DrawPartial(g, pen, new[] { new PointF(cx - 16, cy + 1), new PointF(cx - 5, cy + 12), new PointF(cx + 17, cy - 11) }, draw);
            }
        }

        void DrawDone(Graphics g)
        {
            bool failed = result == null || result.Error != null;
            var notes = new List<string>();
            if (result != null && result.CertificateProblem != null) notes.Add(result.CertificateProblem);
            if (!failed && diagnosis != null && !diagnosis.Fine) notes.Add(diagnosis.ProblemTitle + ". Iconițele sunt puse și vor merge când legătura cu serverul e reparată.");
            bool warn = failed || notes.Count > 0;
            DrawBigCheck(g, X0 + 44, 118, failed ? Red : warn ? Amber : Green, warn);

            float y = 186;
            string title = failed ? "Instalarea nu s-a terminat" : warn ? "DM e instalat, cu o observație" : "DM e gata";
            using (var b = new SolidBrush(Ink)) g.DrawString(title, fTitle, b, X0 - 2, y);
            y += 46;
            string text = failed ? result.Error
                : "Iconița DM e pe Desktop și în meniul Start. Se deschide cu " + Engine.BrowserName(result.Browser) + ", într-o fereastră proprie, la " + options.Server.TrimEnd('/') + ".";
            y += Wrapped(g, text, fBig, InkSoft, X0, y, CW) + 16;
            foreach (var note in notes)
            {
                var m = g.MeasureString(note, fSmall, (int)(CW - 32));
                var card = new RectangleF(X0, y, CW, m.Height + 22);
                using (var b = new SolidBrush(WarnSoft)) FillRound(g, b, card, 12);
                Wrapped(g, note, fSmall, Hex("4a3a20"), X0 + 16, y + 11, CW - 32);
                y += card.Height + 10;
            }
            if (!failed && result.Browser != null)
            {
                checkboxRect = new RectangleF(X0, H - 96, 200, 26);
                var box = new RectangleF(X0, H - 92, 20, 20);
                using (var b = new SolidBrush(openDm ? Violet : Color.White)) FillRound(g, b, box, 6);
                if (!openDm) using (var pen = new Pen(Hex("c9ccd2"), 1.5f)) DrawRound(g, pen, box, 6);
                else using (var pen = new Pen(Color.White, 2f) { StartCap = LineCap.Round, EndCap = LineCap.Round, LineJoin = LineJoin.Round })
                    g.DrawLines(pen, new[] { new PointF(box.X + 5, box.Y + 10.5f), new PointF(box.X + 8.5f, box.Y + 14), new PointF(box.X + 15, box.Y + 6.5f) });
                using (var b = new SolidBrush(Ink)) g.DrawString("Deschide DM acum", fText, b, X0 + 30, H - 93);
            }
            else checkboxRect = RectangleF.Empty;
        }

        void DrawRemoved(Graphics g)
        {
            bool warn = removeWarning != null;
            DrawBigCheck(g, X0 + 44, 118, warn ? Amber : Green, warn);
            float y = 186;
            using (var b = new SolidBrush(Ink)) g.DrawString(warn ? "DM e dezinstalat, cu o observație" : "DM a fost dezinstalat", fTitle, b, X0 - 2, y);
            y += 46;
            string what = options.KeepCertificate ? "Iconițele și DM din lista de aplicații au fost șterse; certificatul DM a rămas, la cerere."
                : "Iconițele, certificatul și DM din lista de aplicații au fost șterse de pe acest calculator.";
            y += Wrapped(g, what + " Datele din DM sunt neatinse, pe server.", fBig, InkSoft, X0, y, CW) + 16;
            if (warn)
            {
                var m = g.MeasureString(removeWarning, fSmall, (int)(CW - 32));
                var card = new RectangleF(X0, y, CW, m.Height + 22);
                using (var b = new SolidBrush(WarnSoft)) FillRound(g, b, card, 12);
                Wrapped(g, removeWarning, fSmall, Hex("4a3a20"), X0 + 16, y + 11, CW - 32);
            }
        }

        void DrawButtons(Graphics g)
        {
            float right = W - 52, bottom = H - 44, height = 42;
            float a = (float)EaseOut((Now - pageStart - 0.2) / 0.4);
            for (int i = buttons.Count - 1; i >= 0; i--)
            {
                var b = buttons[i];
                if (b.Kind == 2)
                {
                    var size = g.MeasureString(b.Text, fButton);
                    b.Rect = new RectangleF(X0 - 2, bottom - height, size.Width + 4, height);
                    var color = Mix(VioletInk, Violet, b.Hover);
                    using (var br = new SolidBrush(A(color, a))) g.DrawString(b.Text, fButton, br, b.Rect.X, b.Rect.Y + 11);
                    using (var pen = new Pen(A(color, a * (0.3 + 0.7 * b.Hover)), 1.3f)) g.DrawLine(pen, b.Rect.X + 2, b.Rect.Y + 31, b.Rect.X + size.Width - 2, b.Rect.Y + 31);
                    continue;
                }
                var text = g.MeasureString(b.Text, fButton);
                float width = text.Width + 44;
                var rect = new RectangleF(right - width, bottom - height - b.Hover * 1.5f, width, height);
                b.Rect = rect;
                right -= width + 10;
                if (b.Kind == 0)
                {
                    using (var shadow = new SolidBrush(A(Violet, 0.22 * b.Hover * a))) FillRound(g, shadow, new RectangleF(rect.X + 2, rect.Y + 5, rect.Width - 4, rect.Height), height / 2);
                    using (var br = new SolidBrush(A(Mix(Ink, Violet, b.Hover), a))) FillRound(g, br, rect, height / 2);
                    using (var br = new SolidBrush(A(Color.White, a))) DrawCentered(g, b.Text, fButton, br, rect);
                }
                else
                {
                    using (var br = new SolidBrush(A(Mix(Color.White, Hex("f1f2f4"), b.Hover), a))) FillRound(g, br, rect, height / 2);
                    using (var pen = new Pen(A(Line, a), 1.2f)) DrawRound(g, pen, rect, height / 2);
                    using (var br = new SolidBrush(A(b.Kind == 3 ? Red : Ink, a))) DrawCentered(g, b.Text, fButton, br, rect);
                }
            }
        }

        void DrawToast(Graphics g)
        {
            double t = Now - toastAt;
            if (toast == null || t > 3.2) return;
            double a = Math.Min(EaseOut(t / 0.25), EaseOut((3.2 - t) / 0.4));
            var size = g.MeasureString(toast, fSmall);
            var rect = new RectangleF(Side + (W - Side - size.Width - 36) / 2, 20 - (float)(1 - a) * 10, size.Width + 36, 38);
            using (var b = new SolidBrush(A(Ink, 0.94 * a))) FillRound(g, b, rect, 19);
            using (var b = new SolidBrush(A(Color.White, a))) DrawCentered(g, toast, fSmall, b, rect);
        }

        static void DrawCentered(Graphics g, string text, Font font, Brush brush, RectangleF rect)
        {
            using (var sf = new StringFormat { Alignment = StringAlignment.Center, LineAlignment = StringAlignment.Center })
                g.DrawString(text, font, brush, rect, sf);
        }

        void DrawIcon(Graphics g, string kind, RectangleF box, Color color)
        {
            float cx = box.X + box.Width / 2, cy = box.Y + box.Height / 2;
            using (var pen = new Pen(color, 1.8f) { StartCap = LineCap.Round, EndCap = LineCap.Round, LineJoin = LineJoin.Round })
            using (var b = new SolidBrush(color))
            {
                if (kind == "net")
                {
                    var p1 = new PointF(cx - 7, cy + 6); var p2 = new PointF(cx + 7, cy + 6); var p3 = new PointF(cx, cy - 7);
                    g.DrawLine(pen, p1, p2); g.DrawLine(pen, p1, p3); g.DrawLine(pen, p2, p3);
                    foreach (var p in new[] { p1, p2, p3 }) g.FillEllipse(b, p.X - 3, p.Y - 3, 6, 6);
                }
                else if (kind == "shield")
                {
                    using (var path = new GraphicsPath())
                    {
                        path.AddLines(new[] { new PointF(cx, cy - 9), new PointF(cx + 7.5f, cy - 6), new PointF(cx + 7.5f, cy), new PointF(cx, cy + 9.5f), new PointF(cx - 7.5f, cy), new PointF(cx - 7.5f, cy - 6) });
                        path.CloseFigure();
                        g.DrawPath(pen, path);
                    }
                    g.DrawLines(pen, new[] { new PointF(cx - 3.2f, cy - 0.5f), new PointF(cx - 0.8f, cy + 2), new PointF(cx + 3.5f, cy - 2.8f) });
                }
                else
                {
                    DrawRound(g, pen, new RectangleF(cx - 9, cy - 7.5f, 18, 12.5f), 2.5f);
                    g.DrawLine(pen, cx - 4, cy + 9, cx + 4, cy + 9);
                    g.DrawLine(pen, cx, cy + 5, cx, cy + 9);
                }
            }
        }

        static GraphicsPath RoundPath(RectangleF r, float radius)
        {
            var path = new GraphicsPath();
            float d = Math.Min(radius * 2, Math.Min(r.Width, r.Height));
            if (d <= 0.5f) { path.AddRectangle(r); return path; }
            path.AddArc(r.X, r.Y, d, d, 180, 90);
            path.AddArc(r.Right - d, r.Y, d, d, 270, 90);
            path.AddArc(r.Right - d, r.Bottom - d, d, d, 0, 90);
            path.AddArc(r.X, r.Bottom - d, d, d, 90, 90);
            path.CloseFigure();
            return path;
        }

        static void FillRound(Graphics g, Brush b, RectangleF r, float radius) { using (var p = RoundPath(r, radius)) g.FillPath(b, p); }
        static void DrawRound(Graphics g, Pen pen, RectangleF r, float radius) { using (var p = RoundPath(r, radius)) g.DrawPath(pen, p); }
    }
}
