using System.Collections.Generic;

namespace Yurecheck.Trace
{
    public sealed class Recording
    {
        public Recording(
            IReadOnlyDictionary<string, JsonValue> header,
            IReadOnlyDictionary<string, ArrayBlock> arrays,
            IReadOnlyList<JsonValue> ticks,
            IReadOnlyList<JsonValue> events,
            JsonValue summary)
        {
            Header = header;
            Arrays = arrays;
            Ticks = ticks;
            Events = events;
            Summary = summary;
        }

        public IReadOnlyDictionary<string, JsonValue> Header { get; }

        public IReadOnlyDictionary<string, ArrayBlock> Arrays { get; }

        public IReadOnlyList<JsonValue> Ticks { get; }

        public IReadOnlyList<JsonValue> Events { get; }

        public JsonValue Summary { get; }
    }
}
