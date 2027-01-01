using System;
using System.Threading.Tasks;

namespace UniGLTF
{
    internal interface IAwaitCaller
    {
        Task NextFrame();
    }

    internal sealed class ImmediateCaller : IAwaitCaller
    {
        public Task NextFrame() => Task.CompletedTask;
    }
}

namespace UniGLTF.SpringBoneJobs
{
    internal sealed class FastSpringBoneBufferCombiner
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
    internal readonly struct BlittableJointMutable
    {
        public BlittableJointMutable(
            float stiffnessForce,
            float gravityPower,
            Unity.Mathematics.float3 gravityDir,
            float dragForce,
            float radius) => GC.KeepAlive((stiffnessForce, gravityPower, gravityDir, dragForce, radius));
    }
}

namespace UniVRM10
{
    internal enum ControlRigGenerationOption
    {
        None,
        Generate,
    }

    internal interface IVrm10SpringBoneRuntime : IDisposable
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

    internal abstract class Vrm10Runtime
    {
        public abstract IVrm10SpringBoneRuntime SpringBone { get; }
    }

    internal abstract class Vrm10Instance : UnityEngine.MonoBehaviour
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

    internal static class Vrm10
    {
        public static Func<byte[], Vrm10Instance> Loaded { get; set; } = bytes => throw new NotSupportedException($"{bytes}");

        public static Task<Vrm10Instance> LoadBytesAsync(
            byte[] bytes,
            bool canLoadVrm0X,
            ControlRigGenerationOption controlRigGenerationOption,
            UniGLTF.IAwaitCaller? awaitCaller,
            IVrm10SpringBoneRuntime? springboneRuntime)
        {
            GC.KeepAlive((canLoadVrm0X, controlRigGenerationOption, awaitCaller, springboneRuntime));
            return Task.FromResult(Loaded(bytes));
        }
    }
}
