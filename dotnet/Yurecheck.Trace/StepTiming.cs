using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Linq;

namespace Yurecheck.Trace
{
    public sealed class StepTiming
    {
        private const double MillisecondsPerSecond = 1000.0;

        private readonly Func<long> clock;
        private readonly List<double> steps = new List<double>();

        public StepTiming()
            : this(Stopwatch.GetTimestamp)
        {
        }

        public StepTiming(Func<long> clock)
        {
            this.clock = clock ?? throw new ArgumentNullException(nameof(clock));
        }

        public IReadOnlyList<double> StepMilliseconds => steps;

        public IReadOnlyDictionary<string, byte[]> Files() => new Dictionary<string, byte[]>
        {
            ["timing.json"] = JsonValue.Table(new Dictionary<string, JsonValue>
            {
                ["schema"] = JsonValue.Text("yurecheck.timing/1.0.0"),
                ["step_ms"] = JsonValue.List(steps.Select(JsonValue.Number)),
                ["gpu_ms"] = JsonValue.Null,
            }).Line(),
        };

        internal T Measure<T>(Func<T> step)
        {
            long started = clock();
            T found = step();
            steps.Add((clock() - started) * MillisecondsPerSecond / Stopwatch.Frequency);
            return found;
        }
    }
}
