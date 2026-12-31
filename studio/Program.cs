using System.Diagnostics;
using System.Net.Http.Headers;
using System.Text.Json;

namespace Seditor;

static class Program
{
    [STAThread]
    static void Main(string[] args)
    {
        ApplicationConfiguration.Initialize();
        Application.Run(new MainForm(args.Length > 0 ? args[0] : null));
    }
}

class MainForm : Form
{
    const string Version = "1.6.0";
    const string Repo = "samf12-cyber/Sampp";
    readonly RichTextBox editor = new() { Dock = DockStyle.Fill, Font = new Font("Consolas", 12), BackColor = Color.FromArgb(18,18,24), ForeColor = Color.White, AcceptsTab = true };
    readonly TextBox output = new() { Dock = DockStyle.Bottom, Height = 180, Multiline = true, ReadOnly = true, Font = new Font("Consolas", 11), BackColor = Color.FromArgb(10,10,14), ForeColor = Color.LightGreen };
    readonly TextBox stdinBox = new() { Dock = DockStyle.Bottom, Height = 28, Font = new Font("Consolas", 11), PlaceholderText = "Program input (for input / input_str)" };
    string? filePath;

    public MainForm(string? openPath = null)
    {
        Text = $"Seditor {Version}";
        Width = 1000; Height = 750;
        var bar = new ToolStrip();
        bar.Items.Add("Open", null, async (_, _) => await OpenFile());
        bar.Items.Add("Save", null, async (_, _) => await SaveFile());
        bar.Items.Add("▶ Compile & Run", null, async (_, _) => await CompileRun());
        bar.Items.Add("Check for updates", null, async (_, _) => await CheckUpdate());
        Controls.Add(editor);
        Controls.Add(stdinBox);
        Controls.Add(output);
        Controls.Add(bar);
        editor.Text = "# Sam++ demo\ninput NUM;\nloopwhile i = 2; i * i <= NUM; i += 1 {\n    if NUM % i == 0 {\n        print \"not prime\";\n        end;\n    }\n}\nprint \"prime\";\n";
        stdinBox.Text = "97";
        if (openPath != null && File.Exists(openPath))
        {
            filePath = openPath;
            editor.Text = File.ReadAllText(openPath);
            Text = $"Seditor — {Path.GetFileName(openPath)}";
        }
    }

