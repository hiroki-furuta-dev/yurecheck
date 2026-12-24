using System.Collections.Generic;
using System.Linq;

namespace Yurecheck.Trace.Tests
{
    internal sealed class FakeRig : IRig
    {
        private readonly IReadOnlyList<int> parents;
        private readonly RigidPose[] locals;

        public FakeRig(IReadOnlyList<int> parents, IEnumerable<Vector3d> rest)
        {
            this.parents = parents;
            locals = rest.Select(point => new RigidPose(point, RigidPose.Identity.Rotation).AcrossUnity()).ToArray();
        }

        public int Count => locals.Length;

        public List<int> Placed { get; } = new();

        public RigidPose Local(int bone) => locals[bone];

        public RigidPose World(int bone)
        {
            RigidPose own = locals[bone];
            if (parents[bone] < 0)
            {
                return own;
            }

            Vector3d parent = World(parents[bone]).Position;
            return new RigidPose(
                new Vector3d(parent.X + own.Position.X, parent.Y + own.Position.Y, parent.Z + own.Position.Z),
                own.Rotation);
        }

        public IReadOnlyList<Vector3d> Vertices(string mesh) =>
            new[] { new Vector3d(mesh.Length, Placed.Count, 0.5), locals[0].Position };

        public void Place(int bone, RigidPose local)
        {
            Placed.Add(bone);
            locals[bone] = local;
        }
    }
}
