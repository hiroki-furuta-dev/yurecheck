using System;
using System.Runtime.InteropServices;

namespace Yurecheck.Trace
{
    [StructLayout(LayoutKind.Sequential)]
    public readonly struct ReferenceFrame : IEquatable<ReferenceFrame>
    {
        public ReferenceFrame(
            RigidPose driver,
            RigidPose center)
        {
            Driver = driver;
            Center = center;
        }

        public RigidPose Driver { get; }

        public RigidPose Center { get; }

        public static bool operator ==(ReferenceFrame left, ReferenceFrame right) => left.Equals(right);

        public static bool operator !=(ReferenceFrame left, ReferenceFrame right) => !left.Equals(right);

        public bool Equals(ReferenceFrame other) =>
            Driver.Equals(other.Driver)
            && Center.Equals(other.Center);

        public override bool Equals(object? obj) => obj is ReferenceFrame other && Equals(other);

        public override int GetHashCode() => HashCode.Combine(Driver, Center);
    }
}
