using System.Collections.Generic;

namespace Yurecheck.Trace
{
    public sealed class JobTick
    {
        public JobTick(
            bool reset,
            bool teleport,
            IReadOnlyList<KeyValuePair<int, RigidPose>> poses,
            IReadOnlyList<KeyValuePair<int, ReferenceJoint>> knobs)
        {
            Reset = reset;
            Teleport = teleport;
            Poses = poses;
            Knobs = knobs;
        }

        public bool Reset { get; }

        public bool Teleport { get; }

        public IReadOnlyList<KeyValuePair<int, RigidPose>> Poses { get; }

        public IReadOnlyList<KeyValuePair<int, ReferenceJoint>> Knobs { get; }
    }
}
