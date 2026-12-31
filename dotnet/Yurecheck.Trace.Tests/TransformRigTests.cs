using System;
using UnityEngine;
using Xunit;
using Yurecheck.Unity;

namespace Yurecheck.Trace.Tests
{
    public class TransformRigTests
    {
        private static readonly SceneNode Skirt = new("skirt", 2.0f);
        private static readonly SceneNode Cape = new("cape", 4.0f);
        private static readonly string[] Worn = { "cape", "skirt" };
        private static readonly string[] Shown = { "skirt" };
        private static readonly string[] Bones = { "root" };

        [Fact]
        public void 布は止まっているものも含めて名前の順に並び表示は見た目のある布だけになる()
        {
            TransformRig rig = Dressed();
            Assert.Equal(Worn, rig.SolverMeshes);
            Assert.Equal(Shown, rig.RenderMeshes);
        }

        [Fact]
        public void 布の粒子と表示は持ち主の変換を通したUnityの世界座標になる()
        {
            TransformRig rig = Dressed();
            Assert.Equal(new[] { new Vector3d(2.5, 0.25, 0.125) }, rig.SolverVertices("skirt"));
            Assert.Equal(new[] { new Vector3d(4.75, 0.5, 0.25) }, rig.SolverVertices("cape"));
            Assert.Equal(new[] { new Vector3d(3.0, 0.375, 0.0625) }, rig.RenderVertices("skirt"));
        }

        [Fact]
        public void 布の無いアバターは布の一覧が空になる()
        {
            var root = new SceneNode("root", 0.0f);
            root.Attach(new SceneSkin(Skirt, new Vector3(1.0f, 0.375f, 0.0625f)), true);
            var rig = new TransformRig(root, Array.Empty<string>());
            Assert.Empty(rig.SolverMeshes);
            Assert.Empty(rig.RenderMeshes);
        }

        private static TransformRig Dressed()
        {
            var root = new SceneNode("root", 0.0f);
            root.Attach(new SceneCloth(Skirt, new Vector3(0.5f, 0.25f, 0.125f)), true);
            root.Attach(new SceneSkin(Skirt, new Vector3(1.0f, 0.375f, 0.0625f)), true);
            root.Attach(new SceneCloth(Cape, new Vector3(0.75f, 0.5f, 0.25f)), false);
            return new TransformRig(root, Bones);
        }
    }
}
