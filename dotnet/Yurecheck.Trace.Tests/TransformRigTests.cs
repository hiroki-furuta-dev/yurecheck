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

        [Theory]
        [InlineData(0.5f, 0.5f, 0.5f, 10.125, 20.5, 30.25)]
        [InlineData(-0.5f, 0.5f, 0.5f, 9.75, 20.125, 29.5)]
        [InlineData(0.5f, -0.5f, 0.5f, 9.75, 19.875, 30.5)]
        public void 布の粒子は根の骨の位置と回転だけで世界座標になり大きさを掛けない(
            float x,
            float y,
            float z,
            double right,
            double up,
            double front)
        {
            var root = new SceneNode("root", 0.0f);
            var hips = new SceneNode("hips", 0.0f, 2.0f)
            {
                position = new Vector3(10.0f, 20.0f, 30.0f),
                rotation = new UnityEngine.Quaternion(x, y, z, 0.5f),
            };
            var owner = new SceneNode("skirt", 7.0f, 2.0f);
            var skin = new SceneSkin(owner, new Vector3(1.0f, 0.375f, 0.0625f), hips);
            root.Attach(new SceneCloth(owner, new Vector3(0.5f, 0.25f, 0.125f), skin), true);
            Assert.Equal(new[] { new Vector3d(right, up, front) }, new TransformRig(root, Bones).SolverVertices("skirt"));
        }

        [Fact]
        public void 根の骨の無い布の粒子は布自身の位置と回転を使い大きさを掛けない()
        {
            var root = new SceneNode("root", 0.0f);
            var owner = new SceneNode("skirt", 7.0f, 2.0f)
            {
                rotation = new UnityEngine.Quaternion(0.5f, 0.5f, 0.5f, 0.5f),
            };
            var skin = new SceneSkin(owner, new Vector3(1.0f, 0.375f, 0.0625f));
            root.Attach(new SceneCloth(owner, new Vector3(0.5f, 0.25f, 0.125f), skin), true);
            Assert.Equal(new[] { new Vector3d(7.125, 0.5, 0.25) }, new TransformRig(root, Bones).SolverVertices("skirt"));
        }

        [Theory]
        [InlineData(true)]
        [InlineData(false)]
        public void 布の表示は骨が動いても二重に変形せず粒子と同じ位置になり素材の結び付きを元に戻す(bool rooted)
        {
            var root = new SceneNode("root", 0.0f);
            var hips = new SceneNode("hips", 0.0f)
            {
                position = new Vector3(10.0f, 20.0f, 30.0f),
                rotation = new UnityEngine.Quaternion(0.5f, 0.5f, 0.5f, 0.5f),
            };
            var owner = new SceneNode("skirt", 7.0f);
            var particle = new Vector3(0.5f, 0.25f, 0.125f);
            var skin = new SceneSkin(owner, particle, rooted ? hips : null) { Joints = new[] { hips } };
            var bound = new[] { Matrix4x4.TRS(new Vector3(0.0f, -1.0f, 0.0f), default, Vector3.one) };
            skin.sharedMesh.bindposes = bound;
            root.Attach(skin, true);
            root.Attach(new SceneCloth(owner, particle, skin), true);
            var rig = new TransformRig(root, Bones);
            Assert.NotEqual(rig.SolverVertices("skirt"), rig.Vertices("skirt"));
            Assert.Equal(rig.SolverVertices("skirt"), rig.RenderVertices("skirt"));
            Assert.Same(bound, skin.sharedMesh.bindposes);
        }

        [Fact]
        public void 受け口を作った後に足した布も一覧と粒子に出る()
        {
            var root = new SceneNode("root", 0.0f);
            root.Attach(new SceneSkin(Skirt, new Vector3(1.0f, 0.375f, 0.0625f)), true);
            var rig = new TransformRig(root, Bones);
            Assert.Empty(rig.SolverMeshes);
            root.Attach(new SceneCloth(Skirt, new Vector3(0.5f, 0.25f, 0.125f)), true);
            Assert.Equal(Shown, rig.SolverMeshes);
            Assert.Equal(Shown, rig.RenderMeshes);
            Assert.Equal(new[] { new Vector3d(2.5, 0.25, 0.125) }, rig.SolverVertices("skirt"));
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
