using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text;
using Xunit;

namespace Yurecheck.Trace.Tests
{
    public class JobTests
    {
        private const int LaterTicks = 3 * 4 * 12 * sizeof(double);
        private const string Name = "job_moving.vectors";
        private const string Unmatched = "道具と鎖の有無が合わない。直し方: 鎖は、reference・anim_dynamics・kawaii の仕事にだけ書く";

        private const string Circular = "骨の親をたどると同じ骨に戻る。直し方: 親をたどると、親の無い骨(親は -1)で必ず終わるようにする";
        private const string Unread = "頂点を読む刻みとメッシュの有無が合わない。直し方: メッシュを書き、読む刻みに check の印を付ける";
        private const string Knobbed = "道具の無い仕事につまみがある。直し方: つまみは、道具を入れた仕事にだけ書く";

        private const string Boneless = "骨が無い。直し方: 骨を1つ以上書く";
        private const string Twins = "同じ種類のメッシュが2つある。直し方: メッシュを種類ごとに1つ書く";

        private static readonly Vector3d[] Rest =
        {
            new Vector3d(0.25, 1.0, 0.5),
            new Vector3d(0.5, 0.25, 0.125),
            new Vector3d(0.125, 0.5, 0.25),
            new Vector3d(0.375, 0.125, 0.5),
        };

        private static readonly string[] Steps = { "reset", "step", "step", "reset", "step", "step" };
        private static readonly string[] KnobSteps = { "reset", "step", "knob 3 9", "step", "reset", "step", "step" };
        private static readonly string[] PreparedSteps =
        {
            "prepare 0", "step 0", "prepare 0", "step 1", "prepare 1", "step 3", "prepare 3", "step 4",
        };

        private static readonly string[] BoneNames = { "根", "left", "up", "front" };
        private static readonly int[] PlacedBones = { 0, 0, 3, 0 };

        [Fact]
        public void 仕事を流した軌跡はPythonの答えと同じバイト列()
        {
            JobVector vector = VectorFile.Job(Name);
            Job job = Job.Parse(vector.Lines);
            var rig = new FakeRig(job.BoneParents, Rest);
            var files = TraceWriter.Files(JobRunner.Run(job, rig, null, vector.Received));
            Assert.Equal(vector.Expect.Keys.Order(), files.Keys.Order());
            Assert.All(
                vector.Expect.Where(file => file.Key.Contains(".json", StringComparison.Ordinal)),
                file => Assert.Equal(Encoding.UTF8.GetString(file.Value), Encoding.UTF8.GetString(files[file.Key])));
            Assert.All(vector.Expect, file => Assert.Equal(file.Value, files[file.Key]));
            Assert.Equal(PlacedBones, rig.Placed);
        }

        [Fact]
        public void 仕事のファイルから素材と刻みと骨を読む()
        {
            Job job = Job.Parse(VectorFile.Job(Name).Lines);
            Assert.Equal("素材.vrm", job.AssetFile);
            Assert.Equal(64, job.AssetSha256.Length);
            Assert.Equal(1.0 / 60.0, job.Dt);
            Assert.Equal(BoneNames, job.BoneNames);
            Assert.Equal(4, job.Ticks.Count);
            Assert.Empty(job.Ticks[0].Poses);
            Assert.True(job.Ticks[1].Teleport && !job.Ticks[1].Reset);
        }

        [Theory]
        [InlineData("univrm")]
        [InlineData("kawaii")]
        [InlineData("unity_cloth")]
        [InlineData("magicacloth2_bone")]
        [InlineData("magicacloth2_mesh")]
        [InlineData("anim_dynamics")]
        [InlineData("chaos_cloth")]
        [InlineData("chiffon")]
        [InlineData("physbone")]
        public void 対象の道具の名前はそのまま読み1文字違えば拒む(string name)
        {
            Assert.Equal(name, Job.Parse(Changed("tool off", "tool " + name)).Tool);
            Assert.Throws<InvalidDataException>(() => Job.Parse(Changed("tool off", "tool " + name + "2")));
        }

