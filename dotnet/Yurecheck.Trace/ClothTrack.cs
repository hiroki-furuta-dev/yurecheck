using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.RegularExpressions;

namespace Yurecheck.Trace
{
    internal sealed class ClothTrack
    {
        private const int Axes = 3;

        private static readonly Regex Allowed = new Regex(@"\A[A-Za-z0-9_@.-]+\z");

        private readonly string mesh;
        private readonly Func<string, IReadOnlyList<Vector3d>> read;
        private readonly List<float> values = new List<float>();
        private int count;

        private ClothTrack(string side, string mesh, Func<string, IReadOnlyList<Vector3d>> read)
        {
            if (mesh is null || !Allowed.IsMatch(mesh))
            {
                throw new ArgumentException(
                    $"布の名前を配列の名前に使えない: {mesh}。直し方: 英数字と _ @ . - だけの、1文字以上の名前にする",
                    nameof(mesh));
            }

            Name = $"mesh/{side}/{mesh}";
            this.mesh = mesh;
            this.read = read;
        }

        public string Name { get; }

        public IReadOnlyList<float> Values => values;

        public static IReadOnlyList<ClothTrack> Of(IRig rig)
        {
            if (!(rig is IClothRig cloth))
            {
                return Array.Empty<ClothTrack>();
            }

            ClothTrack[] found = cloth.SolverMeshes
                .Select(mesh => new ClothTrack("solver", mesh, cloth.SolverVertices))
                .Concat(cloth.RenderMeshes.Select(mesh => new ClothTrack("render", mesh, cloth.RenderVertices)))
                .ToArray();
            string? twice = found.GroupBy(track => track.Name).FirstOrDefault(group => group.Skip(1).Any())?.Key;
            return twice is null
                ? found
                : throw new ArgumentException($"同じ名前の布が2回ある: {twice}。直し方: 布の名前を1つずつにする", nameof(rig));
        }

        public void Capture()
        {
            float[] points = JobRunner.Flat(read(mesh));
            if (values.Count == 0)
            {
                count = points.Length;
            }

            if (points.Length == 0 || points.Length != count)
            {
                throw new InvalidOperationException(
                    $"{Name} の頂点の数が {points.Length / Axes} で、最初の刻みの {count / Axes} と違うか 0。"
                    + "直し方: 全部の刻みで、同じ頂点を同じ順に渡す");
            }

            values.AddRange(points);
        }

        public ArrayBlock Block(int frames) =>
            ArrayBlock.Of(new long[] { frames, count / Axes, Axes }, values.ToArray());
    }
}
