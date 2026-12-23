using System.Collections.Generic;

namespace Yurecheck.Trace
{
    public sealed class JobTick
    {
        public JobTick(bool reset, bool teleport, IReadOnlyList<KeyValuePair<int, RigidPose>> poses)
        {
            Reset = reset;
            Teleport = teleport;
            Poses = poses;
        }

        public bool Reset { get; }

        public bool Teleport { get; }

        public IReadOnlyList<KeyValuePair<int, RigidPose>> Poses { get; }
    }
}
