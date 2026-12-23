using System;
using System.Collections.Generic;
using System.Linq;

namespace Yurecheck.Trace
{
    public static class TraceSummary
    {
        private const int Axes = 3;

        public static JsonValue Count(
            int frames,
            int bones,
            IReadOnlyList<float> positions,
            IEnumerable<IReadOnlyList<double>> doubles,
            IEnumerable<IReadOnlyList<float>> singles)
        {
            if (positions is null)
            {
                throw new ArgumentNullException(nameof(positions));
            }

            long broken = doubles.Sum(values => values.LongCount(value => !Finite(value)))
                + singles.Sum(values => values.LongCount(value => !Finite(value)));
            int[] kept = Enumerable.Range(0, positions.Count / Axes)
                .Where(point => Enumerable.Range(0, Axes).All(axis => Finite(positions[(point * Axes) + axis])))
                .ToArray();
            return JsonValue.Table(new Dictionary<string, JsonValue>
            {
                ["frames"] = JsonValue.Whole(frames),
                ["bones"] = JsonValue.Whole(bones),
                ["first_tick"] = JsonValue.Whole(0),
                ["last_tick"] = JsonValue.Whole(frames - 1),
                ["nonfinite"] = JsonValue.Whole(broken),
                ["position_min"] = Corner(positions, kept, Enumerable.Min),
                ["position_max"] = Corner(positions, kept, Enumerable.Max),
            });
        }

        private static bool Finite(double value) => !double.IsNaN(value) && !double.IsInfinity(value);

        private static JsonValue Corner(
            IReadOnlyList<float> positions,
            int[] kept,
            Func<IEnumerable<double>, double> pick)
        {
            return kept.Length == 0
                ? JsonValue.Null
                : JsonValue.List(Enumerable.Range(0, Axes).Select(axis =>
                    JsonValue.Number(pick(kept.Select(point => (double)positions[(point * Axes) + axis])))));
        }
    }
}
