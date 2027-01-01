using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;

namespace Yurecheck.Trace
{
    public sealed class JobRunner
    {
        private const int AffineCells = 12;

        private readonly Job job;
        private readonly IRig rig;
        private readonly ISpringTool? tool;
        private readonly StepTiming timing;
        private readonly IReadOnlyList<ClothTrack> cloths;
        private readonly List<double> primary = new List<double>();
        private readonly List<double> final = new List<double>();
        private readonly List<float> positions = new List<float>();
        private readonly List<float> rotations = new List<float>();
        private readonly List<JsonValue> ticks = new List<JsonValue>();
        private readonly SortedDictionary<string, float[]> checks =
            new SortedDictionary<string, float[]>(StringComparer.Ordinal);

        private JobRunner(Job job, IRig rig, ISpringTool? tool, StepTiming timing)
        {
            this.job = job;
            this.rig = rig;
            this.tool = tool;
            this.timing = timing;
            cloths = ClothTrack.Of(tool as IClothRig ?? rig);
        }

        public static Recording Run(
            Job job,
            IRig rig,
            ISpringTool? tool,
            IReadOnlyDictionary<string, IReadOnlyDictionary<string, JsonValue>> received) =>
            Run(job, rig, tool, received, new StepTiming());

        public static Recording Run(
            Job job,
            IRig rig,
            ISpringTool? tool,
            IReadOnlyDictionary<string, IReadOnlyDictionary<string, JsonValue>> received,
            StepTiming timing) =>
            tool is IFrameTool
                ? throw new ArgumentException(
                    "フレームをまたぐ道具は、止まって待つと先へ進まない。直し方: RunAsync を呼んで、終わりを待つ",
                    nameof(tool))
                : RunAsync(job, rig, tool, received, timing).GetAwaiter().GetResult();

        public static Task<Recording> RunAsync(
            Job job,
            IRig rig,
            ISpringTool? tool,
            IReadOnlyDictionary<string, IReadOnlyDictionary<string, JsonValue>> received,
            StepTiming timing)
        {
            if (job is null)
            {
                throw new ArgumentNullException(nameof(job));
            }

            if (received is null)
            {
                throw new ArgumentNullException(nameof(received));
            }

            if (timing is null)
            {
                throw new ArgumentNullException(nameof(timing));
            }

            if (rig is null || rig.Count != job.BoneNames.Count)
            {
                throw new ArgumentException("骨の数が仕事と違う。直し方: 仕事の骨の一覧と同じ順で骨を渡す", nameof(rig));
            }

            if ((tool is null) != (job.Tool == "off"))
            {
                throw new ArgumentException("道具の有無が仕事と違う。直し方: 仕事の tool の行のとおりに道具を渡す", nameof(tool));
            }

            return new JobRunner(job, rig, tool, timing).Flow(received);
        }

        private async Task<Recording> Flow(IReadOnlyDictionary<string, IReadOnlyDictionary<string, JsonValue>> received)
        {
            for (int index = 0; index < job.Ticks.Count; index++)
            {
                await Advance(index, job.Ticks[index]).ConfigureAwait(true);
            }

            return Finished(received);
        }

