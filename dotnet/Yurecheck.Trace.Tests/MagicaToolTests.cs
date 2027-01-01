using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Threading;
using MagicaCloth2;
using Unity.Jobs.LowLevel.Unsafe;
using UnityEngine;
using Xunit;
using Yurecheck.Magica;
using Yurecheck.Unity;
using TimeSpan = System.TimeSpan;

namespace Yurecheck.Trace.Tests
{
    [Collection("unity")]
    public sealed class MagicaToolTests : IDisposable
    {
        private const int Workers = 7;
        private const float FixedStep = 0.02f;
        private const float Held = 0.001f * (float)(1.0 / 60.0);

        private static readonly string[] Names = { "hips", "hair", "middle", "tip", "ribbon" };
        private static readonly string[] Builds = { "build hair", "build ribbon" };
        private static readonly string[] Resets = { "reset hair False", "reset ribbon False" };
        private static readonly string[] Changes = { "change hair", "change hair", "change ribbon" };
        private static readonly string[] Started = { "rendering" };
        private static readonly string[] PreparedOrder = { "early", "fixed" };
        private static readonly string[] AdvancedOrder = { "late", "delayed", "rendering" };

        private readonly SceneNode[] bones = Names.Select(name => new SceneNode(name, 0.0f)).ToArray();
        private readonly SceneNode root = new("root", 0.0f);
        private readonly List<string> order = new();

        public MagicaToolTests()
        {
            SceneMagica.Calls.Clear();
            SceneMagica.Born = 0;
            SceneMagica.SelfMode = SelfCollisionConstraint.SelfCollisionMode.None;
            JobsUtility.JobWorkerCount = Workers;
            Time.fixedDeltaTime = FixedStep;
            Listen(name => () => order.Add(name));
            foreach (SceneNode bone in bones)
            {
                root.Attach(bone, true);
            }
        }

        public void Dispose() => Listen(_ => null);

        [Fact]
        public void 登録した道具は鎖ごとに1つ組み立ててから描画後の口を1回呼ぶ()
        {
            SynchronizationContext? before = SynchronizationContext.Current;
            using ISpringTool tool = Made();
            Assert.Same(before, SynchronizationContext.Current);
            Assert.Equal(Builds, SceneMagica.Calls);
            Assert.Equal(Started, order);
            Assert.Equal(60, MagicaManager.Frequency);
            Assert.Null(((SceneObject)bones[3].gameObject).Worn);
            ClothSerializeData data = Data(1);
            Assert.Equal(ClothProcess.ClothType.BoneCloth, data.clothType);
            Assert.Same(bones[1], Assert.Single(data.rootBones));
            Assert.Equal(0.0f, data.rootRotation);
            Assert.Equal(ClothUpdateMode.UnityPhysics, data.updateMode);
            Assert.Equal(CullingSettings.CameraCullingMode.Off, data.cullingSettings.cameraCullingMode);
        }

        [Fact]
        public void 備えは全部の鎖の時刻を固定してから骨を戻す口と固定刻みの口を呼ぶ()
        {
            using ISpringTool tool = Made();
            order.Clear();
            for (int team = 0; team < 2; team++)
            {
                MagicaManager.Team.GetTeamDataRef(team).nowUpdateTime = 5.0f;
            }

            Assert.IsAssignableFrom<IPrepareTool>(tool).Prepare(1.0 / 60.0);
            Assert.Equal(PreparedOrder, order);
            Assert.Equal((float)(1.0 / 60.0), Time.fixedDeltaTime);
            for (int team = 0; team < 2; team++)
            {
                TeamManager.TeamData found = MagicaManager.Team.GetTeamDataRef(team);
                Assert.Equal((0.0f, Held, Held), (found.nowUpdateTime, found.time, found.frameUpdateTime));
            }
        }

        [Fact]
        public void 計算は遅い更新から描画後までの口を順に呼びリセットは姿勢を残さない()
        {
            using ISpringTool tool = Made();
            order.Clear();
            SceneMagica.Calls.Clear();
            Assert.Equal((double)(float)(1.0 / 60.0), tool.Advance(1.0 / 60.0));
            Assert.Equal(AdvancedOrder, order);
            tool.Reset();
            Assert.Equal(Resets, SceneMagica.Calls);
        }

        [Fact]
        public void つまみは骨の属する鎖の設定を変えてから反映を求める()
        {
            using ISpringTool tool = Made();
            SceneMagica.Calls.Clear();
            tool.Adjust(1, Joint(0.25));
            tool.Adjust(3, Joint(0.5));
            tool.Adjust(4, Joint(0.75));
            Assert.Equal(Changes, SceneMagica.Calls);
            ClothSerializeData data = Data(1);
            Assert.Equal(0.5f, data.angleRestorationConstraint.stiffness?.value);
            Assert.Equal(0.125f, data.radius?.value);
            Assert.Equal(0.375f, data.damping?.value);
            Assert.Equal(3.0f, data.gravity);
            Vector3d down = new Vector3d(0.25, -1.0, 0.5).AcrossUnity();
            Assert.Equal(
                (down.X, down.Y, down.Z),
                ((double)data.gravityDirection.x, (double)data.gravityDirection.y, (double)data.gravityDirection.z));
            Assert.Equal(0.75f, Data(4).angleRestorationConstraint.stiffness?.value);
        }

