using System;
using System.Runtime.InteropServices;

namespace Yurecheck.Trace
{
    [StructLayout(LayoutKind.Sequential)]
    public readonly struct Quaterniond : IEquatable<Quaterniond>
    {
        public Quaterniond(double x, double y, double z, double w)
        {
            X = x;
            Y = y;
            Z = z;
            W = w;
        }

        public double X { get; }

        public double Y { get; }

        public double Z { get; }

        public double W { get; }

        public static bool operator ==(Quaterniond left, Quaterniond right) => left.Equals(right);

        public static bool operator !=(Quaterniond left, Quaterniond right) => !left.Equals(right);

        public bool Equals(Quaterniond other) =>
            X.Equals(other.X) && Y.Equals(other.Y) && Z.Equals(other.Z) && W.Equals(other.W);

        public override bool Equals(object? obj) => obj is Quaterniond other && Equals(other);

        public override int GetHashCode() => HashCode.Combine(X, Y, Z, W);

        public override string ToString() => FormattableString.Invariant($"({X:R}, {Y:R}, {Z:R}, {W:R})");
    }
}
