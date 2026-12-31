using System;
using System.Collections.Generic;
using System.Linq;
using UnityEngine;

namespace Yurecheck.Trace.Tests
{
    internal sealed class SceneNode : Transform
    {
        private readonly List<(Component Part, bool Active)> parts = new();
        private readonly float shift;

        public SceneNode(string name, float shift)
        {
            this.name = name;
            this.shift = shift;
            parts.Add((this, true));
        }

        public override string name { get; set; }

        public override Transform transform => this;

        public override GameObject gameObject => throw new NotSupportedException();

        public override Vector3 localPosition { get; set; }

        public override UnityEngine.Quaternion localRotation { get; set; }

        public override Vector3 position { get; set; }

        public override UnityEngine.Quaternion rotation { get; set; }

        public void Attach(Component part, bool active) => parts.Add((part, active));

        public override Vector3 TransformPoint(Vector3 position) =>
            new Vector3(position.x + shift, position.y, position.z);

        public override T[] GetComponentsInChildren<T>(bool includeInactive) =>
            parts.Where(entry => entry.Active || includeInactive).Select(entry => entry.Part).OfType<T>().ToArray();

        public override T[] GetComponentsInChildren<T>() => GetComponentsInChildren<T>(false);
    }
}