        [Theory]
        [InlineData(297, SelfCollisionConstraint.SelfCollisionMode.None, Workers)]
        [InlineData(298, SelfCollisionConstraint.SelfCollisionMode.None, 0)]
        [InlineData(0, SelfCollisionConstraint.SelfCollisionMode.FullMesh, 0)]
        public void 合わせて300頂点以上か自己衝突なら並列を止め終わりに戻す(int added, object mode, int expected)
        {
            SceneMagica.SelfMode = (SelfCollisionConstraint.SelfCollisionMode)mode;
            for (int index = 0; index < added; index++)
            {
                bones[1].Attach(new SceneNode("leaf", 0.0f), false);
            }

            ISpringTool tool = Made();
            Assert.Equal(expected, JobsUtility.JobWorkerCount);
            Assert.IsAssignableFrom<IPrepareTool>(tool).Prepare(1.0 / 60.0);
            tool.Dispose();
            Assert.Equal(Workers, JobsUtility.JobWorkerCount);
            Assert.Equal(FixedStep, Time.fixedDeltaTime);
        }

        [Theory]
        [InlineData("1 30", true)]
        [InlineData("1 150", true)]
        [InlineData("1 29", false)]
        [InlineData("1 151", false)]
        [InlineData("2 120", false)]
        public void 刻みは30から150ヘルツの1分のnだけを流す(string dt, bool accepted)
        {
            Exception? found = Record.Exception(() => Made(dt).Dispose());
            Assert.Equal(accepted, found is null);
            Assert.True(accepted || found is InvalidDataException);
        }

        [Fact]
        public void つまみの無い仕事と登録の無い道具は直し方を示して拒む()
        {
            var rig = new TransformRig(root, Names);
            var still = Assert.Throws<InvalidDataException>(() => new MagicaTool(Work("magicacloth2_bone", "1 60"), rig));
            Assert.Contains("揺らす骨が分からない", still.Message, StringComparison.Ordinal);
            var absent = Assert.Throws<InvalidDataException>(() => Runner.Registered(Work("physbone", "1 60"), rig));
            Assert.Contains("この Player に無い道具: physbone", absent.Message, StringComparison.Ordinal);
        }

        [Fact]
        public void 道具は組み立てを30秒まで待つ() => Assert.Equal(TimeSpan.FromSeconds(30), MagicaDrive.BuildLimit);

        [Fact]
        public void 終わらない組み立ては時間の上限で止め元の文脈に戻す()
        {
            SynchronizationContext? before = SynchronizationContext.Current;
            Assert.Throws<TimeoutException>(() => BuildPump.Run(() => { }, () => false, TimeSpan.FromMilliseconds(20)));
            Assert.Same(before, SynchronizationContext.Current);
        }

        private static void Listen(Func<string, UpdateMethod?> made)
        {
            MagicaManager.afterEarlyUpdateDelegate = made("early");
            MagicaManager.afterFixedUpdateDelegate = made("fixed");
            MagicaManager.afterLateUpdateDelegate = made("late");
            MagicaManager.afterDelayedDelegate = made("delayed");
            MagicaManager.afterRenderingDelegate = made("rendering");
        }

        private static ReferenceJoint Joint(double stiffness) => new(
            new Vector3d(0.0, 0.0, 0.0),
            RigidPose.Identity.Rotation,
            0.125,
            stiffness,
            3.0,
            new Vector3d(0.25, -1.0, 0.5),
            0.375);

        private static Job Work(string tool, string dt, params int[] knobs)
        {
            string cells = string.Join(' ', Enumerable.Repeat("0000000000000000", 14));
            int[] parents = { -1, 0, 1, 2, 0 };
            return Job.Parse(new[] { "yurecheck.job/1.1.0", "asset x61 00", $"tool {tool}", $"dt {dt}" }
                .Concat(Names.Zip(parents, (name, parent) => $"bone x{Convert.ToHexString(System.Text.Encoding.UTF8.GetBytes(name))} {parent}"))
                .Append("tick")
                .Concat(knobs.Select(bone => $"knob {bone} {cells}")));
        }

        private ISpringTool Made(string dt = "1 60")
        {
            MagicaTool.Register();
            return Runner.Registered(Work("magicacloth2_bone", dt, 3, 1, 4), new TransformRig(root, Names));
        }

        private ClothSerializeData Data(int bone) =>
            (((SceneObject)bones[bone].gameObject).Worn ?? throw new InvalidOperationException()).SerializeData;
    }
}
