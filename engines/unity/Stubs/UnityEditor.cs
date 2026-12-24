using System;
using System.Collections.Generic;

namespace UnityEditor
{
    public enum BuildTarget
    {
        None = 0,
        StandaloneWindows64 = 19,
    }

    [Flags]
    public enum BuildOptions
    {
        None = 0,
        StrictMode = 2097152,
    }

    public sealed class BuildPlayerOptions
    {
        public IReadOnlyList<string> scenes { get; set; } = Array.Empty<string>();

        public string locationPathName { get; set; } = string.Empty;

        public BuildTarget target { get; set; }

        public BuildOptions options { get; set; }
    }

    public static class BuildPipeline
    {
        public static Build.Reporting.BuildReport BuildPlayer(BuildPlayerOptions options) =>
            new Build.Reporting.BuildReport(options);
    }

    public static class PlayerSettings
    {
        public static bool runInBackground { get; set; }
    }

    internal static class AssetDatabase
    {
        public static void CreateAsset(UnityEngine.Object asset, string path) => GC.KeepAlive((asset, path));
    }

    public static class EditorApplication
    {
        public static void Exit(int returnValue) => Environment.ExitCode = returnValue;
    }
}

namespace UnityEditor.Build.Reporting
{
    public enum BuildResult
    {
        Unknown,
        Succeeded,
    }

    public sealed class BuildReport
    {
        public BuildReport(BuildPlayerOptions options)
        {
            Options = options;
        }

        public BuildPlayerOptions Options { get; }

        public BuildSummary summary { get; } = new BuildSummary();
    }

    public sealed class BuildSummary
    {
        public BuildResult result { get; }

        public int totalErrors { get; }
    }
}

namespace UnityEditor.SceneManagement
{
    public enum NewSceneSetup
    {
        EmptyScene,
    }

    public static class EditorSceneManager
    {
        public static UnityEngine.SceneManagement.Scene NewScene(NewSceneSetup setup) =>
            throw new NotSupportedException($"{setup}");

        public static bool SaveScene(UnityEngine.SceneManagement.Scene scene, string dstScenePath) =>
            scene != null && dstScenePath != null;
    }
}
