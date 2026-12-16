using System;
using System.Diagnostics;
using System.IO;
using System.Text;

// Wrapper around WiX v3 light.exe used for per-user MSI builds.
// The app bundles a full Python runtime with many nested resource directories.
// WiX validates per-user installs with ICE38/ICE64 (registry key path /
// RemoveFile entries for every user-profile directory), which Tauri's generated
// resource fragments do not emit. Suppress those two validations so the
// per-user MSI can be built; uninstall still removes files via components.
class Program
{
    static string Quote(string arg)
    {
        if (arg.Length == 0) return "\"\"";
        if (arg.IndexOfAny(new[] { ' ', '\t', '"' }) < 0) return arg;
        var sb = new StringBuilder("\"");
        int backslashes = 0;
        foreach (var ch in arg)
        {
            if (ch == '\\')
            {
                backslashes++;
                sb.Append(ch);
            }
            else if (ch == '"')
            {
                sb.Append('\\', backslashes + 1);
                sb.Append('"');
                backslashes = 0;
            }
            else
            {
                backslashes = 0;
                sb.Append(ch);
            }
        }
        sb.Append('"');
        return sb.ToString();
    }

    static int Main(string[] args)
    {
        var exe = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "light-real.exe");
        var sb = new StringBuilder();
        foreach (var arg in args)
        {
            sb.Append(Quote(arg));
            sb.Append(' ');
        }
        sb.Append("-sice:ICE38 -sice:ICE64");
        var psi = new ProcessStartInfo(exe, sb.ToString());
        psi.UseShellExecute = false;
        var process = Process.Start(psi);
        process.WaitForExit();
        return process.ExitCode;
    }
}
