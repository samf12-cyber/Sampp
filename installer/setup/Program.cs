using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Net.Http;
using System.Reflection;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Win32;
using System.Runtime.InteropServices;

namespace SamPlusPlusSetup;

static class Program
{
    public const string Version = "1.5.4";
    public static string Dest => Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "SamPlusPlus");

    [STAThread]
    static void Main(string[] args)
    {
        bool silent = Array.Exists(args, a => a.Equals("/S", StringComparison.OrdinalIgnoreCase));
        bool uninstall = Array.Exists(args, a => a.Equals("/uninstall", StringComparison.OrdinalIgnoreCase));
        if (uninstall)
        {
            if (silent) { Uninstall(null); return; }
            if (MessageBox.Show("Remove Sam++ from this computer?\nSam++ حذف شود؟",
                    "Sam++ Setup", MessageBoxButtons.YesNo, MessageBoxIcon.Question) == DialogResult.Yes)
            {
                Uninstall(null);
                MessageBox.Show("Sam++ removed. / حذف شد.", "Sam++ Setup");
            }
            return;
        }
        if (silent)
        {
            InstallAsync(null, null).GetAwaiter().GetResult();
            return;
        }
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        Application.Run(new SetupForm());
    }

    public static async Task InstallAsync(Action<string> log, Action<int> progress)
    {
        void Log(string s) => log?.Invoke(s);
        void Prog(int p) => progress?.Invoke(p);
        Directory.CreateDirectory(Dest);
        Log($"Installing Sam++ {Version} to {Dest}");
        Prog(5);

        // 1) Extract embedded payload
        Log("Extracting Sam++ files...");
        using (var stream = Assembly.GetExecutingAssembly()
                   .GetManifestResourceStream("payload.zip")
               ?? throw new InvalidOperationException("payload.zip missing from installer"))
        using (var zip = new ZipArchive(stream))
        {
            foreach (var entry in zip.Entries)
            {
                string target = Path.Combine(Dest, entry.FullName.Replace('/', Path.DirectorySeparatorChar));
                Directory.CreateDirectory(Path.GetDirectoryName(target)!);
                if (entry.Name.Length > 0) entry.ExtractToFile(target, true);
            }
        }
        Prog(30);

        // 2) Python embeddable
        string pythonExe = Path.Combine(Dest, "python", "python.exe");
        if (!File.Exists(pythonExe))
        {
            Log("Downloading Python (embeddable)...");
            string tmp = Path.Combine(Path.GetTempPath(), "sampp-python.zip");
            await DownloadAsync(
                "https://www.python.org/ftp/python/3.12.8/python-3.12.8-embed-amd64.zip", tmp, Prog, 30, 45);
            ZipFile.ExtractToDirectory(tmp, Path.Combine(Dest, "python"), true);
        }
        Prog(45);

        // 3) llvm-mingw toolchain
        string gcc = Path.Combine(Dest, "toolchain", "bin", "x86_64-w64-mingw32-gcc.exe");
        if (!File.Exists(gcc))
        {
            Log("Downloading Windows toolchain (llvm-mingw)...");
            string tmp = Path.Combine(Path.GetTempPath(), "sampp-llvm-mingw.zip");
            await DownloadAsync(
                "https://github.com/mstorsjo/llvm-mingw/releases/download/20251216/llvm-mingw-20251216-ucrt-x86_64.zip",
                tmp, Prog, 45, 75);
            string extractDir = Path.Combine(Path.GetTempPath(), "sampp-llvm-mingw");
            if (Directory.Exists(extractDir)) Directory.Delete(extractDir, true);
            ZipFile.ExtractToDirectory(tmp, extractDir, true);
            string src = Directory.GetDirectories(extractDir)[0];
            CopyDir(src, Path.Combine(Dest, "toolchain"));
        }
        Prog(80);

        // 4) sampp.cmd + PATH
        File.WriteAllText(Path.Combine(Dest, "sampp.cmd"),
            "@echo off\r\n" +
            $"set SAMPP_CC={gcc}\r\n" +
            $"\"{pythonExe}\" \"{Path.Combine(Dest, "sampp.py")}\" %*\r\n");
        string userPath = Environment.GetEnvironmentVariable("Path", EnvironmentVariableTarget.User) ?? "";
        if (!userPath.Contains(Dest))
            Environment.SetEnvironmentVariable("Path", userPath.TrimEnd(';') + ";" + Dest,
                EnvironmentVariableTarget.User);
        Log("Added sampp command to PATH.");
        Prog(88);

        // 5) Shortcuts: Desktop + Start Menu
        string studio = Path.Combine(Dest, "Seditor.exe");
        MakeShortcut(Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.Desktop), "Seditor.lnk"), studio);
        string startMenu = Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.StartMenu), "Programs");
        Directory.CreateDirectory(startMenu);
        MakeShortcut(Path.Combine(startMenu, "Seditor.lnk"), studio);
        Log("Created Desktop and Start Menu shortcuts.");
        Prog(93);

        // 6) Uninstaller + registry entry (per-user, no admin)
        string uninstaller = Path.Combine(Dest, "SamPlusPlusUninstall.exe");
        try { File.Copy(Environment.ProcessPath!, uninstaller, true); } catch { /* already there */ }
        using (var key = Registry.CurrentUser.CreateSubKey(
                   @"Software\Microsoft\Windows\CurrentVersion\Uninstall\SamPlusPlus"))
        {
            key.SetValue("DisplayName", "Sam++");
            key.SetValue("DisplayVersion", Version);
            key.SetValue("Publisher", "Sam");
            key.SetValue("InstallLocation", Dest);
            key.SetValue("UninstallString", $"\"{uninstaller}\" /uninstall");
            key.SetValue("NoModify", 1);
            key.SetValue("NoRepair", 1);
        }

        // 6b) .spp file association (HKCU, no admin): S++ icon + open with Seditor.
        // DefaultIcon must be an UNQUOTED "path,0" value; a quoted path makes
        // Explorer silently fall back to a blank/default icon (the 1.5.3 bug:
        // Seditor icon showed, .spp files did not).
        try
        {
            string payloadIcon = Path.Combine(Dest, "icons", "spp-file.ico");
            string fileIcon = Path.Combine(Dest, "spp-file.ico");
            if (File.Exists(payloadIcon)) File.Copy(payloadIcon, fileIcon, true);
            using (var k = Registry.CurrentUser.CreateSubKey(@"Software\Classes\.spp"))
            {
                k.SetValue("", "SamPlusPlus.Source");
                using var ow = k.CreateSubKey("OpenWithProgids");
                ow.SetValue("SamPlusPlus.Source", "");
            }
            using (var k = Registry.CurrentUser.CreateSubKey(@"Software\Classes\SamPlusPlus.Source"))
            {
                k.SetValue("", "Sam++ Source File (S++)");
                k.SetValue("FriendlyTypeName", "Sam++ Source File (S++)");
                using var iconKey = k.CreateSubKey("DefaultIcon");
                iconKey.SetValue("", fileIcon + ",0");
                using var shellKey = k.CreateSubKey(@"shell\open");
                shellKey.SetValue("", "Open with Seditor");
                using var cmdKey = k.CreateSubKey(@"shell\open\command");
                cmdKey.SetValue("", $"\"{studio}\" \"%1\"");
            }
            // Drop the old 1.5.3 ProgID so Explorer cannot keep its stale icon.
            try { Registry.CurrentUser.DeleteSubKeyTree(@"Software\Classes\SamPlusPlus.Source", false);
            Registry.CurrentUser.DeleteSubKeyTree(@"Software\Classes\SamPlusPlus.SourceFile", false); } catch { }
            NotifyShellAssocChanged();
            Log("Registered .spp files with the S++ icon to open in Seditor.");
        }
        catch { Log("Could not register .spp file association."); }

        // 7) VS Code extension if code CLI exists
        string vsix = Path.Combine(Dest, "sampp-vscode.vsix");
        if (File.Exists(vsix))
        {
            try
            {
                Log("Installing VS Code extension...");
                var psi = new ProcessStartInfo("cmd.exe",
                    $"/c code --install-extension \"{vsix}\" --force")
                { UseShellExecute = false, CreateNoWindow = true };
                using var p = Process.Start(psi);
                p?.WaitForExit(60000);
            }
            catch { Log("VS Code CLI not found; install sampp-vscode.vsix manually."); }
        }
        Prog(100);
        Log("Sam++ installed. Open Seditor from the Desktop, or run: sampp --version");
    }

    [DllImport("shell32.dll")]
    static extern void SHChangeNotify(int wEventId, uint uFlags, IntPtr dwItem1, IntPtr dwItem2);

    static void NotifyShellAssocChanged()
    {
        try { SHChangeNotify(0x08000000 /*SHCNE_ASSOCCHANGED*/, 0x1000 /*SHCNF_IDLIST*/, IntPtr.Zero, IntPtr.Zero); }
        catch { }
        try
        {
            var psi = new ProcessStartInfo("ie4uinit.exe", "-show")
            { UseShellExecute = false, CreateNoWindow = true };
            Process.Start(psi)?.WaitForExit(5000);
        }
        catch { }
    }

    static async Task DownloadAsync(string url, string path, Action<int> prog, int from, int to)
    {
        using var http = new HttpClient { Timeout = TimeSpan.FromMinutes(30) };
        using var resp = await http.GetAsync(url, HttpCompletionOption.ResponseHeadersRead);
        resp.EnsureSuccessStatusCode();
        long total = resp.Content.Headers.ContentLength ?? 0;
        using var input = await resp.Content.ReadAsStreamAsync();
        using var output = File.Create(path);
        var buffer = new byte[81920];
        long done = 0; int read;
        while ((read = await input.ReadAsync(buffer)) > 0)
        {
            await output.WriteAsync(buffer.AsMemory(0, read));
            done += read;
            if (total > 0) prog(from + (int)((to - from) * done / total));
        }
    }

    static void CopyDir(string src, string dst)
    {
        Directory.CreateDirectory(dst);
        foreach (var f in Directory.GetFiles(src))
            File.Copy(f, Path.Combine(dst, Path.GetFileName(f)), true);
        foreach (var d in Directory.GetDirectories(src))
            CopyDir(d, Path.Combine(dst, Path.GetFileName(d)));
    }

    static void MakeShortcut(string linkPath, string target)
    {
        try
        {
            var shellType = Type.GetTypeFromProgID("WScript.Shell")!;
            dynamic shell = Activator.CreateInstance(shellType)!;
            dynamic link = shell.CreateShortcut(linkPath);
            link.TargetPath = target;
            link.WorkingDirectory = Path.GetDirectoryName(target);
            link.Save();
        }
        catch { /* shortcut is best-effort */ }
    }

    public static void Uninstall(Action<string> log)
    {
        string userPath = Environment.GetEnvironmentVariable("Path", EnvironmentVariableTarget.User) ?? "";
        var parts = userPath.Split(';', StringSplitOptions.RemoveEmptyEntries);
        var kept = Array.FindAll(parts, p => !p.Equals(Dest, StringComparison.OrdinalIgnoreCase));
        Environment.SetEnvironmentVariable("Path", string.Join(";", kept),
            EnvironmentVariableTarget.User);
        foreach (var link in new[]
        {
            Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Desktop), "Seditor.lnk"),
            Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Desktop), "Sam++ Studio.lnk"),
            Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.StartMenu),
                "Programs", "Seditor.lnk"),
            Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.StartMenu),
                "Programs", "Sam++ Studio.lnk")
        })
        {
            try { File.Delete(link); } catch { }
        }
        try
        {
            Registry.CurrentUser.DeleteSubKeyTree(
                @"Software\Microsoft\Windows\CurrentVersion\Uninstall\SamPlusPlus", false);
            Registry.CurrentUser.DeleteSubKeyTree(@"Software\Classes\SamPlusPlus.Source", false);
            Registry.CurrentUser.DeleteSubKeyTree(@"Software\Classes\SamPlusPlus.SourceFile", false);
            using var ext = Registry.CurrentUser.OpenSubKey(@"Software\Classes\.spp", true);
            if (ext?.GetValue("") as string is "SamPlusPlus.Source" or "SamPlusPlus.SourceFile")
                Registry.CurrentUser.DeleteSubKeyTree(@"Software\Classes\.spp", false);
        }
        catch { }
        NotifyShellAssocChanged();
        // Delete install dir last (uninstaller lives inside it: schedule via cmd)
        try
        {
            var psi = new ProcessStartInfo("cmd.exe",
                $"/c timeout /t 2 >nul & rmdir /s /q \"{Dest}\"")
            { UseShellExecute = false, CreateNoWindow = true };
            Process.Start(psi);
        }
        catch { }
        log?.Invoke("Sam++ removed.");
    }
}

