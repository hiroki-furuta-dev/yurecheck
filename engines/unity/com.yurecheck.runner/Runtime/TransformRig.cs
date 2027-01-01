using System;
using System.Collections.Generic;
using System.Linq;
using UnityEngine;
using Yurecheck.Trace;

namespace Yurecheck.Unity
{
    internal sealed class TransformRig : IClothRig
    {
        private readonly Transform[] bones;
        private readonly Transform root;

        public TransformRig(Transform root, IReadOnlyList<string> names)
        {
            ILookup<string, Transform> found = root.GetComponentsInChildren<Transform>(true).ToLookup(bone => bone.name);
            bones = names.Select(name => Only(name, found[name].ToArray())).ToArray();
            Skins = root.GetComponentsInChildren<SkinnedMeshRenderer>().ToLookup(skin => skin.name);
            this.root = root;
        }

        public ILookup<string, SkinnedMeshRenderer> Skins { get; }

        public IReadOnlyList<string> SolverMeshes =>
            Worn.Select(cloth => cloth.name).OrderBy(name => name, StringComparer.Ordinal).ToArray();

        public IReadOnlyList<string> RenderMeshes => SolverMeshes.Where(Skins.Contains).ToArray();

        public int Count => bones.Length;

        private Cloth[] Worn => root.GetComponentsInChildren<Cloth>(true);

        public Transform Bone(int bone) => bones[bone];

        public RigidPose Local(int bone) => Pose(bones[bone].localPosition, bones[bone].localRotation);

        public RigidPose World(int bone) => Pose(bones[bone].position, bones[bone].rotation);

        public void Place(int bone, RigidPose local)
        {
            bones[bone].localPosition =
                new Vector3((float)local.Position.X, (float)local.Position.Y, (float)local.Position.Z);
            bones[bone].localRotation = new Quaternion(
                (float)local.Rotation.X,
                (float)local.Rotation.Y,
                (float)local.Rotation.Z,
                (float)local.Rotation.W);
        }

        public IReadOnlyList<Vector3d> Vertices(string mesh)
        {
            SkinnedMeshRenderer skin = Skins[mesh].Single();
            var baked = new Mesh();
            skin.BakeMesh(baked, true);
            Vector3d[] found = Placed(skin.transform, baked.vertices);
            UnityEngine.Object.DestroyImmediate(baked);
            return found;
        }

        public IReadOnlyList<Vector3d> SolverVertices(string mesh)
        {
            Cloth cloth = Worn.Single(found => found.name == mesh);
            Transform origin = cloth.GetComponent<SkinnedMeshRenderer>()?.rootBone ?? cloth.transform;
            return Widened(cloth.vertices.Select(vertex => origin.position + (origin.rotation * vertex)));
        }

        public IReadOnlyList<Vector3d> RenderVertices(string mesh)
        {
            SkinnedMeshRenderer skin = Skins[mesh].Single();
            Matrix4x4[] bound = skin.sharedMesh.bindposes;
            Transform origin = skin.rootBone ?? skin.transform;
            Matrix4x4 worn = Matrix4x4.TRS(origin.position, origin.rotation, Vector3.one);
            skin.sharedMesh.bindposes = skin.bones.Select(bone => bone.worldToLocalMatrix * worn).ToArray();
            IReadOnlyList<Vector3d> found = Vertices(mesh);
            skin.sharedMesh.bindposes = bound;
            return found;
        }

        private static Vector3d[] Placed(Transform owner, Vector3[] points) =>
            Widened(points.Select(point => owner.TransformPoint(point)));

        private static Vector3d[] Widened(IEnumerable<Vector3> points) => points
            .Select(point => new Vector3d(point.x, point.y, point.z))
            .ToArray();

        private static RigidPose Pose(Vector3 position, Quaternion rotation) => new RigidPose(
            new Vector3d(position.x, position.y, position.z),
            new Quaterniond(rotation.x, rotation.y, rotation.z, rotation.w));

        private static Transform Only(string name, Transform[] found) => found.Length == 1
            ? found[0]
            : throw new InvalidOperationException(
                $"骨 {name} が {found.Length} 本ある。直し方: 仕事と同じ素材を読み、骨の名前を1つずつにする");
    }
}
