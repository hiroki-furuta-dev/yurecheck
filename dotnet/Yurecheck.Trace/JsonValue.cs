using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Text;

namespace Yurecheck.Trace
{
    public sealed class JsonValue
    {
        private static readonly Encoding Strict = new UTF8Encoding(false, true);

        private readonly string written;

        private JsonValue(string written)
        {
            this.written = written;
        }

        public static JsonValue Null { get; } = new JsonValue("null");

        public static JsonValue Truth(bool value) => new JsonValue(value ? "true" : "false");

        public static JsonValue Whole(long value) => new JsonValue(value.ToString(CultureInfo.InvariantCulture));

        public static JsonValue Number(double value) => new JsonValue(JsonNumber.Written(value));

        public static JsonValue Text(string value) => new JsonValue(Quoted(value));

        public static JsonValue List(IEnumerable<JsonValue> items) =>
            new JsonValue("[" + string.Join(",", items.Select(item => item.written)) + "]");

        public static JsonValue Table(IEnumerable<KeyValuePair<string, JsonValue>> members)
        {
            var sorted = new SortedDictionary<byte[], string>(Comparer<byte[]>.Create(CompareBytes));
            foreach (KeyValuePair<string, JsonValue> member in members ?? throw new ArgumentNullException(nameof(members)))
            {
                if (!sorted.TryAdd(Strict.GetBytes(member.Key), Quoted(member.Key) + ":" + member.Value.written))
                {
                    throw new ArgumentException(
                        $"同じキーが2回ある: {member.Key}。直し方: キーを1回だけ書く",
                        nameof(members));
                }
            }

            return new JsonValue("{" + string.Join(",", sorted.Values) + "}");
        }

        public byte[] Line() => Strict.GetBytes(written + "\n");

        private static int CompareBytes(byte[] first, byte[] second) => first.AsSpan().SequenceCompareTo(second);

        private static string Quoted(string value)
        {
            var text = new StringBuilder("\"");
            foreach (char letter in value ?? throw new ArgumentNullException(nameof(value)))
            {
                text.Append(Escaped(letter));
            }

            return text.Append('"').ToString();
        }

        private static string Escaped(char letter) => letter switch
        {
            '"' => "\\\"",
            '\\' => "\\\\",
            '\b' => "\\b",
            '\f' => "\\f",
            '\n' => "\\n",
            '\r' => "\\r",
            '\t' => "\\t",
            _ when letter < ' ' => "\\u" + ((int)letter).ToString("x4", CultureInfo.InvariantCulture),
            _ => letter.ToString(),
        };
    }
}
