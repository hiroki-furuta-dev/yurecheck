using System;
using UnityEngine;
using UniVRM10;

namespace Yurecheck.Trace.Tests
{
    internal sealed class SceneInstance : Vrm10Instance
    {
        private readonly SceneNode root;

        public SceneInstance(SceneNode root)
        {
            this.root = root;
        }

        public override string name
        {
            get => root.name;
            set => root.name = value;
        }

        public override Transform transform => root;

        public override GameObject gameObject => root.gameObject;

        public override Vrm10Runtime Runtime => throw new NotSupportedException();

        public override T GetComponent<T>()
            where T : class => throw new NotSupportedException();

        public override T[] GetComponentsInChildren<T>(bool includeInactive) =>
            root.GetComponentsInChildren<T>(includeInactive);

        public override T[] GetComponentsInChildren<T>() => root.GetComponentsInChildren<T>();
    }
}
