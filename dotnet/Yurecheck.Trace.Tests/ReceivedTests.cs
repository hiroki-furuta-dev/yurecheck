using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Text;
using MagicaCloth2;
using Unity.Jobs.LowLevel.Unsafe;
using UniVRM10;
using UnityEngine;
using Xunit;
using Yurecheck.Magica;
using Yurecheck.Unity;

namespace Yurecheck.Trace.Tests
{
    [Collection("unity")]
    public sealed class ReceivedTests : IDisposable
    {
        private static readonly byte[] Library = { 1, 2, 3 };

        private readonly string directory = Path.Combine(Path.GetTempPath(), Path.GetRandomFileName());
        private readonly int workers = JobsUtility.JobWorkerCount;

        public ReceivedTests()
        {
            string plugins = Path.Combine(directory, "Plugins", "x86_64");
            Directory.CreateDirectory(plugins);
            File.WriteAllBytes(Path.Combine(plugins, "yurecheck_refsolver.dll"), Library);
            File.WriteAllText(Path.Combine(directory, "commit.txt"), "abc\n");
            Application.dataPath = directory;
            Application.streamingAssetsPath = directory;
            MagicaTool.Register();
        }

        public void Dispose()
        {
            JobsUtility.JobWorkerCount = workers;
            Application.dataPath = string.Empty;
            Application.streamingAssetsPath = string.Empty;
            Directory.Delete(directory, true);
        }

        [Theory]
        [InlineData("off", 7)]
        [InlineData("reference", 7)]
        [InlineData("off", 0)]
        public void 自前の道具は受け口の版と参照ライブラリのハッシュを出所に書く(string tool, int count)
        {
            string library = ArrayBlock.DigestOf(Library);
            string reference = tool == "reference" ? $"\"{library}\"" : "null";
            Assert.Equal(Line("0.1.0", library, reference, "cpu"), Written(tool, count));
        }

        [Theory]
        [InlineData(7, "job")]
        [InlineData(0, "single")]
        public void UniVRMは固定した版と自分のアセンブリのハッシュを出所に書く(int count, string actual) =>
            Assert.Equal(Line("0.131.5", Digest(typeof(Vrm10).Assembly), "null", actual), Written("univrm", count));

        [Theory]
        [InlineData(7, "job")]
        [InlineData(1, "job")]
        [InlineData(0, "single")]
        public void MagicaClothは本体のアセンブリの版とハッシュと並列の有無を出所に書く(int count, string actual)
        {
            Assembly source = typeof(MagicaCloth).Assembly;
            Assert.Equal(Line(Version(source), Digest(source), "null", actual), Written("magicacloth2_bone", count));
        }

        [Fact]
        public void 登録した道具の出所は登録のときに渡したアセンブリから取る()
        {
            Assembly source = typeof(Job).Assembly;
            Runner.Register("chiffon", source, (job, rig) => throw new NotSupportedException($"{job} {rig}"));
            Assert.NotEqual(Digest(typeof(MagicaCloth).Assembly), Digest(source));
            Assert.Equal(Line(Version(source), Digest(source), "null", "job"), Written("chiffon", 7));
        }

        private static string Written(string tool, int count)
        {
            JobsUtility.JobWorkerCount = count;
            IEnumerable<string> lines = VectorFile.Job("job_moving.vectors").Lines;
            string cells = string.Join(' ', Enumerable.Repeat("0000000000000000", 14));
            string named = tool == "reference" ? $"tool reference\njoint 2 {cells}" : $"tool {tool}";
            Job job = Job.Parse(lines.SelectMany(line => (line == "tool off" ? named : line).Split('\n')));
            return Encoding.UTF8.GetString(JsonValue.Table(Received.For(job)["tool"]).Line());
        }

        private static string Line(string version, string source, string reference, string actual) =>
            $"{{\"reference_library_sha256\":{reference},"
            + $"\"solver_mode\":{{\"actual\":\"{actual}\",\"requested\":\"cpu\"}},"
            + $"\"source_sha256\":\"{source}\",\"version\":\"{version}\"}}\n";

        private static string Version(Assembly source) =>
            source.GetName().Version?.ToString() ?? throw new InvalidOperationException();

        private static string Digest(Assembly source) => ArrayBlock.DigestOf(File.ReadAllBytes(source.Location));
    }
}
