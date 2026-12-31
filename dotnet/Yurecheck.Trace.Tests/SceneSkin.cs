using System;
using UnityEngine;

namespace Yurecheck.Trace.Tests
{
    internal sealed class SceneSkin : SkinnedMeshRenderer
    {
        private readonly SceneNode owner;
        private readonly Vector3 point;

        public SceneSkin(SceneNode owner, Vector3 point)
        {
            this.owner = owner;
            this.point = point;
        }

        public override string name
        {
            get => owner.name;
            set => owner.name = value;
        }

        public override Transform transform => owner;

        public override GameObject gameObject => throw new NotSupportedException();

        public override void BakeMesh(Mesh mesh, bool useScale) => mesh.vertices = new[] { point };

        public override T[] GetComponentsInChildren<T>(bool includeInactive) => throw new NotSupportedException();

        public override T[] GetComponentsInChildren<T>() => throw new NotSupportedException();
    }
}
