using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text;
using Xunit;

namespace Yurecheck.Trace.Tests
{
    public class ClothTests
    {
        private const string Name = "job_cloth.vectors";

        private static readonly Vector3d[] Rest =
        {
            new Vector3d(0.25, 1.0, 0.5),
            new Vector3d(0.5, 0.25, 0.125),
            new Vector3d(0.125, 0.5, 0.25),
            new Vector3d(0.375, 0.125, 0.5),
        };

        private static readonly string[] OwnMesh = { "mesh/solver/cape" };
        private static readonly double[] Uneven = { 1.5, 0.25, 0.5, 4.0 };
        private static readonly double[] Even = { 2000.0, 2000.0, 2000.0, 2000.0 };

        [Fact]
        public void 布の粒子と表示はUnityの座標から正準へ写りPythonの答えと同じバイト列()
        {
            JobVector vector = VectorFile.Job(Name);
            Job job = Job.Parse(vector.Lines);
            var files = TraceWriter.Files(
                JobRunner.Run(job, new ClothedRig(job.BoneParents, Rest), null, vector.Received));
            Assert.Equal(13, files.Count);
            Assert.Equal(vector.Expect.Keys.Order(), files.Keys.Order());
            Assert.All(vector.Expect, file => Assert.Equal(file.Value, files[file.Key]));
        }

        [Theory]
        [InlineData("")]
        [InlineData("a/b")]
        [InlineData("髪")]
        [InlineData("cape\n")]
        public void 配列の名前に使えない布の名前は流す前に拒む(string mesh)
        {
            ClothedRig rig = Rig();
            rig.RenderMeshes = new[] { "yrcf", mesh };
            var error = Assert.Throws<ArgumentException>(() => Run(rig, new StepTiming()));
            Assert.Contains("布の名前を配列の名前に使えない", error.Message, StringComparison.Ordinal);
            Assert.Empty(rig.Placed);
        }

        [Fact]
        public void 同じ側に同じ名前の布が2回あれば流す前に拒む()
        {
            ClothedRig rig = Rig();
            rig.SolverMeshes = new[] { "yrcf", "yrcf" };
            var error = Assert.Throws<ArgumentException>(() => Run(rig, new StepTiming()));
            Assert.Contains("同じ名前の布が2回ある: mesh/solver/yrcf", error.Message, StringComparison.Ordinal);
            Assert.Empty(rig.Placed);
        }

        [Theory]
        [InlineData(1, "頂点の数が 3 で、最初の刻みの 4 ")]
        [InlineData(4, "頂点の数が 0 で、最初の刻みの 4 ")]
        public void 布の頂点の数が刻みの途中で変われば拒む(int shed, string problem)
        {
            ClothedRig rig = Rig();
            rig.Shed = shed;
            var error = Assert.Throws<InvalidOperationException>(() => Run(rig, new StepTiming()));
            Assert.Contains(problem, error.Message, StringComparison.Ordinal);
        }

        [Fact]
        public void 刻みごとの処理時間は時計の差をmsで持ちPythonが読む形で書く()
        {
            long[] milliseconds = { 0, 1500, 2000, 2250, 3000, 3500, 5000, 9000 };
            var clock = new Queue<long>(milliseconds.Select(value => value * Stopwatch.Frequency / 1_000_000));
            var timing = new StepTiming(clock.Dequeue);
            Run(Rig(), timing);
            Assert.Empty(clock);
            Assert.Equal(Uneven, timing.StepMilliseconds);
            KeyValuePair<string, byte[]> file = Assert.Single(timing.Files());
            Assert.Equal("timing.json", file.Key);
            Assert.Equal(
                "{\"gpu_ms\":null,\"schema\":\"yurecheck.timing/1.0.0\",\"step_ms\":[1.5,0.25,0.5,4.0]}\n",
                Encoding.UTF8.GetString(file.Value));
        }

        [Fact]
        public void 処理時間は軌跡と同じフォルダに書いても目録に載らず軌跡のファイルを変えない()
        {
            JobVector vector = VectorFile.Job(Name);
            var timing = new StepTiming();
            Recording found = Run(Rig(), timing);
            Assert.Equal(4, timing.StepMilliseconds.Count);
            Assert.All(timing.StepMilliseconds, value => Assert.True(double.IsFinite(value) && value >= 0.0));
            string directory = Path.Combine(Path.GetTempPath(), Path.GetRandomFileName());
            TraceWriter.Write(directory, found);
            TraceWriter.Write(directory, timing.Files());
            var read = Directory.GetFiles(directory, "*", SearchOption.AllDirectories)
                .ToDictionary(path => Path.GetRelativePath(directory, path).Replace('\\', '/'), File.ReadAllBytes);
            Directory.Delete(directory, true);
            Assert.True(read.Remove("timing.json", out byte[]? written));
            Assert.Equal(timing.Files()["timing.json"], written);
            Assert.Equal(vector.Expect.Keys.Order(), read.Keys.Order());
            Assert.All(vector.Expect, file => Assert.Equal(file.Value, read[file.Key]));
        }

        [Fact]
        public void 処理時間は道具の計算だけを挟む()
        {
            JobVector vector = VectorFile.Job(Name);
            Job job = Job.Parse(vector.Lines.Select(line => line == "tool off" ? "tool univrm" : line));
            long now = 0;
            var timing = new StepTiming(() => now);
            using var tool = new SlowTool(ticks => now += ticks);
            JobRunner.Run(job, Rig(), tool, vector.Received, timing);
            Assert.Equal(Even, timing.StepMilliseconds);
        }

        [Fact]
        public void 布を読む道具があれば骨組みの布でなく道具の布だけを書く()
        {
            JobVector vector = VectorFile.Job(Name);
            Job job = Job.Parse(vector.Lines.Select(line => line == "tool off" ? "tool univrm" : line));
            using var tool = new WornTool(job.BoneParents);
            Recording found = JobRunner.Run(job, Rig(), tool, vector.Received);
            Assert.Equal(OwnMesh, found.Arrays.Keys.Where(name => name.StartsWith("mesh/", StringComparison.Ordinal)));
            Assert.Empty(tool.Placed);
        }

        private static ClothedRig Rig() => new(Job.Parse(VectorFile.Job(Name).Lines).BoneParents, Rest);

        private static Recording Run(ClothedRig rig, StepTiming timing)
        {
            JobVector vector = VectorFile.Job(Name);
            return JobRunner.Run(Job.Parse(vector.Lines), rig, null, vector.Received, timing);
        }

        private sealed class WornTool : ClothedRig, ISpringTool
        {
            public WornTool(IReadOnlyList<int> parents)
                : base(parents, Rest)
            {
                SolverMeshes = new[] { "cape" };
                RenderMeshes = Array.Empty<string>();
            }

            public void Reset() => Assert.Empty(Placed);

            public void Adjust(int bone, ReferenceJoint joint) => throw new NotSupportedException();

            public double Advance(double dt) => dt;

            public void Dispose() => Placed.Clear();
        }

        private sealed class SlowTool : ISpringTool
        {
            private readonly Action<long> wait;

            public SlowTool(Action<long> wait)
            {
                this.wait = wait;
            }

            public void Reset() => wait(Stopwatch.Frequency);

            public void Adjust(int bone, ReferenceJoint joint) => wait(Stopwatch.Frequency);

            public double Advance(double dt)
            {
                wait(2 * Stopwatch.Frequency);
                return dt;
            }

            public void Dispose() => wait(0);
        }
    }
}
