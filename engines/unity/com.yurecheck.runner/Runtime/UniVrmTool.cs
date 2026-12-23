using UniVRM10;
using Yurecheck.Trace;

namespace Yurecheck.Unity
{
    internal sealed class UniVrmTool : ISpringTool
    {
        private readonly IVrm10SpringBoneRuntime spring;

        public UniVrmTool(Vrm10Instance instance)
        {
            spring = instance.Runtime.SpringBone;
        }

        public void Reset() => spring.RestoreInitialTransform();

        public double Advance(double dt)
        {
            float step = (float)dt;
            spring.Process(step);
            return step;
        }

        public void Dispose()
        {
        }
    }
}