        [Theory]
        [InlineData("chaos")]
        [InlineData("PhysBone")]
        [InlineData("magicacloth2")]
        [InlineData("")]
        public void 知らない道具の名前は読む時に拒む(string name)
        {
            var error = Assert.Throws<InvalidDataException>(() => Job.Parse(Changed("tool off", "tool " + name)));
            Assert.Contains($"知らない道具: {name}。直し方: ", error.Message, StringComparison.Ordinal);
        }

        [Fact]
        public void 参照の道具の鎖を根元から順に読む()
        {
            string cells = string.Join(' ', Enumerable.Range(1, 14)
                .Select(value => BitConverter.DoubleToInt64Bits(value).ToString("x16", null)));
            Job job = Job.Parse(Changed("tool off", "tool reference\njoint 2 " + cells));
            Assert.Equal(2, Assert.Single(job.ChainBones));
            Assert.Equal(
                new ReferenceJoint(new Vector3d(1, 2, 3), new Quaterniond(4, 5, 6, 7), 8, 9, 10, new Vector3d(11, 12, 13), 14),
                Assert.Single(job.ChainJoints));
        }

        [Theory]
        [InlineData("reference", false)]
        [InlineData("off", true)]
        [InlineData("univrm", true)]
        [InlineData("chaos_cloth", true)]
        public void 道具と合わない鎖の有無は拒みAnimDynamicsとKawaiiは同じ鎖の有無を通す(string name, bool chained)
        {
            string joint = chained ? "\njoint 2" + string.Concat(Enumerable.Repeat(" 3ff0000000000000", 14)) : string.Empty;
            var error = Assert.Throws<InvalidDataException>(() => Job.Parse(Changed("tool off", "tool " + name + joint)));
            Assert.Equal(Unmatched, error.Message);
            foreach (string free in new[] { "anim_dynamics", "kawaii" })
            {
                Job job = Job.Parse(Changed("tool off", "tool " + free + joint));
                Assert.Equal(chained ? 1 : 0, job.ChainBones.Count);
            }
        }

        [Theory]
        [InlineData("bone x6c656674 0", "bone x6c656674 4", "bone x6c656674 3")]
        [InlineData("bone x6c656674 0", "bone x6c656674 -2", "bone x6c656674 -1")]
        [InlineData("tool off", "tool reference\njoint 4{0}", "tool reference\njoint 3{0}")]
        [InlineData("tool off", "tool reference\njoint -1{0}", "tool reference\njoint 0{0}")]
        [InlineData("tick reset", "tick reset\npose 4{1}", "tick reset\npose 3{1}")]
        [InlineData("tick reset", "tick reset\npose -1{1}", "tick reset\npose 0{1}")]
        [InlineData("tick reset", "knob 4{0}\ntick reset", "knob 3{0}\ntick reset")]
        [InlineData("tick reset", "knob -1{0}\ntick reset", "knob 0{0}\ntick reset")]
        public void 骨の一覧に無い番号は親と鎖と姿勢とつまみのどこにあっても拒む(string before, string after, string sound)
        {
            var error = Assert.Throws<InvalidDataException>(() => Job.Parse(Changed(before, after).Select(Filled)));
            Assert.Equal(
                "骨の番号が 0〜3 の外にある。直し方: 骨の一覧にある番号を書く(親の無い骨の親は -1)",
                error.Message);
            Assert.Equal(4, Job.Parse(Changed(before, sound).Select(Filled).Select(Tooled)).BoneParents.Count);
        }

        [Theory]
        [InlineData("bone xe6a0b9 0", "bone x6c656674 0", "bone x7570 0", "bone x66726f6e74 0")]
        [InlineData("bone xe6a0b9 0", "bone x6c656674 -1", "bone x7570 -1", "bone x66726f6e74 -1")]
        [InlineData("bone xe6a0b9 -1", "bone x6c656674 1", "bone x7570 0", "bone x66726f6e74 0")]
        [InlineData("bone xe6a0b9 -1", "bone x6c656674 0", "bone x7570 0", "bone x66726f6e74 3")]
        [InlineData("bone xe6a0b9 -1", "bone x6c656674 2", "bone x7570 1", "bone x66726f6e74 0")]
        [InlineData("bone xe6a0b9 -1", "bone x6c656674 0", "bone x7570 3", "bone x66726f6e74 2")]
        [InlineData("bone xe6a0b9 -1", "bone x6c656674 2", "bone x7570 3", "bone x66726f6e74 1")]
        [InlineData("bone xe6a0b9 1", "bone x6c656674 2", "bone x7570 0", "bone x66726f6e74 -1")]
        public void 親をたどると同じ骨に戻る仕事は拒む(string root, string left, string up, string front)
        {
            var error = Assert.Throws<InvalidDataException>(() => Job.Parse(Rebone(root, left, up, front)));
            Assert.Equal(Circular, error.Message);
            string[] sound = { "bone xe6a0b9 1", "bone x6c656674 2", "bone x7570 3", "bone x66726f6e74 -1" };
            Assert.Equal(4, Job.Parse(Rebone(sound)).BoneParents.Count);
        }

