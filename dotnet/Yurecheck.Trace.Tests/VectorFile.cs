using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text;

namespace Yurecheck.Trace.Tests
{
    internal sealed class VectorFile
    {
        private readonly Queue<string[]> rows;

        private VectorFile(string name, string kind)
        {
            rows = new Queue<string[]>(File.ReadLines(Path.Combine(AppContext.BaseDirectory, "vectors", name)).Select(line => line.Split(' ')));
            if (string.Join(' ', rows.Dequeue()) != "yurecheck.vectors/1.0.0"
                || string.Join(' ', rows.Dequeue()) != "kind " + kind)
            {
                throw new InvalidDataException(
                    "試験ベクトルの形式が違う。直し方: 物差しから作り直したファイルを渡す");
            }
        }

        public static IReadOnlyList<(JsonValue Value, byte[] Expect)> Json(string name)
        {
            var file = new VectorFile(name, "json");
            var found = new List<(JsonValue Value, byte[] Expect)>();
            while (file.rows.TryDequeue(out _))
            {
                JsonValue value = file.Parsed().Value;
                found.Add((value, Bytes(file.rows.Dequeue()[1])));
            }

            return found;
        }

        public static (Recording Recording, IReadOnlyDictionary<string, byte[]> Expect) Trace(string name)
        {
            var file = new VectorFile(name, "trace");
            var header = new Dictionary<string, JsonValue>();
            var arrays = new Dictionary<string, ArrayBlock>();
            var ticks = new List<JsonValue>();
            var events = new List<JsonValue>();
            JsonValue summary = JsonValue.Null;
            var expect = new Dictionary<string, byte[]>();
            while (file.rows.TryDequeue(out string[]? row))
            {
                switch (row[0])
                {
                    case "header":
                        header = new Dictionary<string, JsonValue>(file.Parsed().Members);
                        break;
                    case "array":
                        arrays.Add(row[1], Block(row, file.rows.Dequeue()));
                        break;
                    case "tick":
                        ticks.Add(file.Parsed().Value);
                        break;
                    case "event":
                        events.Add(file.Parsed().Value);
                        break;
                    case "summary":
                        summary = file.Parsed().Value;
                        break;
                    case "expect":
                        expect.Add(row[1], Bytes(row[2]));
                        break;
                    default:
                        throw Unknown(row[0]);
                }
            }

            return (new Recording(header, arrays, ticks, events, summary), expect);
        }

        public static JobVector Job(string name)
        {
            var file = new VectorFile(name, "job");
            var lines = new List<string>();
            var received = new Dictionary<string, IReadOnlyDictionary<string, JsonValue>>();
            var expect = new Dictionary<string, byte[]>();
            while (file.rows.TryDequeue(out string[]? row))
            {
                switch (row[0])
                {
                    case "line":
                        lines.Add(string.Join(' ', row.Skip(1)));
                        break;
                    case "received":
                        received.Add(row[1], new Dictionary<string, JsonValue>(file.Parsed().Members));
                        break;
                    case "expect":
                        expect.Add(row[1], Bytes(row[2]));
                        break;
                    default:
                        throw Unknown(row[0]);
                }
            }

            return new JobVector(lines, received, expect);
        }

        private static InvalidDataException Unknown(string word) => new($"試験ベクトルに知らない行がある: {word}");

        private static byte[] Bytes(string word) => Convert.FromHexString(word.AsSpan(1));

        private static string Text(string word) => new UTF8Encoding(false, true).GetString(Bytes(word));

        private static double Hexadecimal(string word)
        {
            string[] parts = word.TrimStart('-')[2..].Split('p');
            string[] digits = parts[0].Split('.');
            long mantissa = long.Parse(digits[0] + digits[1], NumberStyles.HexNumber, CultureInfo.InvariantCulture);
            int power = int.Parse(parts[1], CultureInfo.InvariantCulture) - (digits[1].Length * 4);
            double magnitude = Math.ScaleB(mantissa, power);
            return word[0] == '-' ? -magnitude : magnitude;
        }

        private static JsonValue Scalar(string[] row) => row[0] switch
        {
            "null" => JsonValue.Null,
            "true" => JsonValue.Truth(true),
            "false" => JsonValue.Truth(false),
            "integer" => JsonValue.Whole(long.Parse(row[1], CultureInfo.InvariantCulture)),
            "number" => JsonValue.Number(Hexadecimal(row[1])),
            "text" => JsonValue.Text(Text(row[1])),
            _ => throw Unknown(row[0]),
        };

        private static ArrayBlock Block(string[] shapeRow, string[] bits)
        {
            long[] shape = shapeRow.Skip(3).Select(size => long.Parse(size, CultureInfo.InvariantCulture)).ToArray();
            ulong[] items = bits.Skip(1)
                .Select(item => ulong.Parse(item, NumberStyles.HexNumber, CultureInfo.InvariantCulture))
                .ToArray();
            return shapeRow[2] switch
            {
                "<f8" => ArrayBlock.Of(shape, items.Select(BitConverter.UInt64BitsToDouble).ToArray()),
                "<f4" => ArrayBlock.Of(shape, items.Select(item => BitConverter.UInt32BitsToSingle((uint)item)).ToArray()),
                _ => ArrayBlock.Of(shape, items.Select(item => (byte)item).ToArray()),
            };
        }

        private (JsonValue Value, IReadOnlyList<KeyValuePair<string, JsonValue>> Members) Parsed()
        {
            string[] row = rows.Dequeue();
            var members = new List<KeyValuePair<string, JsonValue>>();
            if (row[0] is not ("table" or "list"))
            {
                return (Scalar(row), members);
            }

            while (rows.Peek()[0] != "end")
            {
                string key = row[0] == "table" ? Text(rows.Dequeue()[1]) : string.Empty;
                members.Add(KeyValuePair.Create(key, Parsed().Value));
            }

            rows.Dequeue();
            JsonValue value = row[0] == "table"
                ? JsonValue.Table(members)
                : JsonValue.List(members.Select(member => member.Value));
            return (value, members);
        }
    }
}
