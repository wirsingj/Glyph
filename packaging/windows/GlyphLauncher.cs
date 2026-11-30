using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Security.Cryptography;
using System.Text;
using System.Windows.Forms;

internal static class GlyphLauncher
{
    private static bool HasOption(string[] args, string name)
    {
        foreach (string argument in args)
            if (argument == name || argument.StartsWith(name + "=", StringComparison.Ordinal)) return true;
        return false;
    }

    private static string OptionValue(string[] args, string name)
    {
        string value = null;
        for (int i = 0; i < args.Length; i++)
        {
            if (args[i] == name && i + 1 < args.Length) value = args[++i];
            else if (args[i].StartsWith(name + "=", StringComparison.Ordinal)) value = args[i].Substring(name.Length + 1);
        }
        return value;
    }

    private static string PortableState(string root)
    {
        string identity;
        using (FileStream manifest = File.OpenRead(Path.Combine(root, "PACKAGE.json")))
        using (SHA256 hash = SHA256.Create())
        {
            if (manifest.Length > 1024 * 1024) throw new IOException("The package manifest exceeds its supported size.");
            identity = BitConverter.ToString(hash.ComputeHash(manifest)).Replace("-", "").ToLowerInvariant();
        }
        string local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
        if (String.IsNullOrEmpty(local)) throw new IOException("Windows did not provide a local application data directory.");
        return Path.Combine(local, "Glyph", "portable", identity, "reader");
    }

    private static string JsonString(string value)
    {
        StringBuilder json = new StringBuilder("\"");
        foreach (char c in value)
        {
            if (c == '"' || c == '\\') json.Append('\\').Append(c);
            else if (c < 32) json.Append("\\u").Append(((int)c).ToString("x4"));
            else json.Append(c);
        }
        return json.Append('"').ToString();
    }

    private static void FailureReceipt(string[] args, string message)
    {
        string json = "{\"schema_version\":1,\"status\":\"failed\",\"phase\":\"launcher\","
            + "\"generated\":false,\"browser_requested\":false,\"error\":" + JsonString(message) + "}";
        Console.Out.WriteLine(json);
        string path = OptionValue(args, "--report");
        if (path == null) return;
        try
        {
            using (FileStream file = new FileStream(path, FileMode.CreateNew, FileAccess.Write, FileShare.Read))
            using (StreamWriter writer = new StreamWriter(file, new UTF8Encoding(false))) writer.WriteLine(json);
        }
        catch (Exception error)
        {
            Console.Error.WriteLine("Glyph could not create the failure receipt: " + error.Message);
        }
    }

    // Quote for CreateProcess/CommandLineToArgvW, never for a command shell.
    private static string Quote(string value)
    {
        StringBuilder result = new StringBuilder("\"");
        int slashes = 0;
        foreach (char c in value)
        {
            if (c == '\\') { slashes++; continue; }
            if (c == '"') result.Append('\\', slashes * 2 + 1);
            else result.Append('\\', slashes);
            result.Append(c);
            slashes = 0;
        }
        result.Append('\\', slashes * 2);
        return result.Append('"').ToString();
    }

    [STAThread]
    private static int Main(string[] args)
    {
        bool check = args.Length > 0 && args[0] == "--check";
        bool headless = check || Array.IndexOf(args, "--no-browser") >= 0;
        try
        {
            string root = AppDomain.CurrentDomain.BaseDirectory;
            if (args.Length == 0)
            {
                Application.EnableVisualStyles();
                using (OpenFileDialog picker = new OpenFileDialog())
                {
                    picker.Title = "Open a Glyph";
                    picker.Filter = "Glyph creations (*.glf)|*.glf";
                    picker.CheckFileExists = true;
                    picker.Multiselect = false;
                    if (picker.ShowDialog() != DialogResult.OK) return 0;
                    args = new string[] { picker.FileName };
                }
            }
            string python = Path.Combine(root, "runtime", headless ? "python.exe" : "pythonw.exe");
            string script = Path.Combine(root, "app", "scripts", check ? "package_preflight.py" : "open_glyph.py");
            if (!File.Exists(python) || !File.Exists(script))
                throw new IOException("The Glyph folder is incomplete. Extract the whole ZIP before opening Glyph.exe; keep its runtime and app folders together.");
            List<string> forwarded = new List<string>();
            forwarded.Add("-I");
            forwarded.Add("-B");
            forwarded.Add("-X");
            forwarded.Add("utf8");
            forwarded.Add(script);
            for (int i = check ? 1 : 0; i < args.Length; i++) forwarded.Add(args[i]);
            if (!check && !HasOption(args, "--state-dir"))
            {
                forwarded.Add("--state-dir");
                forwarded.Add(PortableState(root));
            }
            StringBuilder arguments = new StringBuilder();
            foreach (string argument in forwarded)
            {
                if (arguments.Length > 0) arguments.Append(' ');
                arguments.Append(Quote(argument));
            }
            ProcessStartInfo start = new ProcessStartInfo(python, arguments.ToString());
            start.WorkingDirectory = Environment.CurrentDirectory;
            start.UseShellExecute = false;
            start.CreateNoWindow = true;
            start.RedirectStandardOutput = headless;
            start.RedirectStandardError = headless;
            using (Process process = new Process())
            {
                process.StartInfo = start;
                if (headless)
                {
                    process.OutputDataReceived += delegate(object sender, DataReceivedEventArgs e) { if (e.Data != null) Console.Out.WriteLine(e.Data); };
                    process.ErrorDataReceived += delegate(object sender, DataReceivedEventArgs e) { if (e.Data != null) Console.Error.WriteLine(e.Data); };
                }
                process.Start();
                if (headless) { process.BeginOutputReadLine(); process.BeginErrorReadLine(); }
                process.WaitForExit();
                return process.ExitCode;
            }
        }
        catch (Exception error)
        {
            if (headless || HasOption(args, "--report")) FailureReceipt(args, error.Message);
            if (headless)
            {
                Console.Error.WriteLine("Glyph: " + error.Message);
            }
            else MessageBox.Show(error.Message, "Glyph could not open", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 2;
        }
    }
}
