using System.Collections.Generic;

namespace Yurecheck.Trace.Tests
{
    internal sealed record JobVector(
        IReadOnlyList<string> Lines,
        IReadOnlyDictionary<string, IReadOnlyDictionary<string, JsonValue>> Received,
        IReadOnlyDictionary<string, byte[]> Expect);
}
