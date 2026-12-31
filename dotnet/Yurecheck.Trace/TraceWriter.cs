using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Security.Cryptography;

namespace Yurecheck.Trace
{
    public static class TraceWriter
    {
        public static IReadOnlyDictionary<string, byte[]> Files(Recording recording)
        {
            if (recording is null)
            {
                throw new ArgumentNullException(nameof(recording));
            }

            var side = new Dictionary<string, byte[]>
            {
                ["tick.jsonl"] = Lines(recording.Ticks),
                ["events.jsonl"] = Lines(recording.Events),
                ["engine_summary.json"] = recording.Summary.Line(),
            };
            var found = new Dictionary<string, byte[]>(side);
            var listed = new Dictionary<string, JsonValue>();
            foreach (KeyValuePair<string, ArrayBlock> array in recording.Arrays)
            {
                string path = array.Key + ".npy";
                byte[] data = array.Value.Npy();
                found.Add(path, data);
                listed.Add(array.Key, Listed(path, array.Value, data));
            }

            var members = recording.Header
                .Append(KeyValuePair.Create("arrays", JsonValue.Table(listed)))
                .Append(KeyValuePair.Create(
                    "files",
                    JsonValue.Table(side.Select(file => KeyValuePair.Create(file.Key, Recorded(file.Value))))));
            found.Add("manifest.json", JsonValue.Table(members).Line());
            return found;
        }

        public static void Write(string directory, Recording recording) => Write(directory, Files(recording));

        public static void Write(string directory, IReadOnlyDictionary<string, byte[]> files)
        {
            foreach (KeyValuePair<string, byte[]> file in files ?? throw new ArgumentNullException(nameof(files)))
            {
                string path = Path.Combine(directory, file.Key);
                Directory.CreateDirectory(Path.GetDirectoryName(path)!);
                File.WriteAllBytes(path, file.Value);
            }
        }

        private static byte[] Lines(IEnumerable<JsonValue> rows) => rows.SelectMany(row => row.Line()).ToArray();

        private static JsonValue Listed(string path, ArrayBlock block, byte[] data)
        {
            var chunk = new Dictionary<string, JsonValue>
            {
                ["path"] = JsonValue.Text(path),
                ["first_row"] = JsonValue.Whole(0),
                ["rows"] = JsonValue.Whole(block.Shape[0]),
                ["sha256"] = JsonValue.Text(Digest(data)),
            };
            return JsonValue.Table(new Dictionary<string, JsonValue>
            {
                ["dtype"] = JsonValue.Text(block.Descr),
                ["shape"] = JsonValue.List(block.Shape.Select(JsonValue.Whole)),
                ["chunks"] = JsonValue.List(new[] { JsonValue.Table(chunk) }),
            });
        }

        private static JsonValue Recorded(byte[] data) => JsonValue.Table(new Dictionary<string, JsonValue>
        {
            ["sha256"] = JsonValue.Text(Digest(data)),
            ["bytes"] = JsonValue.Whole(data.Length),
        });

        internal static string Digest(byte[] data)
        {
            using SHA256 algorithm = SHA256.Create();
            return string.Concat(algorithm.ComputeHash(data).Select(part => $"{part:x2}"));
        }
    }
}
