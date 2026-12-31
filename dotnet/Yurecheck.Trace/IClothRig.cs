using System.Collections.Generic;

namespace Yurecheck.Trace
{
    public interface IClothRig : IRig
    {
        IReadOnlyList<string> SolverMeshes { get; }

        IReadOnlyList<string> RenderMeshes { get; }

        IReadOnlyList<Vector3d> SolverVertices(string mesh);

        IReadOnlyList<Vector3d> RenderVertices(string mesh);
    }
}
