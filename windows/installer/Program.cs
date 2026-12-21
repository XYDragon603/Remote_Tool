using System;
using System.Diagnostics;
using System.Drawing;
using System.Globalization;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Win32;

namespace DeskviaSetup;

// Installs the portable package for the current user: no admin rights, desktop and Start menu shortcuts,
// an entry in Settings > Apps, then starts Deskvia. Reinstalling keeps DeskviaData (device ID, sign-in, history).
internal static class Program
{
    private const string AppName = "Deskvia";
    private const string DataFolder = "DeskviaData";
    private const string UninstallKey = @"Software\Microsoft\Windows\CurrentVersion\Uninstall\Deskvia";
    private static readonly bool Zh = CultureInfo.CurrentUICulture.Name.StartsWith("zh", StringComparison.OrdinalIgnoreCase);
    private static string T(string zh, string en) => Zh ? zh : en;

    [STAThread]
    private static void Main()
    {
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        Application.Run(new SetupForm());
    }

    private sealed class SetupForm : Form
    {
        private readonly Label _status = new() { AutoSize = false, Dock = DockStyle.Top, Height = 44, TextAlign = ContentAlignment.MiddleLeft };
        private readonly ProgressBar _bar = new() { Dock = DockStyle.Top, Height = 18, Maximum = 1000 };

        public SetupForm()
        {
            Text = T("安装 Deskvia", "Install Deskvia");
            Font = new Font("Microsoft YaHei UI", 10f);
            FormBorderStyle = FormBorderStyle.FixedDialog;
            MaximizeBox = MinimizeBox = false;
            StartPosition = FormStartPosition.CenterScreen;
            AutoScaleMode = AutoScaleMode.Dpi;
            ClientSize = new Size(440, 110);
            Padding = new Padding(20, 16, 20, 20);
            try { Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath); } catch { }
            Controls.Add(_bar);
            Controls.Add(_status);
            _status.Text = T("正在准备安装…", "Preparing…");
            Shown += async (_, _) => await RunAsync();
        }

        private async Task RunAsync()
        {
            string target = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Programs", AppName);
            try
            {
                if (!CloseRunning(target)) { Close(); return; }
                _status.Text = T("正在安装 Deskvia…", "Installing Deskvia…");
                var progress = new Progress<double>(v => _bar.Value = (int)(v * 1000));
                await Task.Run(() => Install(target, progress));
                _status.Text = T("安装完成，正在启动 Deskvia…", "Installed. Starting Deskvia…");
                Process.Start(new ProcessStartInfo(Path.Combine(target, AppName + ".exe")) { WorkingDirectory = target, UseShellExecute = true });
                await Task.Delay(1200);
                Close();
            }
            catch (Exception ex)
            {
                MessageBox.Show(this, T("安装没有完成：", "Setup did not finish: ") + ex.Message, Text, MessageBoxButtons.OK, MessageBoxIcon.Error);
                Close();
            }
        }

        private bool CloseRunning(string target)
        {
            var running = Process.GetProcessesByName(AppName).Where(p =>
            {
                try { return p.MainModule.FileName.StartsWith(target, StringComparison.OrdinalIgnoreCase); }
                catch { return false; }
            }).ToList();
            if (running.Count == 0) return true;
            var answer = MessageBox.Show(this,
                T("Deskvia 正在运行。关闭它并继续安装吗？", "Deskvia is running. Close it and continue?"),
                Text, MessageBoxButtons.OKCancel, MessageBoxIcon.Question);
            if (answer != DialogResult.OK) return false;
            foreach (var p in running)
            {
                try { p.CloseMainWindow(); if (!p.WaitForExit(5000)) p.Kill(); p.WaitForExit(5000); } catch { }
            }
            return true;
        }
    }

    private static void Install(string target, IProgress<double> progress)
    {
        Directory.CreateDirectory(target);
        foreach (var entry in new DirectoryInfo(target).EnumerateFileSystemInfos())
        {
            if (entry.Name.Equals(DataFolder, StringComparison.OrdinalIgnoreCase)) continue;
            if (entry is DirectoryInfo dir) dir.Delete(true); else entry.Delete();
        }

        using (var stream = typeof(Program).Assembly.GetManifestResourceStream("payload.zip"))
        using (var zip = new ZipArchive(stream, ZipArchiveMode.Read))
        {
            var files = zip.Entries.Where(e => e.Name.Length > 0).ToList();
            string root = Path.GetFullPath(target) + Path.DirectorySeparatorChar;
            for (int i = 0; i < files.Count; i++)
            {
                string relative = files[i].FullName.Substring(files[i].FullName.IndexOf('/') + 1);
                string dest = Path.GetFullPath(Path.Combine(target, relative.Replace('/', Path.DirectorySeparatorChar)));
                if (!dest.StartsWith(root, StringComparison.OrdinalIgnoreCase)) throw new InvalidDataException(files[i].FullName);
                Directory.CreateDirectory(Path.GetDirectoryName(dest));
                files[i].ExtractToFile(dest, true);
                progress.Report((i + 1) / (double)files.Count);
            }
        }

        string exe = Path.Combine(target, AppName + ".exe");
        string desktopLink = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), AppName + ".lnk");
        string menuLink = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs), AppName + ".lnk");
        CreateShortcut(desktopLink, exe, target);
        CreateShortcut(menuLink, exe, target);
        Register(target, exe, desktopLink, menuLink);
    }

    private static void CreateShortcut(string link, string exe, string workDir)
    {
        var shellType = Type.GetTypeFromProgID("WScript.Shell");
        dynamic shell = Activator.CreateInstance(shellType);
        try
        {
            dynamic shortcut = shell.CreateShortcut(link);
            shortcut.TargetPath = exe;
            shortcut.WorkingDirectory = workDir;
            shortcut.IconLocation = exe + ",0";
            shortcut.Description = "Deskvia";
            shortcut.Save();
        }
        finally { System.Runtime.InteropServices.Marshal.FinalReleaseComObject(shell); }
    }

    private static void Register(string target, string exe, string desktopLink, string menuLink)
    {
        long sizeKb = new DirectoryInfo(target).EnumerateFiles("*", SearchOption.AllDirectories).Sum(f => f.Length) / 1024;
        string version = FileVersionInfo.GetVersionInfo(exe).FileVersion ?? "";
        // Uninstall from Settings > Apps: stop Deskvia, then remove the folder (including DeskviaData), shortcuts and this entry.
        string uninstall = "cmd.exe /c taskkill /im Deskvia.exe /f >nul 2>&1 & timeout /t 2 /nobreak >nul" +
                           $" & rd /s /q \"{target}\" & del /f /q \"{desktopLink}\" & del /f /q \"{menuLink}\"" +
                           $" & reg delete \"HKCU\\{UninstallKey}\" /f";
        using var key = Registry.CurrentUser.CreateSubKey(UninstallKey);
        key.SetValue("DisplayName", "Deskvia");
        key.SetValue("DisplayIcon", exe + ",0");
        key.SetValue("DisplayVersion", version);
        key.SetValue("Publisher", "Deskvia");
        key.SetValue("InstallLocation", target);
        key.SetValue("UninstallString", uninstall);
        key.SetValue("URLInfoAbout", "https://deskvia.xydragon.com/");
        key.SetValue("EstimatedSize", (int)Math.Min(sizeKb, int.MaxValue), RegistryValueKind.DWord);
        key.SetValue("NoModify", 1, RegistryValueKind.DWord);
        key.SetValue("NoRepair", 1, RegistryValueKind.DWord);
    }
}
