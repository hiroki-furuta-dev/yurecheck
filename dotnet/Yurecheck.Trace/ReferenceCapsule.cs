using System;
using System.Runtime.InteropServices;

namespace Yurecheck.Trace
{
    [StructLayout(LayoutKind.Sequential)]
    public readonly struct ReferenceCapsule : IEquatable<ReferenceCapsule>
    {
        public ReferenceCapsule(
            Vector3d head,
            Vector3d tail,
            double radius)
        {
            Head = head;
            Tail = tail;
            Radius = radius;
        }

        public Vector3d Head { get; }

        public Vector3d Tail { get; }

        public double Radius { get; }

        public static bool operator ==(ReferenceCapsule left, ReferenceCapsule right) => left.Equals(right);

        public static bool operator !=(ReferenceCapsule left, ReferenceCapsule right) => !left.Equals(right);

        public bool Equals(ReferenceCapsule other) =>
            Head.Equals(other.Head)
            && Tail.Equals(other.Tail)
            && Radius.Equals(other.Radius);

        public override bool Equals(object? obj) => obj is ReferenceCapsule other && Equals(other);

        public override int GetHashCode() => HashCode.Combine(Head, Tail, Radius);
    }
}
