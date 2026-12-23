using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using UniGLTF;
using UniVRM10;
using UnityEngine;
using Yurecheck.Trace;

namespace Yurecheck.Unity
{
    public static class Runner
    {
        private const string Flag = "-yurecheck";

        [RuntimeInitializeOnLoadMethod(RuntimeInitializeLoadType.AfterSceneLoad)]
        public static void Begin()
        {
            string[] arguments = Environment.GetCommandLineArgs();
            int place = Array.IndexOf(arguments, Flag);
            if (place < 0 || place + 1 >= arguments.Length)
            {
                return;
            }

            string directory = arguments[place + 1];
            string[] failures = Directory.GetFiles(Path.Combine(directory, "jobs"), "*.job")
                .OrderBy(path => path, StringComparer.Ordinal)
                .Select(path => Attempt(directory, path))
                .Where(problem => problem.Length > 0)
                .ToArray();
            File.WriteAllLines(Path.Combine(directory, "failures.txt"), failures);
            Application.Quit(failures.Length == 0 ? 0 : 1);
        }

        private static string Attempt(string directory, string path)
        {
            string name = Path.GetFileNameWithoutExtension(path);
            try
            {
                Flow(directory, name, Job.Parse(File.ReadLines(path)));
                return string.Empty;
            }
            catch (Exception error) when (!(error is OutOfMemoryException))
            {
                return $"{name}: {error}";
            }
        }

        private static void Flow(string directory, string name, Job job)
        {
            byte[] asset = File.ReadAllBytes(Path.Combine(directory, "assets", job.AssetFile));
            if (ArrayBlock.DigestOf(asset) != job.AssetSha256)
            {
                throw new InvalidDataException("素材の SHA-256 が仕事と違う。直し方: 仕事と素材を一緒に書き出し直す");
            }

            using var spring = new Vrm10FastSpringboneRuntimeStandalone();
            Vrm10Instance instance = Vrm10.LoadBytesAsync(
                Glb.WithBinary(asset),
                canLoadVrm0X: false,
                controlRigGenerationOption: ControlRigGenerationOption.None,
                awaitCaller: new ImmediateCaller(),
                springboneRuntime: spring).GetAwaiter().GetResult();
            try
            {
                instance.UpdateType = Vrm10Instance.UpdateTypes.None;
                var rig = new TransformRig(instance.transform, job.BoneNames);
                using ISpringTool? tool = Tool(job, rig, instance);
                TraceWriter.Write(
                    Path.Combine(directory, "results", name),
                    JobRunner.Run(job, rig, tool, Received.For(job)));
            }
            finally
            {
                GameObject.DestroyImmediate(instance.gameObject);
            }
        }

        private static ISpringTool? Tool(Job job, IRig rig, Vrm10Instance instance) => job.Tool switch
        {
            "off" => null,
            "reference" => new ReferenceTool(rig, job),
            "univrm" => new UniVrmTool(instance),
            _ => throw new InvalidDataException($"知らない道具: {job.Tool}。直し方: 受け口と Python の commit をそろえる"),
        };
    }
}
