using System;
using System.Linq;

namespace Yurecheck.Trace
{
    public sealed class ReferenceTool : ISpringTool
    {
        private readonly IRig rig;
        private readonly Job job;
        private readonly int driver;
        private readonly ReferenceBone bone;

        public ReferenceTool(IRig rig, Job job)
        {
            this.rig = rig ?? throw new ArgumentNullException(nameof(rig));
            this.job = job ?? throw new ArgumentNullException(nameof(job));
            bone = new ReferenceBone(job.ChainJoints);
            driver = job.BoneParents[job.ChainBones[0]];
        }

        public void Reset()
        {
            bone.Reset(Frame());
            bone.Read();
            Write();
        }

        public void Adjust(int bone, ReferenceJoint joint) =>
            this.bone.SetJoint(job.ChainBones.ToList().IndexOf(bone), joint);

        public double Advance(double dt)
        {
            bone.Step(Frame(), dt, Array.Empty<ReferenceCapsule>());
            Write();
            return dt;
        }

        public void Dispose() => bone.Dispose();

        private ReferenceFrame Frame() => new ReferenceFrame(rig.World(driver).AcrossUnity(), RigidPose.Identity);

        private void Write()
        {
            for (int index = 0; index < job.ChainBones.Count; index++)
            {
                var local = new RigidPose(job.ChainJoints[index].Translation, bone.Rotations[index]);
                rig.Place(job.ChainBones[index], local.AcrossUnity());
            }
        }
    }
}
