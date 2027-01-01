using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text;

namespace Yurecheck.Trace
{
    internal sealed class JobReader
    {
        private const string Format = "yurecheck.job/1.1.0";

        private static readonly HashSet<string> Tools = new HashSet<string>
        {
            "off",
            "reference",
            "univrm",
            "kawaii",
            "unity_cloth",
            "magicacloth2_bone",
            "magicacloth2_mesh",
            "anim_dynamics",
            "chaos_cloth",
            "chiffon",
            "physbone",
        };

        private readonly Queue<string[]> rows;
        private readonly Dictionary<string, IReadOnlyList<KeyValuePair<string, JsonValue>>> sections =
            new Dictionary<string, IReadOnlyList<KeyValuePair<string, JsonValue>>>();

        private readonly List<string> names = new List<string>();
        private readonly List<int> parents = new List<int>();
        private readonly List<int> chainBones = new List<int>();
        private readonly List<ReferenceJoint> chainJoints = new List<ReferenceJoint>();
        private readonly List<JobTick> ticks = new List<JobTick>();
        private readonly List<KeyValuePair<string, string>> meshes = new List<KeyValuePair<string, string>>();

        public JobReader(IEnumerable<string> lines)
        {
            rows = new Queue<string[]>(lines.Select(line => line.Split(' ')));
            string found = rows.Count == 0 ? string.Empty : rows.Dequeue()[0];
            if (found != Format)
            {
                throw new InvalidDataException(
                    $"仕事のファイルの版が違う: {found}。直し方: この受け口と同じ commit の Python で {Format} を作り直す");
            }

            while (rows.Count > 0)
            {
                Record(rows.Dequeue());
            }

            if (ticks.Count == 0 || AssetSha256.Length == 0 || DtDenominator == 0)
            {
                throw new InvalidDataException(
                    "仕事のファイルが途中で終わっている。直し方: 素材・刻み・骨の行がそろったファイルを渡す");
            }

            if (names.Count == 0)
            {
                throw new InvalidDataException("骨が無い。直し方: 骨を1つ以上書く");
            }

            if (names.Distinct().Count() != names.Count)
            {
                throw new InvalidDataException("同じ名前の骨がある。直し方: 骨の名前を素材の中で1つずつにする");
            }

            IEnumerable<int> used = ticks
                .SelectMany(tick => tick.Poses.Select(pose => pose.Key).Concat(tick.Knobs.Select(knob => knob.Key)))
                .Concat(chainBones);
            if (!parents.All(parent => parent == -1 || Exists(parent)) || !used.All(Exists))
            {
                throw new InvalidDataException(
                    $"骨の番号が 0〜{names.Count - 1} の外にある。直し方: 骨の一覧にある番号を書く(親の無い骨の親は -1)");
            }

            if (Circular(parents))
            {
                throw new InvalidDataException(
                    "骨の親をたどると同じ骨に戻る。直し方: 親をたどると、親の無い骨(親は -1)で必ず終わるようにする");
            }

            bool chained = Tool == "reference" || (Tool is "anim_dynamics" or "kawaii" && chainBones.Count > 0);
            if (chained != (chainBones.Count > 0))
            {
                throw new InvalidDataException(
                    "道具と鎖の有無が合わない。直し方: 鎖は、reference・anim_dynamics・kawaii の仕事にだけ書く");
            }

            if (ticks.Any(tick => tick.Check) != (meshes.Count > 0))
            {
                throw new InvalidDataException(
                    "頂点を読む刻みとメッシュの有無が合わない。直し方: メッシュを書き、読む刻みに check の印を付ける");
            }

            if (meshes.Select(mesh => mesh.Key).Distinct().Count() != meshes.Count)
            {
                throw new InvalidDataException("同じ種類のメッシュが2つある。直し方: メッシュを種類ごとに1つ書く");
            }

            if (Tool == "off" && ticks.Any(tick => tick.Knobs.Count > 0))
            {
                throw new InvalidDataException("道具の無い仕事につまみがある。直し方: つまみは、道具を入れた仕事にだけ書く");
            }
        }

        public IReadOnlyDictionary<string, IReadOnlyList<KeyValuePair<string, JsonValue>>> Sections => sections;

        public string AssetFile { get; private set; } = string.Empty;

        public string AssetSha256 { get; private set; } = string.Empty;

        public string Tool { get; private set; } = string.Empty;

        public int DtNumerator { get; private set; }

        public int DtDenominator { get; private set; }

        public IReadOnlyList<string> BoneNames => names;

        public IReadOnlyList<int> BoneParents => parents;

        public IReadOnlyList<int> ChainBones => chainBones;

        public IReadOnlyList<ReferenceJoint> ChainJoints => chainJoints;

        public IReadOnlyList<JobTick> Ticks => ticks;

        public IReadOnlyList<KeyValuePair<string, string>> Meshes => meshes;

        private bool Exists(int bone) => bone >= 0 && bone < names.Count;