        [Theory]
        [InlineData("dt 1 60", "dt 1 60\nmesh body x6d")]
        [InlineData("tick reset", "tick reset check")]
        public void 頂点を読む刻みとメッシュの片方だけがある仕事は拒む(string before, string after)
        {
            var error = Assert.Throws<InvalidDataException>(() => Job.Parse(Changed(before, after)));
            Assert.Equal(Unread, error.Message);
        }

        [Fact]
        public void 骨が1本も無い仕事は拒む()
        {
            var lines = VectorFile.Job(Name).Lines.Where(line => !line.StartsWith("bone ", StringComparison.Ordinal));
            var error = Assert.Throws<InvalidDataException>(() => Job.Parse(lines));
            Assert.Equal(Boneless, error.Message);
            string[] least = { "yurecheck.job/1.1.0", "asset x61 a", "tool off", "dt 1 1", "tick" };
            Assert.Equal(Boneless, Assert.Throws<InvalidDataException>(() => Job.Parse(least)).Message);
            foreach (string missing in new[] { "asset x61 a", "dt 1 1", "tick" })
            {
                error = Assert.Throws<InvalidDataException>(() => Job.Parse(least.Where(line => line != missing)));
                Assert.StartsWith("仕事のファイルが途中で終わっている。", error.Message, StringComparison.Ordinal);
            }
        }

        [Theory]
        [InlineData("mesh body x61\nmesh body x62")]
        [InlineData("mesh body x61\nmesh spring x62\nmesh body x63")]
        [InlineData("mesh spring x61\nmesh body x62\nmesh body x63")]
        public void 同じ種類のメッシュが2つ以上ある仕事は拒み種類が違えば同じ名前でも通す(string meshes)
        {
            var error = Assert.Throws<InvalidDataException>(
                () => Job.Parse(Changed("tick reset", meshes + "\ntick reset check")));
            Assert.Equal(Twins, error.Message);
            Job sound = Job.Parse(Changed("tick reset", "mesh body x61\nmesh spring x61\ntick reset check"));
            Assert.Equal(2, sound.Meshes.Count);
        }

        [Fact]
        public void 道具の無い仕事のつまみは拒み道具を入れた仕事では通す()
        {
            string[] lines = Changed("tick reset", "knob 1{0}\ntick reset").Select(Filled).ToArray();
            var error = Assert.Throws<InvalidDataException>(() => Job.Parse(lines));
            Assert.Equal(Knobbed, error.Message);
            Assert.Single(Job.Parse(lines.Select(Tooled)).Ticks, tick => tick.Knobs.Count == 1);
        }

        [Fact]
        public void 同じ名前の骨が2つある仕事は拒む()
        {
            var error = Assert.Throws<InvalidDataException>(
                () => Job.Parse(Changed("bone x6c656674 0", "bone x7570 0")));
            Assert.Equal("同じ名前の骨がある。直し方: 骨の名前を素材の中で1つずつにする", error.Message);
        }

        [Fact]
        public void 道具は姿勢を置いた後にリセットと1刻みを受けて渡した刻みを台帳に書く()
        {
            JobVector vector = VectorFile.Job(Name);
            Job job = Job.Parse(Changed("tool off", "tool univrm"));
            var rig = new FakeRig(job.BoneParents, Rest);
            using var tool = new FakeTool(rig);
            Recording found = JobRunner.Run(job, rig, tool, vector.Received);
            Assert.Equal(Steps, tool.Calls);
            string row = Encoding.UTF8.GetString(found.Ticks[1].Line());
            Assert.Contains("\"inner_dts\":[0.5]", row, StringComparison.Ordinal);
            var files = TraceWriter.Files(found);
            Assert.Equal(vector.Expect["bones/primary.npy"][..^LaterTicks], files["bones/primary.npy"][..^LaterTicks]);
            Assert.NotEqual(vector.Expect["bones/final.npy"], files["bones/final.npy"]);
        }

