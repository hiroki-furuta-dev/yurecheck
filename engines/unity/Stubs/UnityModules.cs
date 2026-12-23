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
