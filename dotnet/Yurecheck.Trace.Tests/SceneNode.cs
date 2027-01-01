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
        private readonly float scale;

        public SceneNode(string name, float shift, float scale = 1.0f)
        {
            this.name = name;
            this.scale = scale;
            position = new Vector3(shift, 0.0f, 0.0f);
            gameObject = new SceneObject(name);
            this.shift = shift;
            parts.Add((this, true));
        }

        public override string name { get; set; }

        public override Transform transform => this;

        public override GameObject gameObject { get; }

        public override Vector3 localPosition { get; set; }

        public override UnityEngine.Quaternion localRotation { get; set; }

        public override Vector3 position { get; set; }

        public override UnityEngine.Quaternion rotation { get; set; }

        public override Matrix4x4 worldToLocalMatrix
        {
            get
            {
                var back = new UnityEngine.Quaternion(-rotation.x, -rotation.y, -rotation.z, rotation.w);
                Vector3 origin = back * new Vector3(-position.x, -position.y, -position.z);
                float shrunk = 1.0f / scale;
                return Matrix4x4.TRS(
                    new Vector3(origin.x * shrunk, origin.y * shrunk, origin.z * shrunk),
                    back,
                    new Vector3(shrunk, shrunk, shrunk));
            }
        }

        public void Attach(Component part, bool active) => parts.Add((part, active));

        public void Detach(Component part) => parts.RemoveAll(entry => entry.Part == part);

        public override Vector3 TransformPoint(Vector3 position) =>
            new Vector3((position.x * scale) + shift, position.y * scale, position.z * scale);

        public override T GetComponent<T>()
            where T : class => throw new NotSupportedException();

        public override T[] GetComponentsInChildren<T>(bool includeInactive) =>
            parts.Where(entry => entry.Active || includeInactive).Select(entry => entry.Part).OfType<T>().ToArray();

        public override T[] GetComponentsInChildren<T>() => GetComponentsInChildren<T>(false);
    }
}