        private static bool Circular(List<int> parents)
        {
            var ended = new HashSet<int> { -1 };
            for (int start = 0; start < parents.Count; start++)
            {
                var path = new HashSet<int>();
                for (int above = start; !ended.Contains(above); above = parents[above])
                {
                    if (!path.Add(above))
                    {
                        return true;
                    }
                }

                ended.UnionWith(path);
            }

            return false;
        }

        private static InvalidDataException Unknown(string word) =>
            new InvalidDataException($"仕事のファイルに知らない行がある: {word}。直し方: 受け口と Python の commit をそろえる");

        private static string Known(string tool) => Tools.Contains(tool)
            ? tool
            : throw new InvalidDataException($"知らない道具: {tool}。直し方: 受け口と Python の commit をそろえる");

        private static int Whole(string word) => int.Parse(word, CultureInfo.InvariantCulture);

        private static double Real(string word) => BitConverter.Int64BitsToDouble(
            long.Parse(word, NumberStyles.HexNumber, CultureInfo.InvariantCulture));

        private static string Text(string word)
        {
            var bytes = new byte[(word.Length - 1) / 2];
            for (int index = 0; index < bytes.Length; index++)
            {
                bytes[index] = byte.Parse(
                    word.AsSpan(1 + (index * 2), 2),
                    NumberStyles.HexNumber,
                    CultureInfo.InvariantCulture);
            }

            return new UTF8Encoding(false, true).GetString(bytes);
        }

        private static Vector3d Vector(double[] cells, int first) =>
            new Vector3d(cells[first], cells[first + 1], cells[first + 2]);

        private static Quaterniond Turn(double[] cells, int first) =>
            new Quaterniond(cells[first], cells[first + 1], cells[first + 2], cells[first + 3]);

        private static double[] Cells(string[] row) => row.Skip(2).Select(Real).ToArray();

        private void Record(string[] row)
        {
            switch (row[0])
            {
                case "section":
                    sections.Add(row[1], Members());
                    break;
                case "asset":
                    AssetFile = Text(row[1]);
                    AssetSha256 = row[2];
                    break;
                case "tool":
                    Tool = Known(row[1]);
                    break;
                case "dt":
                    DtNumerator = Whole(row[1]);
                    DtDenominator = Whole(row[2]);
                    break;
                case "bone":
                    names.Add(Text(row[1]));
                    parents.Add(Whole(row[2]));
                    break;
                case "joint":
                    chainBones.Add(Whole(row[1]));
                    chainJoints.Add(Joint(Cells(row)));
                    break;
                case "mesh":
                    meshes.Add(KeyValuePair.Create(row[1], Text(row[2])));
                    break;
                case "tick":
                    ticks.Add(new JobTick(row.Contains("reset"), row.Contains("teleport"), row.Contains("check"), Poses(), Knobs()));
                    break;
                default:
                    throw Unknown(row[0]);
            }
        }

        private static ReferenceJoint Joint(double[] cells) => new ReferenceJoint(
            Vector(cells, 0),
            Turn(cells, 3),
            cells[7],
            cells[8],
            cells[9],
            Vector(cells, 10),
            cells[13]);

        private static RigidPose Pose(double[] cells) => new RigidPose(Vector(cells, 0), Turn(cells, 3));

        private List<KeyValuePair<int, RigidPose>> Poses() => Numbered("pose", Pose);

        private List<KeyValuePair<int, ReferenceJoint>> Knobs() => Numbered("knob", Joint);

        private List<KeyValuePair<int, T>> Numbered<T>(string word, Func<double[], T> read)
        {
            var found = new List<KeyValuePair<int, T>>();
            while (rows.Count > 0 && rows.Peek()[0] == word)
            {
                string[] row = rows.Dequeue();
                found.Add(KeyValuePair.Create(Whole(row[1]), read(Cells(row))));
            }

            return found;
        }

        private List<KeyValuePair<string, JsonValue>> Members()
        {
            string word = rows.Dequeue()[0];
            if (word != "table")
            {
                throw Unknown(word);
            }

            var found = new List<KeyValuePair<string, JsonValue>>();
            while (rows.Peek()[0] != "end")
            {
                string key = Text(rows.Dequeue()[1]);
                found.Add(KeyValuePair.Create(key, Value()));
            }

            rows.Dequeue();
            return found;
        }

        private JsonValue Value()
        {
            if (rows.Peek()[0] == "table")
            {
                return JsonValue.Table(Members());
            }

            string[] row = rows.Dequeue();
            switch (row[0])
            {
                case "list":
                    return Items();
                case "null":
                    return JsonValue.Null;
                case "true":
                case "false":
                    return JsonValue.Truth(row[0] == "true");
                case "integer":
                    return JsonValue.Whole(long.Parse(row[1], CultureInfo.InvariantCulture));
                case "double":
                    return JsonValue.Number(Real(row[1]));
                case "text":
                    return JsonValue.Text(Text(row[1]));
                default:
                    throw Unknown(row[0]);
            }
        }

        private JsonValue Items()
        {
            var found = new List<JsonValue>();
            while (rows.Peek()[0] != "end")
            {
                found.Add(Value());
            }

            rows.Dequeue();
            return JsonValue.List(found);
        }
    }
}
