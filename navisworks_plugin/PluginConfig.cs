using System;
using System.IO;
using Newtonsoft.Json;

namespace PipingQCPlugin
{
    /// <summary>
    /// Persists non-sensitive plugin settings (API URL and last username) under %APPDATA%\PipingQCPlugin\config.json.
    /// Passwords and tokens are intentionally never written to disk.
    /// </summary>
    public class PluginConfig
    {
        public string ApiUrl { get; set; } = "http://localhost:8000";
        public string LastUsername { get; set; } = string.Empty;

        private static string ConfigPath =>
            Path.Combine(
                Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData),
                "PipingQCPlugin",
                "config.json");

        public static PluginConfig Load()
        {
            try
            {
                if (!File.Exists(ConfigPath))
                    return new PluginConfig();
                var json = File.ReadAllText(ConfigPath);
                return JsonConvert.DeserializeObject<PluginConfig>(json) ?? new PluginConfig();
            }
            catch
            {
                return new PluginConfig();
            }
        }

        public void Save()
        {
            try
            {
                var dir = Path.GetDirectoryName(ConfigPath);
                if (!string.IsNullOrEmpty(dir) && !Directory.Exists(dir))
                    Directory.CreateDirectory(dir);
                var json = JsonConvert.SerializeObject(this, Formatting.Indented);
                File.WriteAllText(ConfigPath, json);
            }
            catch
            {
                // Non-fatal: plugin continues with in-memory settings
            }
        }
    }
}
