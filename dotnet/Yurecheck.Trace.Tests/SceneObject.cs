using System;
using UnityEngine;

namespace Yurecheck.Trace.Tests
{
    internal sealed class SceneObject : GameObject
    {
        public SceneObject(string name)
        {
            this.name = name;
        }

        public override string name { get; set; }

        public SceneMagica? Worn { get; private set; }

        public Func<Component>? Sewn { get; set; }

        public override T AddComponent<T>()
        {
            if (Sewn is not null)
            {
                return Sewn() as T ?? throw new NotSupportedException();
            }

            Worn = new SceneMagica(name);
            return Worn as T ?? throw new NotSupportedException();
        }
    }
}
