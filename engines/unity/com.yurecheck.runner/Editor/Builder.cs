using System;
using UnityEditor;
using UnityEditor.Build.Reporting;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.SceneManagement;

namespace Yurecheck.Unity
{
    public static class Builder
    {
        private const string Flag = "-yurecheckPlayer";
        private const string ScenePath = "Assets/Empty.unity";
        private const string MaterialPath = "Assets/Resources/Standard.mat";

        public static void Build()
        {
            string[] arguments = Environment.GetCommandLineArgs();
            int place = Array.IndexOf(arguments, Flag);
            if (place < 0 || place + 1 >= arguments.Length)
            {
                throw new ArgumentException($"Player の書き先が無い。直し方: {Flag} <exe のパス> を付けて起動する");
            }

            AssetDatabase.CreateAsset(new Material(Shader.Find("Standard")), MaterialPath);
            Scene scene = EditorSceneManager.NewScene(NewSceneSetup.EmptyScene);
            EditorSceneManager.SaveScene(scene, ScenePath);
            PlayerSettings.runInBackground = true;
            BuildReport report = BuildPipeline.BuildPlayer(new BuildPlayerOptions
            {
                scenes = new[] { ScenePath },
                locationPathName = arguments[place + 1],
                target = BuildTarget.StandaloneWindows64,
                options = BuildOptions.StrictMode,
            });
            Debug.Log($"yurecheck: build {report.summary.result}, errors {report.summary.totalErrors}");
            EditorApplication.Exit(report.summary.result == BuildResult.Succeeded ? 0 : 1);
        }
    }
}
