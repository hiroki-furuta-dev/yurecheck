using System.Collections.Generic;
using System.IO;
using System.Linq;
using MagicaCloth2;
using Unity.Jobs.LowLevel.Unsafe;
using Unity.Mathematics;
using UnityEngine;
using Yurecheck.Trace;
using Yurecheck.Unity;
using TimeSpan = System.TimeSpan;

namespace Yurecheck.Magica
{
    internal sealed class MagicaTool : ISpringTool, IPrepareTool
    {
        private const string BoneTool = "magicacloth2_bone";
        private const float HeldTime = 0.001f;
        private const int SplitVertices = 300;
        private const int SlowestHz = 30;
        private const int FastestHz = 150;

        private static readonly TimeSpan BuildLimit = TimeSpan.FromSeconds(30);

        private readonly Dictionary<int, MagicaCloth> worn;
        private readonly MagicaCloth[] cloths;
        private readonly int workers = JobsUtility.JobWorkerCount;
        private readonly float fixedStep = Time.fixedDeltaTime;

        public MagicaTool(Job job, TransformRig rig)
        {
            MagicaManager.SetSimulationFrequency(Frequency(job));
            var moving = new SortedSet<int>(job.Ticks.SelectMany(tick => tick.Knobs).Select(knob => knob.Key));
            int[] roots = moving.Select(bone => Root(bone, job.BoneParents, moving)).Distinct().ToArray();
            if (roots.Length == 0)
            {
                throw new InvalidDataException("揺らす骨が分からない。直し方: 最初の刻みに、揺らす鎖の骨のつまみ(knob)を書く");
            }

            Dictionary<int, MagicaCloth> built = roots.ToDictionary(root => root, root => Built(rig.Bone(root)));
            worn = moving.ToDictionary(bone => bone, bone => built[Root(bone, job.BoneParents, moving)]);
            cloths = built.Values.ToArray();
            int vertices = roots.Sum(root => rig.Bone(root).GetComponentsInChildren<Transform>(true).Length);
            if (vertices >= SplitVertices || cloths.Any(Collides))
            {
                JobsUtility.JobWorkerCount = 0;
            }

            MagicaManager.afterRenderingDelegate?.Invoke();
        }

        [RuntimeInitializeOnLoadMethod(RuntimeInitializeLoadType.BeforeSceneLoad)]
        public static void Register() =>
            Runner.Register(BoneTool, typeof(MagicaCloth).Assembly, (job, rig) => new MagicaTool(job, rig));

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

        public void Adjust(int bone, ReferenceJoint joint)
        {
            MagicaCloth cloth = worn[bone];
            ClothSerializeData data = cloth.SerializeData;
            Vector3d down = joint.GravityDirection.AcrossUnity();
            data.gravity = (float)joint.GravityPower;
            data.gravityDirection = new float3((float)down.X, (float)down.Y, (float)down.Z);
            data.damping = new CurveSerializeData((float)joint.DragForce);
            data.radius = new CurveSerializeData((float)joint.HitRadius);
            data.angleRestorationConstraint.stiffness = new CurveSerializeData((float)joint.Stiffness);
            cloth.SetParameterChange();
        }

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

        private static int Frequency(Job job) =>
            job.DtNumerator == 1 && job.DtDenominator >= SlowestHz && job.DtDenominator <= FastestHz
                ? job.DtDenominator
                : throw new InvalidDataException(
                    $"MagicaCloth で流せない刻み: {job.DtNumerator}/{job.DtDenominator} 秒。"
                    + $"直し方: 1/{SlowestHz}〜1/{FastestHz} 秒で、分子が 1 の刻みにする");

        private static int Root(int bone, IReadOnlyList<int> parents, SortedSet<int> moving)
        {
            int root = bone;
            for (int above = parents[bone]; above >= 0; above = parents[above])
            {
                root = moving.Contains(above) ? above : root;
            }

            return root;
        }

        private static MagicaCloth Built(Transform root)
        {
            MagicaCloth cloth = root.gameObject.AddComponent<MagicaCloth>();
            ClothSerializeData data = cloth.SerializeData;
            data.clothType = ClothProcess.ClothType.BoneCloth;
            data.rootBones.Add(root);
            data.rootRotation = 0.0f;
            data.updateMode = ClothUpdateMode.UnityPhysics;
            data.cullingSettings.cameraCullingMode = CullingSettings.CameraCullingMode.Off;
            BuildPump.Run(() => cloth.BuildAndRun(), () => cloth.Process.IsRunning(), BuildLimit);
            return cloth;
        }

        private static bool Collides(MagicaCloth cloth) =>
            cloth.SerializeData.selfCollisionConstraint.selfMode != SelfCollisionConstraint.SelfCollisionMode.None;
    }
}
