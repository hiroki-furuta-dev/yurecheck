using System;
using System.Runtime.InteropServices;

namespace Yurecheck.Trace
{
    [StructLayout(LayoutKind.Sequential)]
    public readonly struct RigidPose : IEquatable<RigidPose>
    {
        public RigidPose(Vector3d position, Quaterniond rotation)
        {
            Position = position;
            Rotation = rotation;
        }

        public static RigidPose Identity { get; } =
            new RigidPose(new Vector3d(0.0, 0.0, 0.0), new Quaterniond(0.0, 0.0, 0.0, 1.0));

        public Vector3d Position { get; }

        public Quaterniond Rotation { get; }

        public static bool operator ==(RigidPose left, RigidPose right) => left.Equals(right);

        public static bool operator !=(RigidPose left, RigidPose right) => !left.Equals(right);

        public RigidPose AcrossUnity() => new RigidPose(
            new Vector3d(-Position.X, Position.Y, Position.Z),
            new Quaterniond(Rotation.X, -Rotation.Y, -Rotation.Z, Rotation.W));

        public double[] ToAffine()
        {
            double x = Rotation.X;
            double y = Rotation.Y;
            double z = Rotation.Z;
            double w = Rotation.W;
            double size = (x * x) + (y * y) + (z * z) + (w * w);
            if (!(size > 0.0) || double.IsInfinity(size))
            {
                throw new InvalidOperationException(
                    "回転の四元数の大きさが 0 か、有限でない。直し方: 長さのある四元数を渡す");
            }

            double s = 2.0 / size;
            return new[]
            {
                1.0 - (s * ((y * y) + (z * z))), s * ((x * y) - (w * z)), s * ((x * z) + (w * y)), Position.X,
                s * ((x * y) + (w * z)), 1.0 - (s * ((x * x) + (z * z))), s * ((y * z) - (w * x)), Position.Y,
                s * ((x * z) - (w * y)), s * ((y * z) + (w * x)), 1.0 - (s * ((x * x) + (y * y))), Position.Z,
            };
        }

        public bool Equals(RigidPose other) => Position.Equals(other.Position) && Rotation.Equals(other.Rotation);

        public override bool Equals(object? obj) => obj is RigidPose other && Equals(other);

        public override int GetHashCode() => HashCode.Combine(Position, Rotation);

        public override string ToString() => $"{Position} {Rotation}";
    }
}
