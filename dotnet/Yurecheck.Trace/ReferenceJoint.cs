using System;
using System.Runtime.InteropServices;

namespace Yurecheck.Trace
{
    [StructLayout(LayoutKind.Sequential)]
    public readonly struct ReferenceJoint : IEquatable<ReferenceJoint>
    {
        public ReferenceJoint(
            Vector3d translation,
            Quaterniond rotation,
            double hitRadius,
            double stiffness,
            double gravityPower,
            Vector3d gravityDirection,
            double dragForce)
        {
            Translation = translation;
            Rotation = rotation;
            HitRadius = hitRadius;
            Stiffness = stiffness;
            GravityPower = gravityPower;
            GravityDirection = gravityDirection;
            DragForce = dragForce;
        }

        public Vector3d Translation { get; }

        public Quaterniond Rotation { get; }

        public double HitRadius { get; }

        public double Stiffness { get; }

        public double GravityPower { get; }

        public Vector3d GravityDirection { get; }

        public double DragForce { get; }

        public static bool operator ==(ReferenceJoint left, ReferenceJoint right) => left.Equals(right);

        public static bool operator !=(ReferenceJoint left, ReferenceJoint right) => !left.Equals(right);

        public bool Equals(ReferenceJoint other) =>
            Translation.Equals(other.Translation)
            && Rotation.Equals(other.Rotation)
            && HitRadius.Equals(other.HitRadius)
            && Stiffness.Equals(other.Stiffness)
            && GravityPower.Equals(other.GravityPower)
            && GravityDirection.Equals(other.GravityDirection)
            && DragForce.Equals(other.DragForce);

        public override bool Equals(object? obj) => obj is ReferenceJoint other && Equals(other);

        public override int GetHashCode() => HashCode.Combine(Translation, Rotation, HitRadius, Stiffness, GravityPower, GravityDirection, DragForce);
    }
}
