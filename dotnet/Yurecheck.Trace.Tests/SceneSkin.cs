using System;
using System.Linq;
using UnityEngine;

namespace Yurecheck.Trace.Tests
{
    internal sealed class SceneSkin : SkinnedMeshRenderer
    {
        private readonly SceneNode owner;
        private readonly Vector3 point;

        public SceneSkin(SceneNode owner, Vector3 point, Transform? rootBone = null)
        {
            this.owner = owner;
            this.point = point;
            this.rootBone = rootBone;
        }

        public override string name
        {
            get => owner.name;
            set => owner.name = value;
        }

        public override Transform transform => owner;

        public override GameObject gameObject => owner.gameObject;

        public override Transform? rootBone { get; }

        public override Transform[] bones => Joints;

        public override Mesh sharedMesh { get; } = new();

        public override bool updateWhenOffscreen { get; set; }

        public SceneNode[] Joints { get; set; } = Array.Empty<SceneNode>();

        public override void BakeMesh(Mesh mesh, bool useScale) => mesh.vertices = new[]
        {
            Joints.Zip(sharedMesh.bindposes, (joint, bound) => (Joint: joint, Bound: bound)).Aggregate(
                point,
                (found, pair) => owner.worldToLocalMatrix.MultiplyPoint3x4(
                    (Matrix4x4.TRS(pair.Joint.position, pair.Joint.rotation, Vector3.one) * pair.Bound)
                    .MultiplyPoint3x4(found))),
        };

        public override T GetComponent<T>()
            where T : class => throw new NotSupportedException();

        public override T[] GetComponentsInChildren<T>(bool includeInactive) => throw new NotSupportedException();

        public override T[] GetComponentsInChildren<T>() => throw new NotSupportedException();
    }
}
