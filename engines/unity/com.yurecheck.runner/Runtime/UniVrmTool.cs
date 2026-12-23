using UniGLTF.SpringBoneJobs.Blittables;
using Unity.Mathematics;
using UniVRM10;
using Yurecheck.Trace;

namespace Yurecheck.Unity
{
    internal sealed class UniVrmTool : ISpringTool
    {
        private readonly Vrm10FastSpringboneRuntimeStandalone spring;
        private readonly TransformRig rig;

        public UniVrmTool(Vrm10FastSpringboneRuntimeStandalone spring, TransformRig rig)
        {
            this.spring = spring;
            this.rig = rig;
            spring.m_bufferCombiner.ReconstructIfDirty(default).Complete();
        }

        public void Reset() => spring.RestoreInitialTransform();

        public void Adjust(int bone, ReferenceJoint joint)
        {
            Vector3d down = joint.GravityDirection.AcrossUnity();
            spring.SetJointLevel(rig.Bone(bone), new BlittableJointMutable(
                stiffnessForce: (float)joint.Stiffness,
                gravityPower: (float)joint.GravityPower,
                gravityDir: new float3((float)down.X, (float)down.Y, (float)down.Z),
                dragForce: (float)joint.DragForce,
                radius: (float)joint.HitRadius));
        }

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
