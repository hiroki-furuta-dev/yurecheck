using System;

namespace Yurecheck.Trace
{
    public interface ISpringTool : IDisposable
    {
        void Reset();

        void Adjust(int bone, ReferenceJoint joint);

        double Advance(double dt);
    }
}
