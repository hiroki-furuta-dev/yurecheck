using System;

namespace UnityEngine
{
    internal sealed class Material : Object
    {
        public Material(Shader shader) => GC.KeepAlive(shader);
    }
}
