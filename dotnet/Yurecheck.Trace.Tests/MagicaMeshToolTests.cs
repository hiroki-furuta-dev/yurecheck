using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using MagicaCloth2;
using Unity.Jobs.LowLevel.Unsafe;
using Unity.Mathematics;
using UnityEngine;
using Xunit;
using Yurecheck.Magica;
using Yurecheck.Unity;

namespace Yurecheck.Trace.Tests
{
    [Collection("unity")]
    public sealed class MagicaMeshToolTests : IDisposable
    {
        private const int Workers = 7;
        private const int Sheet = 20;
        private const int Start = 3;

        private static readonly string[] Lines =
        {
            "yurecheck.job/1.1.0", "asset x61 00", "tool magicacloth2_mesh", "dt 1 60", "bone x726f6f74 -1", "tick",
        };

        private static readonly string[] Names = { "root" };
        private static readonly string[] Worn = { "yrcf" };
        private static readonly string[] Builds = { "build yrcf" };
        private static readonly string[] Resets = { "reset yrcf False" };
        private static readonly string[] Driven = { "rendering", "early", "fixed", "late", "delayed", "rendering" };
        private static readonly int[] Pins = { 0, 3 };
        private static readonly Vector3d[] Particles = { new(0.5, 0.25, 0.125), new(-0.5, 0.75, 0.375) };
        private static readonly Vector3d[] Shown = { new(0.5, 0.25, 0.125) };

        private readonly SceneNode root = new("root", 0.0f);
        private readonly SceneNode owner = new("yrcf", 0.0f);
        private readonly SceneSkin skin;
        private readonly List<string> order = new();

        public MagicaMeshToolTests()
        {
            SceneMagica.Calls.Clear();
            SceneMagica.Born = 0;
            SceneMagica.SelfMode = SelfCollisionConstraint.SelfCollisionMode.None;
            JobsUtility.JobWorkerCount = Workers;
            skin = new SceneSkin(owner, new Vector3(0.5f, 0.25f, 0.125f));
            skin.sharedMesh.vertices = new Vector3[Sheet];
            root.Attach(skin, true);
            Listen(name => () => order.Add(name));
            MagicaMeshTool.Register();
        }

        public void Dispose() => Listen(_ => null);

        [Fact]
        public void 登録した道具は布のメッシュを1つ組み立て上端の両端だけを留める()
        {
            using ISpringTool tool = Made();
            Assert.Equal(Builds, SceneMagica.Calls);
            SceneMagica cloth = Sewn();
            ClothSerializeData data = cloth.SerializeData;
            Assert.Equal(ClothProcess.ClothType.MeshCloth, data.clothType);
            Assert.Same(skin, Assert.Single(data.sourceRenderers));
            Assert.Empty(data.rootBones);
            Assert.Equal(ClothUpdateMode.UnityPhysics, data.updateMode);
            Assert.Equal(CullingSettings.CameraCullingMode.Off, data.cullingSettings.cameraCullingMode);
            Assert.Equal((9.81f, 0.0f), (data.gravity, data.stablizationTimeAfterReset));
            VertexAttribute[] kinds = Assert.Single(cloth.GetSerializeData2().vertexAttributeList);
            Assert.Equal(Sheet, kinds.Length);
            Assert.Equal(
                Pins,
                Enumerable.Range(0, Sheet).Where(index => kinds[index].Value == VertexAttribute.Fixed.Value));
            Assert.Equal(Sheet - Pins.Length, kinds.Count(kind => kind.Value == VertexAttribute.Move.Value));
        }

        [Fact]
        public void 布の1刻みは鎖と同じ口を同じ順に1回ずつ呼ぶ()
        {
            using ISpringTool tool = Made();
            SceneMagica.Calls.Clear();
            Assert.IsAssignableFrom<IPrepareTool>(tool).Prepare(1.0 / 60.0);
            tool.Reset();
            Assert.Equal((double)(float)(1.0 / 60.0), tool.Advance(1.0 / 60.0));
            Assert.Equal(Driven, order);
            Assert.Equal(Resets, SceneMagica.Calls);
        }

