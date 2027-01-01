using System.Collections.Generic;
using System.IO;
using System.Linq;
using MagicaCloth2;
using UnityEngine;
using Yurecheck.Trace;
using Yurecheck.Unity;

namespace Yurecheck.Magica
{
    internal sealed class MagicaMeshTool : MagicaDrive, IClothRig
    {
        private const string MeshTool = "magicacloth2_mesh";
        private const string Worn = "yrcf";
        private const float Gravity = 9.81f;

        private static readonly int[] Pins = { 0, 3 };

        private readonly TransformRig rig;
        private readonly MagicaCloth cloth;

        public MagicaMeshTool(Job job, TransformRig rig)
            : base(job)
        {
            SkinnedMeshRenderer skin = rig.Skins[Worn].FirstOrDefault()
                ?? throw new InvalidDataException(
                    $"素材に布のメッシュ {Worn} が無い。直し方: cloth_suite の write で、仕事と素材を一緒に書き出す");
            int vertices = skin.sharedMesh.vertices.Length;
            this.rig = rig;
            cloth = Built(skin.gameObject, sewn => Dress(sewn, skin, vertices));
            Start(new[] { cloth }, vertices);
        }

        public IReadOnlyList<string> SolverMeshes { get; } = new[] { Worn };

        public IReadOnlyList<string> RenderMeshes => SolverMeshes;

        public int Count => rig.Count;

        [RuntimeInitializeOnLoadMethod(RuntimeInitializeLoadType.BeforeSceneLoad)]
        public static void Register() =>
            Runner.Register(MeshTool, typeof(MagicaCloth).Assembly, (job, rig) => new MagicaMeshTool(job, rig));

        public override void Adjust(int bone, ReferenceJoint joint) => throw new InvalidDataException(
            "MagicaCloth 2 の MeshCloth の布に、骨の関節のつまみは渡せない。直し方: つまみの無い仕事を渡す");

        public RigidPose Local(int bone) => rig.Local(bone);

        public RigidPose World(int bone) => rig.World(bone);

        public void Place(int bone, RigidPose local) => rig.Place(bone, local);

        public IReadOnlyList<Vector3d> Vertices(string mesh) => rig.Vertices(mesh);

        public IReadOnlyList<Vector3d> SolverVertices(string mesh)
        {
            DataChunk chunk = MagicaManager.Team.GetTeamDataRef(cloth.Process.TeamId).particleChunk;
            return Enumerable.Range(chunk.startIndex, chunk.dataLength)
                .Select(place => MagicaManager.Simulation.oldPosArray[place])
                .Select(point => new Vector3d(point.x, point.y, point.z))
                .ToArray();
        }

        public IReadOnlyList<Vector3d> RenderVertices(string mesh) => rig.Vertices(mesh);

        private static void Dress(MagicaCloth cloth, SkinnedMeshRenderer skin, int vertices)
        {
            ClothSerializeData data = cloth.SerializeData;
            data.clothType = ClothProcess.ClothType.MeshCloth;
            data.sourceRenderers.Add(skin);
            data.gravity = Gravity;
            data.stablizationTimeAfterReset = 0.0f;
            cloth.GetSerializeData2().vertexAttributeList.Add(Enumerable.Range(0, vertices)
                .Select(index => Pins.Contains(index) ? VertexAttribute.Fixed : VertexAttribute.Move)
                .ToArray());
        }
    }
}
