using System;
using System.Collections.Concurrent;
using System.IO;
using System.Linq;
using System.Threading.Tasks;
using UnityEngine;
using UnityEngine.Profiling;
using UniVRM10;
using Xunit;
using Yurecheck.Magica;
using Yurecheck.Unity;

namespace Yurecheck.Trace.Tests
{
    [Collection("unity")]
    public sealed class RunnerTests : IDisposable
    {
        private const string Tool = "magicacloth2_mesh";

        private static readonly byte[] Asset = { 4, 5, 6 };
        private static readonly string[] Names = { "a-first", "b-broken", "c-last" };

        private readonly string directory = Path.Combine(Path.GetTempPath(), Path.GetRandomFileName());
        private readonly ConcurrentQueue<(string Step, int Thread)> seen = new();
        private readonly int exit = Environment.ExitCode;
        private readonly Func<byte[], Vrm10Instance> loaded = Vrm10.Loaded;

        public RunnerTests()
        {
            string plugins = Path.Combine(directory, "Plugins", "x86_64");
            Directory.CreateDirectory(plugins);
            Directory.CreateDirectory(Path.Combine(directory, "assets"));
            Directory.CreateDirectory(Path.Combine(directory, "jobs"));
            File.WriteAllBytes(Path.Combine(plugins, "yurecheck_refsolver.dll"), Asset);
            File.WriteAllText(Path.Combine(directory, "commit.txt"), "abc\n");
            File.WriteAllBytes(Path.Combine(directory, "assets", "a"), Asset);
            Application.dataPath = directory;
            Application.streamingAssetsPath = directory;
            Runner.Register(Tool, typeof(Job).Assembly, (job, rig) => new DistantTool(See));
            Profiler.Allocated = () =>
            {
                See("usage");
                return 0;
            };
            Vrm10.Loaded = _ =>
            {
                See("load");
                var upright = new UnityEngine.Quaternion(0.0f, 0.0f, 0.0f, 1.0f);
                return new SceneInstance(new SceneNode("root", 0.0f) { localRotation = upright });
            };
        }

        public void Dispose()
        {
            Environment.ExitCode = exit;
            Profiler.Allocated = () => 0;
            Vrm10.Loaded = loaded;
            Application.dataPath = string.Empty;
            Application.streamingAssetsPath = string.Empty;
            Directory.Delete(directory, true);
        }

        [Fact]
        public void フレームをまたぐ仕事を名前の順に1本ずつ呼んだスレッドで流し失敗した仕事の後も続ける()
        {
            int caller = Environment.CurrentManagedThreadId;
            string digest = ArrayBlock.DigestOf(Asset);
            foreach ((string name, string found) in Names.Zip(new[] { digest, "00", digest }))
            {
                string[] lines = { "yurecheck.job/1.1.0", $"asset x61 {found}", $"tool {Tool}", "dt 1 60", "bone x726f6f74 -1", "tick", "tick" };
                File.WriteAllLines(Path.Combine(directory, "jobs", $"{name}.job"), lines);
            }

            string usage = Path.Combine(directory, "usage.tsv");
            bool ended = false;
            BuildPump.Run(
                () => Runner.Run(directory),
                () => ended |= File.Exists(usage) && Environment.ExitCode == 1,
                TimeSpan.FromSeconds(30));
            string[] job = { "load", "frame", "advance", "frame", "advance", "dispose", "usage" };
            Assert.Equal(job.Append("usage").Concat(job), seen.Select(entry => entry.Step));
            Assert.All(seen, entry => Assert.Equal(caller, entry.Thread));
            Assert.Equal(Names, File.ReadAllLines(usage).Select(line => line.Split('\t')[0]));
            Assert.StartsWith("b-broken: ", File.ReadAllLines(Path.Combine(directory, "failures.txt"))[0], StringComparison.Ordinal);
            foreach (string name in Names)
            {
                string output = Path.Combine(directory, "results", name);
                Assert.Equal(name != "b-broken", File.Exists(Path.Combine(output, "manifest.json")));
                Assert.Equal(name != "b-broken", File.Exists(Path.Combine(output, "timing.json")));
            }
        }

        private void See(string step) => seen.Enqueue((step, Environment.CurrentManagedThreadId));

        private sealed class DistantTool : IFrameTool
        {
            private readonly Action<string> see;

            public DistantTool(Action<string> see)
            {
                this.see = see;
            }

            public void Reset() => Assert.NotNull(see);

            public void Adjust(int bone, ReferenceJoint joint) => throw new NotSupportedException();

            public Task Frame(double dt)
            {
                see("frame");
                return Task.Delay(1);
            }

            public double Advance(double dt)
            {
                see("advance");
                return dt;
            }

            public void Dispose() => see("dispose");
        }
    }
}
