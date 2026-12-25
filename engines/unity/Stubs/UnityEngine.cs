using System;

namespace UnityEngine
{
    public enum RuntimeInitializeLoadType
    {
        AfterSceneLoad,
    }

    public abstract class Component
    {
        public abstract string name { get; set; }

        public abstract Transform transform { get; }

        public abstract GameObject gameObject { get; }

        public abstract T[] GetComponentsInChildren<T>(bool includeInactive);

        public abstract T[] GetComponentsInChildren<T>();
    }

    public abstract class GameObject
    {
        public abstract string name { get; set; }

        public static void DestroyImmediate(GameObject target) => GC.KeepAlive(target);
    }

    public abstract class MonoBehaviour : Component
    {
    }

    public abstract class Transform : Component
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

    internal sealed class Material : Object
    {
        public Material(Shader shader) => GC.KeepAlive(shader);
    }

    internal abstract class SkinnedMeshRenderer : Component
    {
        public abstract void BakeMesh(Mesh mesh, bool useScale);
    }

    public readonly struct Vector3 : IEquatable<Vector3>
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

        public static bool operator ==(Vector3 left, Vector3 right) => left.Equals(right);

        public static bool operator !=(Vector3 left, Vector3 right) => !left.Equals(right);

        public bool Equals(Vector3 other) => x.Equals(other.x) && y.Equals(other.y) && z.Equals(other.z);

        public override bool Equals(object? obj) => obj is Vector3 other && Equals(other);

        public override int GetHashCode() => HashCode.Combine(x, y, z);
    }

    public readonly struct Quaternion : IEquatable<Quaternion>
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

        public static bool operator ==(Quaternion left, Quaternion right) => left.Equals(right);

        public static bool operator !=(Quaternion left, Quaternion right) => !left.Equals(right);

        public bool Equals(Quaternion other) => x.Equals(other.x) && y.Equals(other.y) && z.Equals(other.z) && w.Equals(other.w);

        public override bool Equals(object? obj) => obj is Quaternion other && Equals(other);

        public override int GetHashCode() => HashCode.Combine(x, y, z, w);
    }

    [AttributeUsage(AttributeTargets.Method)]
    public sealed class RuntimeInitializeOnLoadMethodAttribute : Attribute
    {
        public RuntimeInitializeOnLoadMethodAttribute(RuntimeInitializeLoadType loadType)
        {
            LoadType = loadType;
        }

        public RuntimeInitializeLoadType LoadType { get; }
    }

    public static class Application
    {
        public static bool isBatchMode { get; }

        public static string unityVersion { get; } = string.Empty;

        public static string dataPath { get; } = string.Empty;

        public static string streamingAssetsPath { get; } = string.Empty;

        public static void Quit(int exitCode) => Environment.ExitCode = exitCode;
    }

    public static class Debug
    {
        public static void Log(object message) => GC.KeepAlive(message);
    }

    public static class SystemInfo
    {
        public static Rendering.GraphicsDeviceType graphicsDeviceType { get; }

        public static string graphicsDeviceName { get; } = string.Empty;

        public static string graphicsDeviceVersion { get; } = string.Empty;

        public static string processorType { get; } = string.Empty;

        public static string operatingSystem { get; } = string.Empty;
    }
}
