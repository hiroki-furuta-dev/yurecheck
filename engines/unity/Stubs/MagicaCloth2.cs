using System.Collections.Generic;
using Unity.Mathematics;
using UnityEngine;

namespace MagicaCloth2
{
    internal delegate void UpdateMethod();

    internal sealed class TimeSpan
    {
    }

    internal enum ClothUpdateMode
    {
        Normal,
        UnityPhysics,
    }

    internal static class MagicaManager
    {
        public static UpdateMethod? afterEarlyUpdateDelegate { get; set; }

        public static UpdateMethod? afterFixedUpdateDelegate { get; set; }

        public static UpdateMethod? afterLateUpdateDelegate { get; set; }

        public static UpdateMethod? afterDelayedDelegate { get; set; }

        public static UpdateMethod? afterRenderingDelegate { get; set; }

        public static TeamManager Team { get; } = new TeamManager();

        public static int Frequency { get; private set; }

        public static void SetSimulationFrequency(int freq) => Frequency = freq;
    }

    internal sealed class TeamManager
    {
        private readonly TeamData[] teams = new TeamData[8];

        public ref TeamData GetTeamDataRef(int teamId) => ref teams[teamId];

        internal struct TeamData
        {
            public float time { get; set; }

            public float nowUpdateTime { get; set; }

            public float frameUpdateTime { get; set; }
        }
    }

    internal abstract class MagicaCloth : MonoBehaviour
    {
        public ClothSerializeData SerializeData { get; } = new ClothSerializeData();

        public abstract ClothProcess Process { get; }

        public abstract bool BuildAndRun();

        public abstract void ResetCloth(bool keepPose);

        public abstract void SetParameterChange();
    }

    internal abstract class ClothProcess
    {
        internal enum ClothType
        {
            MeshCloth,
            BoneCloth,
        }

        public abstract int TeamId { get; }

        public abstract bool IsRunning();
    }

    internal sealed class ClothSerializeData
    {
        public ClothProcess.ClothType clothType { get; set; }

        public List<Transform> rootBones { get; } = new List<Transform>();

        public float rootRotation { get; set; } = 0.5f;

        public ClothUpdateMode updateMode { get; set; }

        public CullingSettings cullingSettings { get; } = new CullingSettings();

        public float gravity { get; set; }

        public float3 gravityDirection { get; set; }

        public CurveSerializeData? damping { get; set; }

        public CurveSerializeData? radius { get; set; }

        public AngleConstraint.RestorationSerializeData angleRestorationConstraint { get; } =
            new AngleConstraint.RestorationSerializeData();

        public SelfCollisionConstraint.SerializeData selfCollisionConstraint { get; } =
            new SelfCollisionConstraint.SerializeData();
    }

    internal sealed class CurveSerializeData
    {
        public CurveSerializeData(float value)
        {
            this.value = value;
        }

        public float value { get; }
    }

    internal sealed class CullingSettings
    {
        internal enum CameraCullingMode
        {
            Reset,
            Off,
        }

        public CameraCullingMode cameraCullingMode { get; set; }
    }

    internal static class AngleConstraint
    {
        internal sealed class RestorationSerializeData
        {
            public CurveSerializeData? stiffness { get; set; }
        }
    }

    internal static class SelfCollisionConstraint
    {
        internal enum SelfCollisionMode
        {
            None,
            FullMesh,
        }

        internal sealed class SerializeData
        {
            public SelfCollisionMode selfMode { get; set; }
        }
    }
}
