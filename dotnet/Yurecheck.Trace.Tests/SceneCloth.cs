using System;
using System.Linq;
using UnityEngine;

namespace Yurecheck.Trace.Tests
{
    internal sealed class SceneCloth : Cloth
    {
        private readonly SceneNode owner;
        private readonly SceneSkin? skin;

        public SceneCloth(SceneNode owner, Vector3 particle, SceneSkin? skin = null)
        {
            this.owner = owner;
            this.skin = skin;
            vertices = new[] { particle };
        }

        public override string name
        {
            get => owner.name;
            set => owner.name = value;
        }

        public override Transform transform => owner;

        public override GameObject gameObject => throw new NotSupportedException();

        public override Vector3[] vertices { get; }

        public override ClothSkinningCoefficient[] coefficients { get; set; } =
            Enumerable.Repeat(new ClothSkinningCoefficient { maxDistance = 0.5f }, 20).ToArray();

        public override float clothSolverFrequency { get; set; } = 120.0f;

        public Action<SceneCloth>? Removed { get; set; }

        public override T? GetComponent<T>()
            where T : class => skin as T;

        public override T[] GetComponentsInChildren<T>(bool includeInactive) => throw new NotSupportedException();

        public override T[] GetComponentsInChildren<T>() => throw new NotSupportedException();

        protected override void Destroyed() => Removed?.Invoke(this);
    }
}
