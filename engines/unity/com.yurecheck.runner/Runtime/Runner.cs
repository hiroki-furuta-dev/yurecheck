using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Threading.Tasks;
using UniGLTF;
using UniVRM10;
using UnityEngine;
using UnityEngine.Profiling;
using Yurecheck.Trace;

namespace Yurecheck.Unity
{
    public static class Runner
    {
        private const string Flag = "-yurecheck";

        private static readonly Dictionary<string, Func<Job, TransformRig, ISpringTool>> Factories =
            new Dictionary<string, Func<Job, TransformRig, ISpringTool>>();

        internal static Dictionary<string, Assembly> Sources { get; } = new Dictionary<string, Assembly>();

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
            Run(directory);
        }

        internal static async void Run(string directory)
        {
            var usage = new List<string>();
            var failures = new List<string>();
            string[] jobs = Directory.GetFiles(Path.Combine(directory, "jobs"), "*.job");
            foreach (string path in jobs.OrderBy(name => name, StringComparer.Ordinal))
            {
                await Measured(directory, path, usage, failures).ConfigureAwait(true);
            }

            File.WriteAllLines(Path.Combine(directory, "failures.txt"), failures);
            File.WriteAllLines(Path.Combine(directory, "usage.tsv"), usage);
            Application.Quit(failures.Count == 0 ? 0 : 1);
        }

        internal static void Register(string name, Assembly source, Func<Job, TransformRig, ISpringTool> factory)
        {
            Factories[name] = factory;
            Sources[name] = source;
        }

        internal static ISpringTool Registered(Job job, TransformRig rig) =>
            Factories.TryGetValue(job.Tool, out Func<Job, TransformRig, ISpringTool>? factory)
                ? factory(job, rig)
                : throw new InvalidDataException(
                    $"この Player に無い道具: {job.Tool}。直し方: 道具のパッケージを入れて Player を作り直すか、受け口と Python の commit をそろえる");

        private static async Task Measured(string directory, string path, List<string> usage, List<string> failures)
        {
            string name = Path.GetFileNameWithoutExtension(path);
            Stopwatch watch = Stopwatch.StartNew();
            try
            {
                await Flow(directory, path, name).ConfigureAwait(true);
            }
            catch (Exception error) when (!(error is OutOfMemoryException))
            {
                failures.Add($"{name}: {error}");
            }

            double seconds = watch.Elapsed.TotalSeconds;
            long managed = GC.GetTotalMemory(true);
            long native = Profiler.GetTotalAllocatedMemoryLong();
            usage.Add(FormattableString.Invariant($"{name}\t{seconds:R}\t{managed}\t{native}"));
        }

        private static (Job Job, byte[] Asset) Given(string directory, string path)
        {
            Job job = Job.Parse(File.ReadLines(path));
            byte[] asset = File.ReadAllBytes(Path.Combine(directory, "assets", job.AssetFile));
            if (ArrayBlock.DigestOf(asset) != job.AssetSha256)
            {
                throw new InvalidDataException("素材の SHA-256 が仕事と違う。直し方: 仕事と素材を一緒に書き出し直す");
            }

            return (job, asset);
        }

        private static async Task Flow(string directory, string path, string name)
        {
            (Job job, byte[] asset) = Given(directory, path);
            using var spring = new Vrm10FastSpringboneRuntimeStandalone();
            Vrm10Instance instance = Vrm10.LoadBytesAsync(
                asset,
                canLoadVrm0X: false,
                controlRigGenerationOption: ControlRigGenerationOption.None,
                awaitCaller: new ImmediateCaller(),
                springboneRuntime: spring).GetAwaiter().GetResult();
            try
            {
                instance.UpdateType = Vrm10Instance.UpdateTypes.None;
                var rig = new TransformRig(instance.transform, job.BoneNames);
                using ISpringTool? tool = Tool(job, rig, spring);
                var timing = new StepTiming();
                string output = Path.Combine(directory, "results", name);
                Task<Recording> flowing = JobRunner.RunAsync(job, rig, tool, Received.For(job), timing);
                TraceWriter.Write(output, await flowing.ConfigureAwait(true));
                TraceWriter.Write(output, timing.Files());
            }
            finally
            {
                GameObject.DestroyImmediate(instance.gameObject);
            }
        }

        private static ISpringTool? Tool(Job job, TransformRig rig, Vrm10FastSpringboneRuntimeStandalone spring)
        {
            switch (job.Tool)
            {
                case "off":
                    return null;
                case "reference":
                    return new ReferenceTool(rig, job);
                case "univrm":
                    return new UniVrmTool(spring, rig);
                default:
                    return Registered(job, rig);
            }
        }
    }
}
