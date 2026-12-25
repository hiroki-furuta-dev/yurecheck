using System.Collections.Generic;

namespace Yurecheck.Trace
{
    public sealed class JobTick
    {
        public JobTick(
            bool reset,
            bool teleport,
            bool check,
            IReadOnlyList<KeyValuePair<int, RigidPose>> poses,
            IReadOnlyList<KeyValuePair<int, ReferenceJoint>> knobs)
        {
            Reset = reset;
            Teleport = teleport;
            Check = check;
            Poses = poses;
            Knobs = knobs;
        }

        public bool Reset { get; }

        public bool Teleport { get; }

        public bool Check { get; }

        public IReadOnlyList<KeyValuePair<int, RigidPose>> Poses { get; }

        public IReadOnlyList<KeyValuePair<int, ReferenceJoint>> Knobs { get; }
    }
}
