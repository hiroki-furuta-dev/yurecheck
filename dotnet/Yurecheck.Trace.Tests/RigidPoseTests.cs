using System;
using System.Linq;
using Xunit;

namespace Yurecheck.Trace.Tests
{
    public class RigidPoseTests
    {
        private const int Digits = 12;
        private static readonly double Half = Math.Sqrt(0.5);
        private static readonly double[] QuarterTurnAboutX = { 1, 0, 0, 5, 0, 0, -1, 6, 0, 1, 0, 7 };
        private static readonly double[] QuarterTurnAboutY = { 0, 0, 1, 5, 0, 1, 0, 6, -1, 0, 0, 7 };
        private static readonly double[] QuarterTurnAboutZ = { 0, -1, 0, 5, 1, 0, 0, 6, 0, 0, 1, 7 };

        [Fact]
        public void 姿勢は行優先の3行4列になり各軸の4分の1回転と合う()
        {
            Close(QuarterTurnAboutX, At(new Quaterniond(Half, 0, 0, Half)).ToAffine());
            Close(QuarterTurnAboutY, At(new Quaterniond(0, Half, 0, Half)).ToAffine());
            Close(QuarterTurnAboutZ, At(new Quaterniond(0, 0, Half, Half)).ToAffine());
        }

        [Fact]
        public void 四元数の長さが1でなくても回転の行列は同じ()
        {
            Close(
                At(new Quaterniond(0.1, 0.2, 0.3, 0.9)).ToAffine(),
                At(new Quaterniond(0.2, 0.4, 0.6, 1.8)).ToAffine());
        }

        [Fact]
        public void Unityとの間の姿勢の変換は点の変換と合う()
        {
            var pose = new RigidPose(new Vector3d(0.5, -1.0, 2.0), new Quaterniond(0.1, 0.2, 0.3, 0.9));
            var point = new Vector3d(0.7, -0.3, 0.2);
            Vector3d moved = Coordinates.Apply(Coordinates.UnityToCanonical, Applied(pose, point));
            Vector3d mirrored = Applied(
                pose.AcrossUnity(),
                Coordinates.Apply(Coordinates.UnityToCanonical, point));
            Close(new[] { moved.X, moved.Y, moved.Z }, new[] { mirrored.X, mirrored.Y, mirrored.Z });
            Assert.Equal(pose, pose.AcrossUnity().AcrossUnity());
            Assert.NotEqual(pose, pose.AcrossUnity());
        }

        [Fact]
        public void 大きさが0か有限でない四元数は姿勢にしない()
        {
            Assert.Throws<InvalidOperationException>(() => At(new Quaterniond(0, 0, 0, 0)).ToAffine());
            Assert.Throws<InvalidOperationException>(() => At(new Quaterniond(double.NaN, 0, 0, 1)).ToAffine());
            Assert.Throws<InvalidOperationException>(
                () => At(new Quaterniond(double.PositiveInfinity, 0, 0, 1)).ToAffine());
        }

        private static RigidPose At(Quaterniond rotation) => new(new Vector3d(5, 6, 7), rotation);

        private static Vector3d Applied(RigidPose pose, Vector3d point)
        {
            double[] cells = pose.ToAffine();
            double[] found = Enumerable.Range(0, 3)
                .Select(row => (cells[row * 4] * point.X) + (cells[(row * 4) + 1] * point.Y)
                    + (cells[(row * 4) + 2] * point.Z) + cells[(row * 4) + 3])
                .ToArray();
            return new Vector3d(found[0], found[1], found[2]);
        }

        private static void Close(double[] expected, double[] found)
        {
            Assert.Equal(expected.Length, found.Length);
            Assert.All(expected.Zip(found), pair => Assert.Equal(pair.First, pair.Second, Digits));
        }
    }
}