        private async Task Advance(int index, JobTick tick)
        {
            if (tool is IPrepareTool prepared)
            {
                timing.Prepare(() => prepared.Prepare(job.Dt));
            }

            foreach (KeyValuePair<int, RigidPose> pose in tick.Poses)
            {
                rig.Place(pose.Key, pose.Value.AcrossUnity());
            }

            bool reset = tick.Reset || index == 0;
            if (reset)
            {
                tool?.Reset();
            }

            foreach (KeyValuePair<int, ReferenceJoint> knob in tick.Knobs)
            {
                tool?.Adjust(knob.Key, knob.Value);
            }

            double[] before = Affines();
            if (tool is IFrameTool framed)
            {
                await timing.Prepare(() => framed.Frame(job.Dt)).ConfigureAwait(true);
            }

            double? advanced = timing.Measure(() => tool?.Advance(job.Dt));
            JsonValue[] inner = advanced is double length
                ? new[] { JsonValue.Number(length) }
                : Array.Empty<JsonValue>();
            primary.AddRange(before);
            final.AddRange(Affines());
            foreach (RigidPose world in Enumerable.Range(0, rig.Count).Select(bone => rig.World(bone).AcrossUnity()))
            {
                positions.AddRange(new[]
                {
                    (float)world.Position.X, (float)world.Position.Y, (float)world.Position.Z,
                });
                rotations.AddRange(new[]
                {
                    (float)world.Rotation.X, (float)world.Rotation.Y, (float)world.Rotation.Z, (float)world.Rotation.W,
                });
            }

            foreach (KeyValuePair<string, string> mesh in tick.Check ? job.Meshes : Array.Empty<KeyValuePair<string, string>>())
            {
                checks.Add($"check/{mesh.Key}/{index}", Flat(rig.Vertices(mesh.Value)));
            }

            foreach (ClothTrack cloth in cloths)
            {
                cloth.Capture();
            }

            ticks.Add(JsonValue.Table(new Dictionary<string, JsonValue>
            {
                ["tick"] = JsonValue.Whole(index),
                ["primary_sample"] = JsonValue.Whole(index),
                ["primary_sha256"] = JsonValue.Text(ArrayBlock.Of(new long[] { before.Length }, before).Digest()),
                ["outer_dt"] = JsonValue.Number(job.Dt),
                ["inner_dts"] = JsonValue.List(inner),
                ["inner_missing_reason"] = JsonValue.Null,
                ["solver_update"] = JsonValue.Whole(index),
                ["skipped"] = JsonValue.Truth(false),
                ["interpolated"] = JsonValue.Truth(false),
                ["discarded"] = JsonValue.Truth(false),
                ["transform_committed"] = JsonValue.Truth(true),
                ["render_submitted"] = JsonValue.Truth(false),
                ["readback_source_tick"] = JsonValue.Null,
                ["readback_complete"] = JsonValue.Truth(true),
                ["lod"] = JsonValue.Whole(0),
                ["reset"] = JsonValue.Truth(reset),
                ["teleport"] = JsonValue.Truth(tick.Teleport),
            }));
        }

        internal static float[] Flat(IEnumerable<Vector3d> points) => points
            .Select(point => point.AcrossUnity())
            .SelectMany(point => new[] { (float)point.X, (float)point.Y, (float)point.Z })
            .ToArray();

        private double[] Affines() =>
            Enumerable.Range(0, rig.Count).SelectMany(bone => rig.Local(bone).AcrossUnity().ToAffine()).ToArray();

        private Recording Finished(IReadOnlyDictionary<string, IReadOnlyDictionary<string, JsonValue>> received)
        {
            int frames = job.Ticks.Count;
            double[] dt = Enumerable.Repeat(job.Dt, frames).ToArray();
            var affineShape = new long[] { frames, rig.Count, AffineCells / 4, 4 };
            var arrays = new Dictionary<string, ArrayBlock>
            {
                ["dt"] = ArrayBlock.Of(new long[] { frames }, dt),
                ["frame_tags"] = ArrayBlock.Of(new long[] { frames }, new byte[frames]),
                ["bones/primary"] = ArrayBlock.Of(affineShape, primary.ToArray()),
                ["bones/final"] = ArrayBlock.Of(affineShape, final.ToArray()),
                ["bones/pos"] = ArrayBlock.Of(new long[] { frames, rig.Count, 3 }, positions.ToArray()),
                ["bones/rot"] = ArrayBlock.Of(new long[] { frames, rig.Count, 4 }, rotations.ToArray()),
            };
            foreach (KeyValuePair<string, float[]> check in checks)
            {
                arrays.Add(check.Key, ArrayBlock.Of(new long[] { check.Value.Length / 3, 3 }, check.Value));
            }

            foreach (ClothTrack cloth in cloths)
            {
                arrays.Add(cloth.Name, cloth.Block(frames));
            }

            var header = new Dictionary<string, JsonValue> { ["schema"] = JsonValue.Text("yurecheck.trace/1.0.0") };
            foreach (string name in job.Sections.Keys.Union(received.Keys))
            {
                header.Add(name, JsonValue.Table(Planned(name).Concat(Given(received, name))));
            }

            JsonValue summary = TraceSummary.Count(
                frames,
                rig.Count,
                positions,
                new IReadOnlyList<double>[] { dt, primary, final },
                checks.Values.Concat(cloths.Select(cloth => cloth.Values)).Append(positions).Append(rotations));
            return new Recording(header, arrays, ticks, Array.Empty<JsonValue>(), summary);
        }

        private IEnumerable<KeyValuePair<string, JsonValue>> Planned(string name) =>
            job.Sections.TryGetValue(name, out var found) ? found : Enumerable.Empty<KeyValuePair<string, JsonValue>>();

        private static IEnumerable<KeyValuePair<string, JsonValue>> Given(
            IReadOnlyDictionary<string, IReadOnlyDictionary<string, JsonValue>> received,
            string name) =>
            received.TryGetValue(name, out var found) ? found : Enumerable.Empty<KeyValuePair<string, JsonValue>>();
    }
}
