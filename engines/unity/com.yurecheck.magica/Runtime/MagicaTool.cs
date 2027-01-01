using System.Collections.Generic;
using System.IO;
using System.Linq;
using MagicaCloth2;
using Unity.Mathematics;
using UnityEngine;
using Yurecheck.Trace;
using Yurecheck.Unity;

namespace Yurecheck.Magica
{
    internal sealed class MagicaTool : MagicaDrive
    {
        private const string BoneTool = "magicacloth2_bone";

        private readonly Dictionary<int, MagicaCloth> worn;

        public MagicaTool(Job job, TransformRig rig)
            : base(job)
        {
            var moving = new SortedSet<int>(job.Ticks.SelectMany(tick => tick.Knobs).Select(knob => knob.Key));
            int[] roots = moving.Select(bone => Root(bone, job.BoneParents, moving)).Distinct().ToArray();
            if (roots.Length == 0)
            {
                throw new InvalidDataException("揺らす骨が分からない。直し方: 最初の刻みに、揺らす鎖の骨のつまみ(knob)を書く");
            }

            Dictionary<int, MagicaCloth> built = roots.ToDictionary(root => root, root => Strand(rig.Bone(root)));
            worn = moving.ToDictionary(bone => bone, bone => built[Root(bone, job.BoneParents, moving)]);
            Start(
                built.Values.ToArray(),
                roots.Sum(root => rig.Bone(root).GetComponentsInChildren<Transform>(true).Length));
        }

        [RuntimeInitializeOnLoadMethod(RuntimeInitializeLoadType.BeforeSceneLoad)]
        public static void Register() =>
            Runner.Register(BoneTool, typeof(MagicaCloth).Assembly, (job, rig) => new MagicaTool(job, rig));

        public override void Adjust(int bone, ReferenceJoint joint)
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

        private static int Root(int bone, IReadOnlyList<int> parents, SortedSet<int> moving)
        {
            int root = bone;
            for (int above = parents[bone]; above >= 0; above = parents[above])
            {
                root = moving.Contains(above) ? above : root;
            }

            return root;
        }

        private static MagicaCloth Strand(Transform root) => Built(root.gameObject, cloth =>
        {
            ClothSerializeData data = cloth.SerializeData;
            data.clothType = ClothProcess.ClothType.BoneCloth;
            data.rootBones.Add(root);
            data.rootRotation = 0.0f;
        });
    }
}