        [Fact]
        public void 備えの口は毎刻み骨を置く前に仕事の刻みを受け計算は置いた後に来る()
        {
            JobVector vector = VectorFile.Job(Name);
            Job job = Job.Parse(Changed("tool off", "tool magicacloth2_bone"));
            var rig = new FakeRig(job.BoneParents, Rest);
            using var tool = new PreparedTool(rig);
            JobRunner.Run(job, rig, tool, vector.Received);
            Assert.Equal(PreparedSteps, tool.Calls);
            Assert.Equal(Enumerable.Repeat(1.0 / 60.0, 2 * job.Ticks.Count), tool.Steps);
        }

        [Fact]
        public void 処理時間は備えと計算を足し骨を置く時間を含めない()
        {
            JobVector vector = VectorFile.Job(Name);
            Job job = Job.Parse(Changed("tool off", "tool magicacloth2_bone"));
            var rig = new FakeRig(job.BoneParents, Rest);
            using var tool = new PreparedTool(rig);
            var timing = new StepTiming(() => Stopwatch.Frequency * ((16 * rig.Placed.Count) + tool.Spent));
            JobRunner.Run(job, rig, tool, vector.Received, timing);
            Assert.Equal(
                "{\"gpu_ms\":null,\"schema\":\"yurecheck.timing/1.0.0\",\"step_ms\":[4000.0,4000.0,4000.0,4000.0]}\n",
                Encoding.UTF8.GetString(timing.Files()["timing.json"]));
        }

        [Fact]
        public void つまみは姿勢とリセットの後で同じ刻みの計算の前に道具へ渡す()
        {
            JobVector vector = VectorFile.Job(Name);
            string cells = string.Join(' ', Enumerable.Range(1, 14)
                .Select(value => BitConverter.DoubleToInt64Bits(value).ToString("x16", null)));
            string[] lines = vector.Lines.Select(line => line == "tool off" ? "tool univrm" : line).ToArray();
            int second = Array.FindIndex(lines, line => line == "tick teleport");
            Job job = Job.Parse(lines.Take(second + 2).Append("knob 3 " + cells).Concat(lines.Skip(second + 2)));
            var rig = new FakeRig(job.BoneParents, Rest);
            using var tool = new FakeTool(rig);
            JobRunner.Run(job, rig, tool, vector.Received);
            Assert.Equal(KnobSteps, tool.Calls);
        }

        [Fact]
        public void 印の付いた刻みだけで変形した頂点を読み正準の座標で書く()
        {
            JobVector vector = VectorFile.Job(Name);
            Job job = Job.Parse(Changed("dt 1 60", "dt 1 60\nmesh spring x616263").Select(
                line => line == "tick teleport" ? "tick teleport check" : line));
            Recording found = JobRunner.Run(job, new FakeRig(job.BoneParents, Rest), null, vector.Received);
            ArrayBlock block = found.Arrays["check/spring/1"];
            Assert.Equal(
                ArrayBlock.Of(new long[] { 2, 3 }, new[] { -3f, 1f, 0.5f, 0.375f, 1f, 0.5625f }).Digest(),
                block.Digest());
            Assert.Single(found.Arrays.Keys, name => name.StartsWith("check/", StringComparison.Ordinal));
        }

        [Fact]
        public void 仕事と合わない骨と道具は流す前に拒む()
        {
            JobVector vector = VectorFile.Job(Name);
            Job job = Job.Parse(vector.Lines);
            var rig = new FakeRig(job.BoneParents, Rest);
            using var tool = new FakeTool(rig);
            Assert.Throws<ArgumentException>(
                () => JobRunner.Run(job, new FakeRig(job.BoneParents, Rest.Take(3)), null, vector.Received));
            Assert.Throws<ArgumentException>(() => JobRunner.Run(job, rig, tool, vector.Received));
            Assert.Throws<ArgumentException>(
                () => JobRunner.Run(Job.Parse(Changed("tool off", "tool univrm")), rig, null, vector.Received));
            Assert.Empty(rig.Placed);
        }

