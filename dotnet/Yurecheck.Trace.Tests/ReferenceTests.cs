using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using Xunit;

namespace Yurecheck.Trace.Tests
{
    public class ReferenceTests
    {
        private static readonly string[] RigidPaths =
        {
            "position.x", "position.y", "position.z", "rotation.x", "rotation.y", "rotation.z", "rotation.w",
        };

        private static readonly string[] JointPaths =
        {
            "translation.x", "translation.y", "translation.z", "rotation.x", "rotation.y", "rotation.z", "rotation.w",
            "hit_radius", "stiffness", "gravity_power", "gravity_dir.x", "gravity_dir.y", "gravity_dir.z", "drag_force",
        };

        private static readonly string[] CapsulePaths =
        {
            "head.x", "head.y", "head.z", "tail.x", "tail.y", "tail.z", "radius",
        };

        [Fact]
        public void 参照の構造体の欄の位置はCppと共通の表のとおり()
        {
            var framePaths = RigidPaths.Select(path => "driver." + path)
                .Concat(RigidPaths.Select(path => "center." + path));
            var joint = new ReferenceJoint(Vector(1), Turn(4), 8, 9, 10, Vector(11), 14);
            Matches("yrc_rigid", Pose(1), RigidPaths);
            Matches("yrc_joint", joint, JointPaths);
            Matches("yrc_frame", new ReferenceFrame(Pose(1), Pose(8)), framePaths);
            Matches("yrc_capsule", new ReferenceCapsule(Vector(1), Vector(4), 7), CapsulePaths);
        }

        [Theory]
        [InlineData(1, "引数が合わない")]
        [InlineData(2, "ABI の版が違う")]
        [InlineData(3, "DLL の中で失敗した")]
        public void 参照のDLLの失敗は番号と直し方を添えて止める(int status, string problem)
        {
            var error = Assert.Throws<InvalidOperationException>(() => ReferenceBone.Confirm(status));
            Assert.StartsWith($"参照の DLL が {status} を返した。{problem}", error.Message, StringComparison.Ordinal);
            Assert.Contains("直し方: ", error.Message, StringComparison.Ordinal);
            ReferenceBone.Confirm(0);
        }

        [Fact]
        public void 関節の無い鎖はDLLを呼ぶ前に拒む()
        {
            Assert.Throws<ArgumentException>(() => new ReferenceBone(Array.Empty<ReferenceJoint>()));
        }

        private static Vector3d Vector(double first) => new(first, first + 1, first + 2);

        private static Quaterniond Turn(double first) => new(first, first + 1, first + 2, first + 3);

        private static RigidPose Pose(double first) => new(Vector(first), Turn(first + 3));

        private static void Matches<T>(string name, T value, IEnumerable<string> paths)
            where T : struct
        {
            string[][] rows = File.ReadLines(Path.Combine(AppContext.BaseDirectory, "vectors", "abi.vectors"))
                .Select(line => line.Split(' '))
                .SkipWhile(row => row[0] != "struct" || row[1] != name)
                .ToArray();
            var fields = rows.Skip(1).TakeWhile(row => row[0] == "field").ToDictionary(row => row[1], row => Number(row[2]));
            byte[] bytes = MemoryMarshal.AsBytes(new[] { value }.AsSpan()).ToArray();
            Assert.Equal(Number(rows[0][2]), Marshal.SizeOf<T>());
            Assert.Equal(Number(rows[0][2]), bytes.Length);
            var expected = paths.Select((path, index) => (path, (double)(index + 1))).ToArray();
            Assert.Equal(expected.Length, fields.Count);
            Assert.Equal(expected, expected.Select(row => (row.path, BitConverter.ToDouble(bytes, fields[row.path]))));
        }

        private static int Number(string text) => int.Parse(text, CultureInfo.InvariantCulture);
    }
}
