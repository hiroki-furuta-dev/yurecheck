using System.Collections.Generic;

namespace Yurecheck.Trace
{
    public interface IRig
    {
        int Count { get; }

        RigidPose Local(int bone);

        RigidPose World(int bone);

        void Place(int bone, RigidPose local);

        IReadOnlyList<Vector3d> Vertices(string mesh);
    }
}
