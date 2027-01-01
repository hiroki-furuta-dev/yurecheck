using System;
using System.IO;
using System.Linq;
using MagicaCloth2;
using Unity.Jobs.LowLevel.Unsafe;
using UnityEngine;
using Yurecheck.Trace;
using TimeSpan = System.TimeSpan;

namespace Yurecheck.Magica
{
    internal abstract class MagicaDrive : ISpringTool, IPrepareTool
    {
        private const float HeldTime = 0.001f;
        private const int SplitVertices = 300;
        private const int SlowestHz = 30;
        private const int FastestHz = 150;

        private readonly int workers = JobsUtility.JobWorkerCount;
        private readonly float fixedStep = Time.fixedDeltaTime;
        private MagicaCloth[] cloths = Array.Empty<MagicaCloth>();

        protected MagicaDrive(Job job)
        {
            MagicaManager.SetSimulationFrequency(Frequency(job));
        }

        internal static TimeSpan BuildLimit { get; } = TimeSpan.FromSeconds(30);

        public void Prepare(double dt)
        {
            float step = (float)dt;
            Time.fixedDeltaTime = step;
            foreach (MagicaCloth cloth in cloths)
            {
                ref var team = ref MagicaManager.Team.GetTeamDataRef(cloth.Process.TeamId);
                team.nowUpdateTime = 0.0f;
                team.time = HeldTime * step;
                team.frameUpdateTime = HeldTime * step;
            }

            MagicaManager.afterEarlyUpdateDelegate?.Invoke();
            MagicaManager.afterFixedUpdateDelegate?.Invoke();
        }

        public void Reset()
        {
            foreach (MagicaCloth cloth in cloths)
            {
                cloth.ResetCloth(false);
            }
        }

        public abstract void Adjust(int bone, ReferenceJoint joint);

        public double Advance(double dt)
        {
            MagicaManager.afterLateUpdateDelegate?.Invoke();
            MagicaManager.afterDelayedDelegate?.Invoke();
            MagicaManager.afterRenderingDelegate?.Invoke();
            return (float)dt;
        }

        public void Dispose()
        {
            JobsUtility.JobWorkerCount = workers;
            Time.fixedDeltaTime = fixedStep;
        }

        protected static MagicaCloth Built(GameObject owner, Action<MagicaCloth> dress)
        {
            MagicaCloth cloth = owner.AddComponent<MagicaCloth>();
            ClothSerializeData data = cloth.SerializeData;
            data.updateMode = ClothUpdateMode.UnityPhysics;
            data.cullingSettings.cameraCullingMode = CullingSettings.CameraCullingMode.Off;
            dress(cloth);
            BuildPump.Run(() => cloth.BuildAndRun(), () => cloth.Process.IsRunning(), BuildLimit);
            return cloth;
        }

        protected void Start(MagicaCloth[] built, int vertices)
        {
            cloths = built;
            if (vertices >= SplitVertices || cloths.Any(Collides))
            {
                JobsUtility.JobWorkerCount = 0;
            }

            MagicaManager.afterRenderingDelegate?.Invoke();
        }

        private static int Frequency(Job job) =>
            job.DtNumerator == 1 && job.DtDenominator >= SlowestHz && job.DtDenominator <= FastestHz
                ? job.DtDenominator
                : throw new InvalidDataException(
                    $"MagicaCloth で流せない刻み: {job.DtNumerator}/{job.DtDenominator} 秒。"
                    + $"直し方: 1/{SlowestHz}〜1/{FastestHz} 秒で、分子が 1 の刻みにする");

        private static bool Collides(MagicaCloth cloth) =>
            cloth.SerializeData.selfCollisionConstraint.selfMode != SelfCollisionConstraint.SelfCollisionMode.None;
    }
}
