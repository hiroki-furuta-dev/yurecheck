using System.Collections.Generic;
using System.Linq;

namespace Yurecheck.Trace.Tests
{
    internal sealed class ClothedRig : FakeRig, IClothRig
    {
        private const double Lift = 1.0 / 16384.0;

        private static readonly Vector3d[] Patch =
        {
            new Vector3d(0.125, 0.25, 0.125),
            new Vector3d(0.375, 0.25, 0.125),
            new Vector3d(0.375, 0.5, 0.25),
            new Vector3d(0.125, 0.5, 0.25),
        };

        private static readonly Vector3d[] Cape =
        {
            new Vector3d(-0.75, 0.125, 0.0625),
            new Vector3d(0.0625, -0.25, -0.125),
        };

        public ClothedRig(IReadOnlyList<int> parents, IEnumerable<Vector3d> rest)
            : base(parents, rest)
        {
        }

        public IReadOnlyList<string> SolverMeshes { get; set; } = new[] { "yrcf" };

        public IReadOnlyList<string> RenderMeshes { get; set; } = new[] { "yrcf", "cape@0.1-b_2" };

        public int Shed { get; set; }

        public IReadOnlyList<Vector3d> SolverVertices(string mesh) =>
            Carried(Patch.Take(Patch.Length - (Placed.Count * Shed)), 0.0);

        public IReadOnlyList<Vector3d> RenderVertices(string mesh) =>
            mesh == "yrcf" ? Carried(Patch, Lift) : Carried(Cape, 0.0);

        private Vector3d[] Carried(IEnumerable<Vector3d> points, double lift)
        {
            Vector3d root = World(0).Position;
            return points
                .Select(point => new Vector3d(root.X - point.X, root.Y + point.Y + lift, root.Z + point.Z))
                .ToArray();
        }
    }
}
