using System;
using System.Collections.Generic;
using System.Linq;
using UnityEngine;
using Yurecheck.Trace;

namespace Yurecheck.Unity
{
    internal sealed class TransformRig : IRig
    {
        private readonly Transform[] bones;
        private readonly ILookup<string, SkinnedMeshRenderer> skins;

        public TransformRig(Transform root, IReadOnlyList<string> names)
        {
            ILookup<string, Transform> found = root.GetComponentsInChildren<Transform>(true).ToLookup(bone => bone.name);
            bones = names.Select(name => Only(name, found[name].ToArray())).ToArray();
            skins = root.GetComponentsInChildren<SkinnedMeshRenderer>(true).ToLookup(skin => skin.name);
        }

        public int Count => bones.Length;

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
            SkinnedMeshRenderer skin = skins[mesh].Single();
            var baked = new Mesh();
            skin.BakeMesh(baked, true);
            Vector3d[] found = baked.vertices
                .Select(point => skin.transform.TransformPoint(point))
                .Select(point => new Vector3d(point.x, point.y, point.z))
                .ToArray();
            UnityEngine.Object.DestroyImmediate(baked);
            return found;
        }

        private static RigidPose Pose(Vector3 position, Quaternion rotation) => new RigidPose(
            new Vector3d(position.x, position.y, position.z),
            new Quaterniond(rotation.x, rotation.y, rotation.z, rotation.w));

        private static Transform Only(string name, Transform[] found) => found.Length == 1
            ? found[0]
            : throw new InvalidOperationException(
                $"骨 {name} が {found.Length} 本ある。直し方: 仕事と同じ素材を読み、骨の名前を1つずつにする");
    }
}
