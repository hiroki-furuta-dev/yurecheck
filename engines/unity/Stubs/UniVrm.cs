using System;
using System.Threading.Tasks;

namespace UniGLTF
{
    public interface IAwaitCaller
    {
        Task NextFrame();
    }

    public sealed class ImmediateCaller : IAwaitCaller
    {
        public Task NextFrame() => Task.CompletedTask;
    }
}

namespace UniGLTF.SpringBoneJobs
{
    public sealed class FastSpringBoneBufferCombiner
    {
        public Unity.Jobs.JobHandle ReconstructIfDirty(Unity.Jobs.JobHandle handle)
        {
            GC.KeepAlive(this);
            return handle;
        }
    }
}

namespace UniGLTF.SpringBoneJobs.Blittables
{
    public readonly struct BlittableJointMutable
    {
        public BlittableJointMutable(
            float stiffnessForce = 0,
            float gravityPower = 0,
            Unity.Mathematics.float3 gravityDir = default,
            float dragForce = 0,
            float radius = 0) => GC.KeepAlive((stiffnessForce, gravityPower, gravityDir, dragForce, radius));
    }
}

namespace UniVRM10
{
    public enum ControlRigGenerationOption
    {
        None = 0,
        Generate = 1,
    }

    public interface IVrm10SpringBoneRuntime : IDisposable
    {
        void RestoreInitialTransform();

        void Process(float deltaTime);
    }

    internal sealed class Vrm10FastSpringboneRuntimeStandalone : IVrm10SpringBoneRuntime
    {
        public UniGLTF.SpringBoneJobs.FastSpringBoneBufferCombiner m_bufferCombiner { get; } =
            new UniGLTF.SpringBoneJobs.FastSpringBoneBufferCombiner();

        public void SetJointLevel(
            UnityEngine.Transform joint,
            UniGLTF.SpringBoneJobs.Blittables.BlittableJointMutable jointSettings) =>
            GC.KeepAlive((this, joint, jointSettings));

        public void RestoreInitialTransform() => GC.KeepAlive(this);

        public void Process(float deltaTime) => GC.KeepAlive(this);

        public void Dispose() => GC.KeepAlive(this);
    }

    public abstract class Vrm10Runtime
    {
        public abstract IVrm10SpringBoneRuntime SpringBone { get; }
    }

    public abstract class Vrm10Instance : UnityEngine.MonoBehaviour
    {
        public enum UpdateTypes
        {
            None,
            Update,
            LateUpdate,
        }

        public UpdateTypes UpdateType { get; set; }

        public abstract Vrm10Runtime Runtime { get; }
    }

    public static class Vrm10
    {
        public static Task<Vrm10Instance> LoadBytesAsync(
            byte[] bytes,
            bool canLoadVrm0X = true,
            ControlRigGenerationOption controlRigGenerationOption = ControlRigGenerationOption.Generate,
            UniGLTF.IAwaitCaller? awaitCaller = null,
            IVrm10SpringBoneRuntime? springboneRuntime = null) =>
            throw new NotSupportedException(
                $"{bytes} {canLoadVrm0X} {controlRigGenerationOption} {awaitCaller} {springboneRuntime}");
    }
}