        [Fact]
        public void 粒子は計算の配列のこの布の区間から読み表示は焼いたメッシュから読む()
        {
            using ISpringTool tool = Made();
            IClothRig worn = Assert.IsAssignableFrom<IClothRig>(tool);
            MagicaManager.Team.GetTeamDataRef(0).particleChunk = new DataChunk(Start, Particles.Length);
            for (int index = 0; index < Particles.Length; index++)
            {
                Vector3d point = Particles[index];
                MagicaManager.Simulation.oldPosArray[Start + index] =
                    new float3((float)point.X, (float)point.Y, (float)point.Z);
            }

            Assert.Equal(Worn, worn.SolverMeshes);
            Assert.Equal(Worn, worn.RenderMeshes);
            Assert.Equal(Particles.Select(Parts), worn.SolverVertices("yrcf").Select(Parts));
            Assert.Equal(Shown.Select(Parts), worn.RenderVertices("yrcf").Select(Parts));
            Assert.Equal(Shown.Select(Parts), worn.Vertices("yrcf").Select(Parts));
        }

        [Fact]
        public void 骨の姿勢は骨組みへそのまま渡す()
        {
            using ISpringTool tool = Made();
            IClothRig worn = Assert.IsAssignableFrom<IClothRig>(tool);
            worn.Place(0, new RigidPose(Particles[0], RigidPose.Identity.Rotation));
            root.position = new Vector3(0.0f, 2.0f, 0.0f);
            Assert.Equal(1, worn.Count);
            Assert.Equal(Parts(Particles[0]), Parts(worn.Local(0).Position));
            Assert.Equal((0.0, 2.0, 0.0), Parts(worn.World(0).Position));
        }

        [Theory]
        [InlineData(299, Workers)]
        [InlineData(300, 0)]
        public void 布の頂点が300以上なら並列を止め終わりに戻す(int vertices, int expected)
        {
            skin.sharedMesh.vertices = new Vector3[vertices];
            ISpringTool tool = Made();
            Assert.Equal(expected, JobsUtility.JobWorkerCount);
            tool.Dispose();
            Assert.Equal(Workers, JobsUtility.JobWorkerCount);
        }

        [Fact]
        public void 布の無い素材と骨のつまみは直し方を示して拒む()
        {
            using ISpringTool tool = Made();
            var joint = new ReferenceJoint(default, RigidPose.Identity.Rotation, 0.0, 1.0, 0.0, default, 0.0);
            var knob = Assert.Throws<InvalidDataException>(() => tool.Adjust(0, joint));
            Assert.Contains("つまみは渡せない", knob.Message, StringComparison.Ordinal);
            var bare = new TransformRig(new SceneNode("root", 0.0f), Names);
            var absent = Assert.Throws<InvalidDataException>(() => Runner.Registered(Job.Parse(Lines), bare));
            Assert.Contains("布のメッシュ yrcf が無い", absent.Message, StringComparison.Ordinal);
        }

        private static (double X, double Y, double Z) Parts(Vector3d point) => (point.X, point.Y, point.Z);

        private static void Listen(Func<string, UpdateMethod?> made)
        {
            MagicaManager.afterEarlyUpdateDelegate = made("early");
            MagicaManager.afterFixedUpdateDelegate = made("fixed");
            MagicaManager.afterLateUpdateDelegate = made("late");
            MagicaManager.afterDelayedDelegate = made("delayed");
            MagicaManager.afterRenderingDelegate = made("rendering");
        }

        private ISpringTool Made() => Runner.Registered(Job.Parse(Lines), new TransformRig(root, Names));

        private SceneMagica Sewn() =>
            ((SceneObject)owner.gameObject).Worn ?? throw new InvalidOperationException();
    }
}
