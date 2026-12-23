using System;
using System.Collections.Generic;
using System.Linq;

namespace Yurecheck.Trace
{
    public static class Coordinates
    {
        private const int Corners = 3;

        public static Basis UnityToCanonical { get; } =
            new Basis(new Vector3d(-1.0, 0.0, 0.0), new Vector3d(0.0, 1.0, 0.0), new Vector3d(0.0, 0.0, 1.0));

        public static Vector3d Apply(Basis basis, Vector3d point)
        {
            if (basis is null)
            {
                throw new ArgumentNullException(nameof(basis));
            }

            return Sum(Sum(Scaled(basis.FromX, point.X), Scaled(basis.FromY, point.Y)), Scaled(basis.FromZ, point.Z));
        }

        public static double Determinant(Basis basis)
        {
            if (basis is null)
            {
                throw new ArgumentNullException(nameof(basis));
            }

            return Dot(basis.FromX, Cross(basis.FromY, basis.FromZ));
        }

        public static IReadOnlyList<Vector3d> Converted(Basis basis, IReadOnlyList<Vector3d> points)
        {
            if (basis is null)
            {
                throw new ArgumentNullException(nameof(basis));
            }

            if (points is null)
            {
                throw new ArgumentNullException(nameof(points));
            }

            return points.Select(point => Apply(basis, point)).ToArray();
        }

        public static IReadOnlyList<int> Reoriented(Basis basis, IReadOnlyList<int> indices)
        {
            Triangles(indices);
            if (Determinant(basis) >= 0.0)
            {
                return indices.ToArray();
            }

            return indices.Select((_, position) => indices[Swapped(position)]).ToArray();
        }

        public static double SignedVolume(IReadOnlyList<Vector3d> points, IReadOnlyList<int> indices)
        {
            if (points is null)
            {
                throw new ArgumentNullException(nameof(points));
            }

            return Enumerable.Range(0, Triangles(indices))
                .Sum(triangle => Dot(
                    points[indices[triangle * Corners]],
                    Cross(points[indices[(triangle * Corners) + 1]], points[indices[(triangle * Corners) + 2]]))) / 6.0;
        }

        private static int Triangles(IReadOnlyList<int> indices)
        {
            if (indices is null)
            {
                throw new ArgumentNullException(nameof(indices));
            }

            if (indices.Count % Corners != 0)
            {
                throw new ArgumentException(
                    "三角形の頂点の番号の数が 3 の倍数でない。直し方: 三角形ごとに 3 つの番号を渡す",
                    nameof(indices));
            }

            return indices.Count / Corners;
        }

        private static int Swapped(int position) => (position % Corners) switch
        {
            1 => position + 1,
            2 => position - 1,
            _ => position,
        };

        private static Vector3d Scaled(Vector3d value, double factor) =>
            new Vector3d(value.X * factor, value.Y * factor, value.Z * factor);

        private static Vector3d Sum(Vector3d first, Vector3d second) =>
            new Vector3d(first.X + second.X, first.Y + second.Y, first.Z + second.Z);

        private static double Dot(Vector3d first, Vector3d second) =>
            (first.X * second.X) + (first.Y * second.Y) + (first.Z * second.Z);

        private static Vector3d Cross(Vector3d first, Vector3d second) => new Vector3d(
            (first.Y * second.Z) - (first.Z * second.Y),
            (first.Z * second.X) - (first.X * second.Z),
            (first.X * second.Y) - (first.Y * second.X));
    }
}
