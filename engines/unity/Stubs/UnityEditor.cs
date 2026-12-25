using System;
using System.Collections.Generic;

namespace UnityEditor
{
    internal enum BuildTarget
    {
        None,
        StandaloneWindows64,
    }

    internal enum BuildOptions
    {
        None,
        StrictMode,
    }

    internal sealed class BuildPlayerOptions
    {
        public IReadOnlyList<string> scenes { get; set; } = Array.Empty<string>();

        public string locationPathName { get; set; } = string.Empty;

        public BuildTarget target { get; set; }

        public BuildOptions options { get; set; }
    }

    internal static class BuildPipeline
    {
        public static Build.Reporting.BuildReport BuildPlayer(BuildPlayerOptions options) =>
            new Build.Reporting.BuildReport(options);
    }

    internal static class PlayerSettings
    {
        public static bool runInBackground { get; set; }
    }

    internal static class AssetDatabase
    {
        public static void CreateAsset(UnityEngine.Object asset, string path) => GC.KeepAlive((asset, path));
    }

    internal static class EditorApplication
    {
        public static void Exit(int returnValue) => Environment.ExitCode = returnValue;
    }
}

namespace UnityEditor.Build.Reporting
{
    internal enum BuildResult
    {
        Unknown,
        Succeeded,
    }

    internal sealed class BuildReport
    {
        public BuildReport(BuildPlayerOptions options)
        {
            Options = options;
        }

        public BuildPlayerOptions Options { get; }

        public BuildSummary summary { get; } = new BuildSummary();
    }

    internal sealed class BuildSummary
    {
        public BuildResult result { get; }

        public int totalErrors { get; }
    }
}

namespace UnityEditor.SceneManagement
{
    internal enum NewSceneSetup
    {
        EmptyScene,
    }

    internal static class EditorSceneManager
    {
        public static UnityEngine.SceneManagement.Scene NewScene(NewSceneSetup setup) =>
            throw new NotSupportedException($"{setup}");

        public static bool SaveScene(UnityEngine.SceneManagement.Scene scene, string dstScenePath) =>
            throw new NotSupportedException($"{scene} {dstScenePath}");
    }
}
