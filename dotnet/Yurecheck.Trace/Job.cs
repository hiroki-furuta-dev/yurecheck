using System.Collections.Generic;

namespace Yurecheck.Trace
{
    public sealed class Job
    {
        internal Job(JobReader found)
        {
            Sections = found.Sections;
            AssetFile = found.AssetFile;
            AssetSha256 = found.AssetSha256;
            Tool = found.Tool;
            DtNumerator = found.DtNumerator;
            DtDenominator = found.DtDenominator;
            BoneNames = found.BoneNames;
            BoneParents = found.BoneParents;
            ChainBones = found.ChainBones;
            ChainJoints = found.ChainJoints;
            Ticks = found.Ticks;
            Meshes = found.Meshes;
        }

        public IReadOnlyDictionary<string, IReadOnlyList<KeyValuePair<string, JsonValue>>> Sections { get; }

        public string AssetFile { get; }

        public string AssetSha256 { get; }

        public string Tool { get; }

        public int DtNumerator { get; }

        public int DtDenominator { get; }

        public double Dt => (double)DtNumerator / DtDenominator;

        public IReadOnlyList<string> BoneNames { get; }

        public IReadOnlyList<int> BoneParents { get; }

        public IReadOnlyList<int> ChainBones { get; }

        public IReadOnlyList<ReferenceJoint> ChainJoints { get; }

        public IReadOnlyList<JobTick> Ticks { get; }

        public IReadOnlyList<KeyValuePair<string, string>> Meshes { get; }

        public static Job Parse(IEnumerable<string> lines) => new Job(new JobReader(lines));
    }
}
