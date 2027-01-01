using System;

namespace UnityEngine
{
    internal enum RuntimeInitializeLoadType
    {
        AfterSceneLoad,
        BeforeSceneLoad,
    }

    internal abstract class Component
    {
        public abstract string name { get; set; }

        public abstract Transform transform { get; }

        public abstract GameObject gameObject { get; }

        public abstract T? GetComponent<T>()
            where T : class;

        public abstract T[] GetComponentsInChildren<T>(bool includeInactive);

        public abstract T[] GetComponentsInChildren<T>();
    }

    internal abstract class GameObject
    {
        public abstract string name { get; set; }

        public abstract T AddComponent<T>()
            where T : Component;

        public static void DestroyImmediate(GameObject target) => GC.KeepAlive(target);
    }

    internal abstract class MonoBehaviour : Component
    {
    }

    internal abstract class Transform : Component
    {
        public abstract Vector3 localPosition { get; set; }

        public abstract Quaternion localRotation { get; set; }

        public abstract Vector3 position { get; set; }

        public abstract Quaternion rotation { get; set; }

        public abstract Vector3 TransformPoint(Vector3 position);
    }

    internal class Object
    {
        public static void DestroyImmediate(Object target) => GC.KeepAlive(target);
    }

    internal sealed class Mesh : Object
    {
        public Vector3[] vertices { get; set; } = Array.Empty<Vector3>();
    }

    internal abstract class Shader : Object
    {
        public static Shader Find(string name) => throw new NotSupportedException(name);
    }

    internal abstract class SkinnedMeshRenderer : Component
    {
        public abstract Transform? rootBone { get; }

        public abstract void BakeMesh(Mesh mesh, bool useScale);
    }

    internal readonly struct Vector3
    {
        public Vector3(float x, float y, float z)
        {
            this.x = x;
            this.y = y;
            this.z = z;
        }

        public float x { get; }

        public float y { get; }

        public float z { get; }

        public static Vector3 operator +(Vector3 a, Vector3 b) => new Vector3(a.x + b.x, a.y + b.y, a.z + b.z);
    }

    internal readonly struct Quaternion
    {
        public Quaternion(float x, float y, float z, float w)
        {
            this.x = x;
            this.y = y;
            this.z = z;
            this.w = w;
        }

        public float x { get; }

        public float y { get; }

        public float z { get; }

        public float w { get; }

        public static Vector3 operator *(Quaternion rotation, Vector3 point)
        {
            Vector3 half = rotation.Across(point);
            Vector3 turned = half + half;
            float w = rotation.w;
            return point + new Vector3(w * turned.x, w * turned.y, w * turned.z) + rotation.Across(turned);
        }

        private Vector3 Across(Vector3 point) => new Vector3(
            (y * point.z) - (z * point.y),
            (z * point.x) - (x * point.z),
            (x * point.y) - (y * point.x));
    }

    internal static class Time
    {
        public static float fixedDeltaTime { get; set; }
    }

    [AttributeUsage(AttributeTargets.Method)]
    internal sealed class RuntimeInitializeOnLoadMethodAttribute : Attribute
    {
        public RuntimeInitializeOnLoadMethodAttribute(RuntimeInitializeLoadType loadType)
        {
            LoadType = loadType;
        }

        public RuntimeInitializeLoadType LoadType { get; }
    }

    internal static class Application
    {
        public static bool isBatchMode { get; }

        public static string unityVersion { get; } = string.Empty;

        public static string dataPath { get; set; } = string.Empty;

        public static string streamingAssetsPath { get; set; } = string.Empty;

        public static void Quit(int exitCode) => Environment.ExitCode = exitCode;
    }

    internal static class Debug
    {
        public static void Log(object message) => GC.KeepAlive(message);
    }

    internal static class SystemInfo
    {
        public static Rendering.GraphicsDeviceType graphicsDeviceType { get; }

        public static string graphicsDeviceName { get; } = string.Empty;

        public static string graphicsDeviceVersion { get; } = string.Empty;

        public static string processorType { get; } = string.Empty;

        public static string operatingSystem { get; } = string.Empty;
    }
}