class SetupForm : Form
{
    readonly Button installBtn = new() { Text = "Install / نصب", Width = 160, Height = 40 };
    readonly ProgressBar bar = new() { Width = 520, Height = 22, Minimum = 0, Maximum = 100 };
    readonly TextBox logBox = new()
    {
        Multiline = true, ReadOnly = true, Width = 520, Height = 180,
        ScrollBars = ScrollBars.Vertical, Font = new Font("Consolas", 9)
    };

    public SetupForm()
    {
        Text = $"Sam++ Setup {Program.Version}";
        Width = 580; Height = 420;
        StartPosition = FormStartPosition.CenterScreen;
        var title = new Label
        {
            Text = $"Sam++ {Program.Version}\nSam's compiled programming language\n" +
                   $"Installs to {Program.Dest} (no admin needed)",
            AutoSize = true, Font = new Font("Segoe UI", 11)
        };
        title.Location = new Point(20, 15);
        logBox.Location = new Point(20, 95);
        bar.Location = new Point(20, 290);
        installBtn.Location = new Point(20, 330);
        Controls.AddRange(new Control[] { title, logBox, bar, installBtn });
        installBtn.Click += async (_, _) =>
        {
            installBtn.Enabled = false;
            try
            {
                await Program.InstallAsync(
                    s => BeginInvoke(() => logBox.AppendText(s + Environment.NewLine)),
                    p => BeginInvoke(() => bar.Value = Math.Clamp(p, 0, 100)));
                MessageBox.Show("Sam++ installed!\nOpen Seditor from the Desktop.\nنصب شد!",
                    "Sam++ Setup", MessageBoxButtons.OK, MessageBoxIcon.Information);
                Close();
            }
            catch (Exception ex)
            {
                logBox.AppendText("ERROR: " + ex.Message + Environment.NewLine);
                MessageBox.Show("Install failed: " + ex.Message +
                                "\nCheck your internet connection and try again.",
                    "Sam++ Setup", MessageBoxButtons.OK, MessageBoxIcon.Error);
                installBtn.Enabled = true;
            }
        };
    }
}
