using System;

namespace Yurecheck.Trace
{
    public interface ISpringTool : IDisposable
    {
        void Reset();

        double Advance(double dt);
    }
}
