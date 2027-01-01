using System.IO;
using System.Linq;
using System.Threading.Tasks;
using UnityEngine;
using Yurecheck.Trace;
using Yurecheck.Unity;

namespace Yurecheck.UnityCloth
{
    internal sealed class ClothTool : IFrameTool
    {
        private const string Name = "unity_cloth";
        private const string Worn = "yrcf";
        private const float SolverHz = 960.0f;

        private static readonly int[] Pins = { 0, 3 };

        private readonly SkinnedMeshRenderer skin;
        private readonly float fixedStep = Time.fixedDeltaTime;
        private readonly float captured = Time.captureDeltaTime;
        private Cloth cloth;
        private bool stale;

        public ClothTool(TransformRig rig)
        {
            skin = rig.Skins[Worn].FirstOrDefault()
                ?? throw new InvalidDataException(
                    $"素材に布のメッシュ {Worn} が無い。直し方: cloth_suite の write で、仕事と素材を一緒に書き出す");
            skin.updateWhenOffscreen = true;
            cloth = Sewn(skin);
        }

        [RuntimeInitializeOnLoadMethod(RuntimeInitializeLoadType.BeforeSceneLoad)]
        public static void Register() =>
            Runner.Register(Name, typeof(Cloth).Assembly, (job, rig) => new ClothTool(rig));

        public void Reset() => stale = true;

        public void Adjust(int bone, ReferenceJoint joint) => throw new InvalidDataException(
            "UnityEngine.Cloth の布に、骨の関節のつまみは渡せない。直し方: つまみの無い仕事を渡す");

        public async Task Frame(double dt)
        {
            Time.captureDeltaTime = (float)dt;
            Time.fixedDeltaTime = (float)dt;
            if (stale)
            {
                Object.DestroyImmediate(cloth);
                await Awaitable.EndOfFrameAsync();
                cloth = Sewn(skin);
                stale = false;
            }

            await Awaitable.EndOfFrameAsync();
        }

        public double Advance(double dt) => Time.deltaTime;

        public void Dispose()
        {
            Time.captureDeltaTime = captured;
            Time.fixedDeltaTime = fixedStep;
        }

        private static Cloth Sewn(SkinnedMeshRenderer skin)
        {
            Cloth cloth = skin.gameObject.AddComponent<Cloth>();
            cloth.clothSolverFrequency = SolverHz;
            ClothSkinningCoefficient[] reach = cloth.coefficients;
            for (int index = 0; index < reach.Length; index++)
            {
                reach[index].maxDistance = Pins.Contains(index) ? 0.0f : float.MaxValue;
            }

            cloth.coefficients = reach;
            return cloth;
        }
    }
}
