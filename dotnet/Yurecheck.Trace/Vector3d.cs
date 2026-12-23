using System;
using System.Runtime.InteropServices;

namespace Yurecheck.Trace
{
    [StructLayout(LayoutKind.Sequential)]
    public readonly struct Vector3d : IEquatable<Vector3d>
    {
        public Vector3d(double x, double y, double z)
        {
            X = x;
            Y = y;
            Z = z;
        }

        public double X { get; }

        public double Y { get; }

        public double Z { get; }

        public static bool operator ==(Vector3d left, Vector3d right) => left.Equals(right);

        public static bool operator !=(Vector3d left, Vector3d right) => !left.Equals(right);

        public Vector3d AcrossUnity() => new Vector3d(-X, Y, Z);

        public bool Equals(Vector3d other) => X.Equals(other.X) && Y.Equals(other.Y) && Z.Equals(other.Z);

        public override bool Equals(object? obj) => obj is Vector3d other && Equals(other);

        public override int GetHashCode() => HashCode.Combine(X, Y, Z);

        public override string ToString() => FormattableString.Invariant($"({X:R}, {Y:R}, {Z:R})");
    }
}
