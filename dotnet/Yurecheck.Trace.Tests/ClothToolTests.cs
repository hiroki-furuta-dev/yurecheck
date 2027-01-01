using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Threading.Tasks;
using UnityEngine;
using Xunit;
using Yurecheck.Unity;
using Yurecheck.UnityCloth;

namespace Yurecheck.Trace.Tests
{
    [Collection("unity")]
    public sealed class ClothToolTests : IDisposable
    {
        private const float FixedStep = 0.02f;
        private const float Step = (float)(1.0 / 60.0);

        private static readonly string[] Lines =
        {
            "yurecheck.job/1.1.0", "asset x61 00", "tool unity_cloth", "dt 1 60", "bone x726f6f74 -1", "tick",
        };

        private static readonly string[] Names = { "root" };
        private static readonly string[] Remade = { "sew", "remove", "frame", "sew", "frame" };
        private static readonly string[] Waited = { "frame" };
        private static readonly int[] Pins = { 0, 3 };

        private readonly SceneNode root = new("root", 0.0f);
        private readonly SceneNode owner = new("yrcf", 0.0f);
        private readonly SceneSkin skin;
        private readonly List<string> order = new();
        private SceneCloth? worn;

        public ClothToolTests()
        {
            skin = new SceneSkin(owner, new Vector3(0.5f, 0.25f, 0.125f));
            root.Attach(skin, true);
            ((SceneObject)owner.gameObject).Sewn = Sew;
            Time.fixedDeltaTime = FixedStep;
            Time.captureDeltaTime = 0.0f;
            Awaitable.Frames = () =>
            {
                order.Add("frame");
                Time.deltaTime = Time.captureDeltaTime;
                return Task.CompletedTask;
            };
            ClothTool.Register();
        }

        public void Dispose() => Awaitable.Frames = () => Task.CompletedTask;

        [Fact]
        public void 登録した道具は見えなくても計算する布を作り上端の両端だけを留める()
        {
            using ISpringTool tool = Made();
            SceneCloth cloth = Assert.IsType<SceneCloth>(worn);
            Assert.True(skin.updateWhenOffscreen);
            Assert.Equal(960.0f, cloth.clothSolverFrequency);
            Assert.Equal(Pins, Enumerable.Range(0, 20).Where(index => cloth.coefficients[index].maxDistance == 0.0f));
            Assert.All(
                cloth.coefficients.Where((_, index) => !Pins.Contains(index)),
                found => Assert.Equal(float.MaxValue, found.maxDistance));
        }

        [Fact]
        public async Task リセットの刻みは布の無いフレームを1つ挟んで作り直し続く刻みは1フレームだけ待つ()
        {
            using ISpringTool tool = Made();
            SceneCloth? first = worn;
            IFrameTool framed = Assert.IsAssignableFrom<IFrameTool>(tool);
            tool.Reset();
            await framed.Frame(1.0 / 60.0).ConfigureAwait(true);
            Assert.Equal(Remade, order);
            Assert.NotSame(first, worn);
            Assert.Equal((Step, Step), (Time.captureDeltaTime, Time.fixedDeltaTime));
            Assert.Equal((double)Step, tool.Advance(1.0 / 60.0));
            order.Clear();
            await framed.Frame(1.0 / 60.0).ConfigureAwait(true);
            Assert.Equal(Waited, order);
        }

        [Fact]
        public async Task 終わりに時計の設定を元へ戻す()
        {
            ISpringTool tool = Made();
            await Assert.IsAssignableFrom<IFrameTool>(tool).Frame(1.0 / 60.0).ConfigureAwait(true);
            tool.Dispose();
            Assert.Equal((0.0f, FixedStep), (Time.captureDeltaTime, Time.fixedDeltaTime));
        }

        [Fact]
        public void 布の無い素材と骨のつまみは直し方を示して拒む()
        {
            using ISpringTool tool = Made();
            var joint = new ReferenceJoint(default, RigidPose.Identity.Rotation, 0.0, 1.0, 0.0, default, 0.0);
            var knob = Assert.Throws<InvalidDataException>(() => tool.Adjust(0, joint));
            Assert.Contains("つまみは渡せない", knob.Message, StringComparison.Ordinal);
            var bare = new TransformRig(new SceneNode("root", 0.0f), Names);
            var absent = Assert.Throws<InvalidDataException>(() => Runner.Registered(Work(), bare));
            Assert.Contains("布のメッシュ yrcf が無い", absent.Message, StringComparison.Ordinal);
        }

        private static Job Work() =>
            Job.Parse(Lines);

        private ISpringTool Made() => Runner.Registered(Work(), new TransformRig(root, Names));

        private SceneCloth Sew()
        {
            order.Add("sew");
            worn = new SceneCloth(owner, default, skin)
            {
                Removed = cloth =>
                {
                    order.Add("remove");
                    root.Detach(cloth);
                },
            };
            root.Attach(worn, true);
            return worn;
        }
    }
}
