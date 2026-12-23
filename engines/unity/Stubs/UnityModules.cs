namespace Unity.Jobs
{
    public readonly struct JobHandle : System.IEquatable<JobHandle>
    {
        public static bool operator ==(JobHandle left, JobHandle right) => left.Equals(right);

        public static bool operator !=(JobHandle left, JobHandle right) => !left.Equals(right);

        public void Complete() => System.GC.KeepAlive(this);

        public bool Equals(JobHandle other) => true;

        public override bool Equals(object? obj) => obj is JobHandle;

        public override int GetHashCode() => 0;
    }
}

namespace Unity.Mathematics
{
    public readonly struct float3
    {
        public float3(float x, float y, float z) => System.GC.KeepAlive((x, y, z));
    }
}

namespace UnityEngine.Profiling
{
    public static class Profiler
    {
        public static long GetTotalAllocatedMemoryLong() => System.GC.GetTotalMemory(false);
    }
}

namespace UnityEngine.Rendering
{
    public enum GraphicsDeviceType
    {
        None = 0,
        Null = 4,
        Direct3D12 = 18,
    }
}

namespace UnityEngine.SceneManagement
{
    public abstract class Scene
    {
    }
}

namespace Unity.Jobs.LowLevel.Unsafe
{
    public static class JobsUtility
    {
        public static int JobWorkerCount { get; set; }
    }
}
