using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Reflection;
using Unity.Jobs.LowLevel.Unsafe;
using UniVRM10;
using UnityEngine;
using UnityEngine.Rendering;
using Yurecheck.Trace;

namespace Yurecheck.Unity
{
    internal static class Received
    {
        private const string Version = "0.1.0";
        private const string UniVrmVersion = "0.131.5";
        private const string LibraryFile = "yurecheck_refsolver.dll";

        public static IReadOnlyDictionary<string, IReadOnlyDictionary<string, JsonValue>> For(Job job)
        {
            string shown = Application.isBatchMode ? "offscreen" : "normal";
            string render = SystemInfo.graphicsDeviceType == GraphicsDeviceType.Null ? "none" : shown;
            string mode = JobsUtility.JobWorkerCount > 0 ? "job" : "single";
            return new Dictionary<string, IReadOnlyDictionary<string, JsonValue>>
            {
                ["run"] = new Dictionary<string, JsonValue>
                {
                    ["created_at"] = JsonValue.Text(
                        DateTime.UtcNow.ToString("yyyy-MM-dd'T'HH:mm:ss'Z'", CultureInfo.InvariantCulture)),
                },
                ["engine"] = new Dictionary<string, JsonValue>
                {
                    ["version"] = JsonValue.Text(Application.unityVersion),
                    ["render"] = JsonValue.Text(render),
                    ["rhi"] = JsonValue.Text(SystemInfo.graphicsDeviceType.ToString()),
                    ["job_workers"] = JsonValue.Whole(JobsUtility.JobWorkerCount),
                },
                ["tool"] = Tool(job, mode),
                ["receiver"] = new Dictionary<string, JsonValue>
                {
                    ["version"] = JsonValue.Text(Version),
                    ["commit"] = JsonValue.Text(
                        File.ReadAllText(Path.Combine(Application.streamingAssetsPath, "commit.txt")).Trim()),
                },
                ["machine"] = new Dictionary<string, JsonValue>
                {
                    ["cpu"] = JsonValue.Text(SystemInfo.processorType),
                    ["gpu"] = JsonValue.Text(SystemInfo.graphicsDeviceName),
                    ["driver"] = JsonValue.Text(SystemInfo.graphicsDeviceVersion),
                    ["os"] = JsonValue.Text(SystemInfo.operatingSystem),
                },
            };
        }

        private static Dictionary<string, JsonValue> Tool(Job job, string mode)
        {
            string library = Digest(Path.Combine(Application.dataPath, "Plugins", "x86_64", LibraryFile));
            Runner.Sources.TryGetValue(job.Tool, out Assembly? registered);
            Assembly? source = job.Tool == "univrm" ? typeof(Vrm10).Assembly : registered;
            string version = registered?.GetName().Version?.ToString() ?? Version;
            return new Dictionary<string, JsonValue>
            {
                ["version"] = JsonValue.Text(job.Tool == "univrm" ? UniVrmVersion : version),
                ["source_sha256"] = JsonValue.Text(source is null ? library : Digest(source.Location)),
                ["reference_library_sha256"] = job.Tool == "reference" ? JsonValue.Text(library) : JsonValue.Null,
                ["solver_mode"] = JsonValue.Table(new Dictionary<string, JsonValue>
                {
                    ["requested"] = JsonValue.Text("cpu"),
                    ["actual"] = JsonValue.Text(source is null ? "cpu" : mode),
                }),
            };
        }

        private static string Digest(string path) => ArrayBlock.DigestOf(File.ReadAllBytes(path));
    }
}