        [Theory]
        [InlineData("yurecheck.job/1.1.0", "yurecheck.job/1.0.0", "版が違う")]
        [InlineData("dt 1 60", "speed 1 60", "知らない行がある: speed")]
        [InlineData("dt 1 60", "dt 1 0", "途中で終わっている")]
        public void 版の違う仕事と知らない行と足りない仕事は拒む(string before, string after, string problem)
        {
            var error = Assert.Throws<InvalidDataException>(() => Job.Parse(Changed(before, after)));
            Assert.Contains(problem, error.Message, StringComparison.Ordinal);
            Assert.Throws<InvalidDataException>(() => Job.Parse(Array.Empty<string>()));
        }

        [Fact]
        public void 要約は有限でない値を数えて有限の点だけで範囲を取る()
        {
            float[] points = { 1, 2, 3, float.NaN, 9, 9, -1, 5, 0.5f };
            JsonValue found = TraceSummary.Count(
                1,
                3,
                points,
                new[] { new[] { 1.0, double.PositiveInfinity } },
                new[] { points });
            Assert.Equal(
                "{\"bones\":3,\"first_tick\":0,\"frames\":1,\"last_tick\":0,\"nonfinite\":2,"
                + "\"position_max\":[1.0,5.0,3.0],\"position_min\":[-1.0,2.0,0.5]}\n",
                Encoding.UTF8.GetString(found.Line()));
            JsonValue none = TraceSummary.Count(1, 1, points[3..6], Array.Empty<double[]>(), Array.Empty<float[]>());
            Assert.Contains("\"position_max\":null", Encoding.UTF8.GetString(none.Line()), StringComparison.Ordinal);
        }

        private static string Filled(string line) => line
            .Replace("{0}", string.Concat(Enumerable.Repeat(" 3ff0000000000000", 14)), StringComparison.Ordinal)
            .Replace("{1}", string.Concat(Enumerable.Repeat(" 3ff0000000000000", 7)), StringComparison.Ordinal);

        private static string Tooled(string line) => line == "tool off" ? "tool univrm" : line;

        private static IEnumerable<string> Rebone(params string[] bones)
        {
            string[] lines = VectorFile.Job(Name).Lines.ToArray();
            int first = Array.FindIndex(lines, line => line.StartsWith("bone ", StringComparison.Ordinal));
            return lines.Take(first).Concat(bones).Concat(lines.Skip(first + bones.Length));
        }

        private static IEnumerable<string> Changed(string before, string after)
        {
            var lines = VectorFile.Job(Name).Lines;
            Assert.Contains(before, lines);
            return lines.SelectMany(line => (line == before ? after : line).Split('\n'));
        }

        private sealed class PreparedTool : ISpringTool, IPrepareTool
        {
            private readonly FakeRig rig;

            public PreparedTool(FakeRig rig)
            {
                this.rig = rig;
            }

            public List<string> Calls { get; } = new();

            public List<double> Steps { get; } = new();

            public long Spent { get; private set; }

            public void Prepare(double dt)
            {
                Record("prepare", dt);
                Spent += 3;
            }

            public void Reset() => Assert.NotEmpty(Calls);

            public void Adjust(int bone, ReferenceJoint joint) => Assert.NotEmpty(Calls);

            public double Advance(double dt)
            {
                Record("step", dt);
                Spent++;
                return dt;
            }

            public void Dispose() => Calls.Clear();

            private void Record(string call, double dt)
            {
                Calls.Add($"{call} {rig.Placed.Count}");
                Steps.Add(dt);
            }
        }

        private sealed class FakeTool : ISpringTool
        {
            private readonly IRig rig;

            public FakeTool(IRig rig)
            {
                this.rig = rig;
            }

            public List<string> Calls { get; } = new();

            public void Reset() => Calls.Add("reset");

            public void Adjust(int bone, ReferenceJoint joint) => Calls.Add($"knob {bone} {joint.Stiffness}");

            public double Advance(double dt)
            {
                Calls.Add("step");
                rig.Place(1, new RigidPose(new Vector3d(Calls.Count, 0, 0), RigidPose.Identity.Rotation));
                return 0.5;
            }

            public void Dispose() => Calls.Clear();
        }
    }
}