    string InstallDir => AppContext.BaseDirectory;
    static string LocalInstallDir => Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "SamPlusPlus");

    static string? FirstExisting(params string[] paths) => paths.FirstOrDefault(File.Exists);

    static string? FindOnPath(params string[] names)
    {
        foreach (var dir in (Environment.GetEnvironmentVariable("PATH") ?? "").Split(Path.PathSeparator))
        {
            if (string.IsNullOrWhiteSpace(dir)) continue;
            foreach (var name in names)
            {
                try { var c = Path.Combine(dir.Trim(), name); if (File.Exists(c)) return c; } catch { }
            }
        }
        return null;
    }

    string? ResolvePython() => FirstExisting(
            Path.Combine(InstallDir, "python", "python.exe"),
            Path.Combine(LocalInstallDir, "python", "python.exe"))
        ?? FindOnPath("python.exe", "py.exe", "python3.exe");

    string? ResolveCompiler() => FirstExisting(
        Path.Combine(InstallDir, "sampp.py"),
        Path.Combine(LocalInstallDir, "sampp.py"));

    string? ResolveToolchain() => FirstExisting(
            Path.Combine(InstallDir, "toolchain", "bin", "x86_64-w64-mingw32-gcc.exe"),
            Path.Combine(LocalInstallDir, "toolchain", "bin", "x86_64-w64-mingw32-gcc.exe"))
        ?? FindOnPath("x86_64-w64-mingw32-gcc.exe", "gcc.exe");

    void ShowFriendlyError(string fa, string en)
    {
        output.Text = fa + "\r\n" + en;
        MessageBox.Show(fa + "\n\n" + en, "Seditor", MessageBoxButtons.OK, MessageBoxIcon.Warning);
    }

    async Task OpenFile()
    {
        using var d = new OpenFileDialog { Filter = "Sam++ (*.spp)|*.spp|All files|*.*" };
        if (d.ShowDialog() == DialogResult.OK)
        {
            filePath = d.FileName;
            editor.Text = await File.ReadAllTextAsync(filePath);
            Text = $"Seditor — {Path.GetFileName(filePath)}";
        }
    }

    async Task SaveFile()
    {
        if (filePath == null)
        {
            using var d = new SaveFileDialog { Filter = "Sam++ (*.spp)|*.spp", FileName = "program.spp" };
            if (d.ShowDialog() != DialogResult.OK) return;
            filePath = d.FileName;
        }
        await File.WriteAllTextAsync(filePath, editor.Text);
        output.Text = $"Saved {filePath}";
    }

    async Task<string> RunProcess(string exe, string args, string? stdin = null, string? workDir = null, Dictionary<string,string>? env = null)
    {
        var psi = new ProcessStartInfo(exe, args)
        {
            RedirectStandardOutput = true, RedirectStandardError = true, RedirectStandardInput = true,
            UseShellExecute = false, CreateNoWindow = true, WorkingDirectory = workDir ?? InstallDir
        };
        if (env != null) foreach (var kv in env) psi.Environment[kv.Key] = kv.Value;
        Process? proc;
        try { proc = Process.Start(psi); }
        catch (Exception ex)
        {
            ShowFriendlyError(
                $"نمی‌تونم این برنامه رو اجرا کنم: {exe}\nدلیل: {ex.Message}\nاول install.ps1 رو اجرا کن تا Sam++ کامل نصب بشه.",
                $"Could not start: {exe}\nReason: {ex.Message}\nRun install.ps1 first so Sam++ is fully installed.");
            return "";
        }
        if (proc == null) { ShowFriendlyError($"اجرا نشد: {exe}", $"Could not start: {exe}"); return ""; }
        using var p = proc;
        if (stdin != null) { await p.StandardInput.WriteLineAsync(stdin); }
        p.StandardInput.Close();
        var text = await p.StandardOutput.ReadToEndAsync() + await p.StandardError.ReadToEndAsync();
        await p.WaitForExitAsync();
        return text;
    }

    async Task CompileRun()
    {
        await SaveFile();
        if (filePath == null) return;
        output.Text = "Compiling...";
        var python = ResolvePython();
        var compiler = ResolveCompiler();
        var cc = ResolveToolchain();
        if (python == null || compiler == null || cc == null)
        {
            var missing = string.Join(", ", new[] {
                python == null ? "Python" : null,
                compiler == null ? "sampp.py" : null,
                cc == null ? "Windows toolchain (gcc)" : null }.Where(x => x != null));
            ShowFriendlyError(
                $"بعضی بخش‌ها پیدا نشدن: {missing}\nلطفاً اول install.ps1 رو اجرا کن (پاورشل: powershell -ExecutionPolicy Bypass -File .\\install.ps1) تا Python و تول‌چین نصب بشن، بعد Seditor رو از دسکتاپ باز کن.",
                $"Missing: {missing}\nPlease run install.ps1 first (PowerShell: powershell -ExecutionPolicy Bypass -File .\\install.ps1) so Python and the toolchain get installed, then open Seditor from the Desktop.");
            return;
        }
        var exe = Path.Combine(Path.GetTempPath(), "sampp-" + Path.GetFileNameWithoutExtension(filePath) + "-" + Environment.ProcessId + ".exe");
        var env = new Dictionary<string,string> { ["SAMPP_CC"] = cc };
        var log = await RunProcess(python, $"\"{compiler}\" \"{filePath}\" -o \"{exe}\" --target windows", null, Path.GetDirectoryName(filePath), env);
        output.Text = log;
        if (File.Exists(exe))
        {
            output.Text += "\r\n--- Output ---\r\n" + await RunProcess(exe, "", stdinBox.Text, Path.GetDirectoryName(filePath));
            try { File.Delete(exe); } catch { }
        }
    }

    async Task CheckUpdate()
    {
        output.Text = "Checking for updates...";
        try
        {
            using var http = new HttpClient { Timeout = TimeSpan.FromSeconds(15) };
            http.DefaultRequestHeaders.UserAgent.ParseAdd("Seditor");
            var token = Environment.GetEnvironmentVariable("SAMPP_GITHUB_TOKEN");
            if (!string.IsNullOrEmpty(token))
                http.DefaultRequestHeaders.Authorization = new AuthenticationHeaderValue("Bearer", token);
            string? json = null;
            for (int attempt = 0; attempt < 2 && json == null; attempt++)
            {
                try { json = await http.GetStringAsync($"https://api.github.com/repos/{Repo}/releases/latest"); }
                catch when (attempt == 0) { await Task.Delay(1000); }
            }
            using var doc = JsonDocument.Parse(json!);
            var tag = doc.RootElement.GetProperty("tag_name").GetString()?.TrimStart('v') ?? "";
            static int[] V(string s) => s.Split('.').Select(x => int.TryParse(x, out var n) ? n : 0).ToArray();
            var tv = V(tag); var cv = V(Version);
            int cmp = 0;
            for (int i = 0; i < Math.Max(tv.Length, cv.Length) && cmp == 0; i++)
                cmp = (i < tv.Length ? tv[i] : 0).CompareTo(i < cv.Length ? cv[i] : 0);
            if (cmp <= 0)
            {
                output.Text = $"Sam++ {Version} is up to date (latest {tag}).";
                return;
            }
            var asset = doc.RootElement.GetProperty("assets").EnumerateArray()
                .FirstOrDefault(a => a.GetProperty("name").GetString()?.EndsWith(".zip") == true);
            if (asset.ValueKind == JsonValueKind.Undefined) { output.Text = "No update package found."; return; }
            var url = asset.GetProperty("browser_download_url").GetString();
            var zip = Path.Combine(Path.GetTempPath(), "sampp-update.zip");
            await File.WriteAllBytesAsync(zip, await http.GetByteArrayAsync(url));
            var dir = Path.Combine(Path.GetTempPath(), "sampp-update");
            if (Directory.Exists(dir)) Directory.Delete(dir, true);
            System.IO.Compression.ZipFile.ExtractToDirectory(zip, dir);
            var newCompiler = Directory.GetFiles(dir, "sampp.py", SearchOption.AllDirectories).FirstOrDefault();
            if (newCompiler != null) File.Copy(newCompiler, ResolveCompiler() ?? Path.Combine(InstallDir, "sampp.py"), true);
            output.Text = $"Updated Sam++ to {tag}. Restart Seditor to use it.";
        }
        catch (Exception ex)
        {
            output.Text = $"Update check failed: {ex.Message}\r\nNetwork problem or GitHub is unreachable (the repo is public, no token needed). Check your internet and try again, or download SamPlusPlus-Setup.exe from the GitHub release.";
        }
    }
}
