namespace Unity.Jobs
{
    internal readonly struct JobHandle
    {
        public void Complete() => System.GC.KeepAlive(this);
    }
}

namespace Unity.Mathematics
{
    internal readonly struct float3
    {
        public float3(float x, float y, float z)
        {
            this.x = x;
            this.y = y;
            this.z = z;
        }

        public float x { get; }

        public float y { get; }

        public float z { get; }
    }
}

namespace UnityEngine
{
    internal abstract class Cloth : Component
    {
        public abstract Vector3[] vertices { get; }

        public abstract ClothSkinningCoefficient[] coefficients { get; set; }

        public abstract float clothSolverFrequency { get; set; }
    }

    internal struct ClothSkinningCoefficient
    {
        public float maxDistance { get; set; }

        public float collisionSphereDistance { get; set; }
    }
}

namespace UnityEngine.Profiling
{
    internal static class Profiler
    {
        public static System.Func<long> Allocated { get; set; } = () => System.Environment.WorkingSet;

        public static long GetTotalAllocatedMemoryLong() => Allocated();
    }
}

namespace UnityEngine.Rendering
{
    internal enum GraphicsDeviceType
    {
        None,
        Null,
        Direct3D12,
    }
}

namespace UnityEngine.SceneManagement
{
    internal abstract class Scene
    {
    }
}

namespace Unity.Jobs.LowLevel.Unsafe
{
    internal static class JobsUtility
    {
        public static int JobWorkerCount { get; set; }
    }
}
