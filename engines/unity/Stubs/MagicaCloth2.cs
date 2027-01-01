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

        public static SimulationManager Simulation { get; } = new SimulationManager();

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

            public DataChunk particleChunk { get; set; }
        }
    }

    internal sealed class SimulationManager
    {
        public ExNativeArray<float3> oldPosArray { get; } = new ExNativeArray<float3>();
    }

    internal sealed class ExNativeArray<T>
    {
        private readonly Dictionary<int, T> kept = new Dictionary<int, T>();

        public T this[int index]
        {
            get => kept[index];
            set => kept[index] = value;
        }
    }

    internal readonly struct DataChunk
    {
        public DataChunk(int sindex, int length)
        {
            startIndex = sindex;
            dataLength = length;
        }

        public int startIndex { get; }

        public int dataLength { get; }
    }

    internal readonly struct VertexAttribute
    {
        private VertexAttribute(byte value)
        {
            Value = value;
        }

        public static VertexAttribute Fixed { get; } = new VertexAttribute(1);

        public static VertexAttribute Move { get; } = new VertexAttribute(2);

        public byte Value { get; }
    }

    internal abstract class MagicaCloth : MonoBehaviour
    {
        public ClothSerializeData SerializeData { get; } = new ClothSerializeData();

        public abstract ClothProcess Process { get; }

        public abstract ClothSerializeData2 GetSerializeData2();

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

        public List<Renderer> sourceRenderers { get; } = new List<Renderer>();

        public List<Transform> rootBones { get; } = new List<Transform>();

        public float rootRotation { get; set; } = 0.5f;

        public ClothUpdateMode updateMode { get; set; }

        public CullingSettings cullingSettings { get; } = new CullingSettings();

        public float gravity { get; set; }

        public float3 gravityDirection { get; set; }

        public float stablizationTimeAfterReset { get; set; } = 0.1f;

        public CurveSerializeData? damping { get; set; }

        public CurveSerializeData? radius { get; set; }

        public AngleConstraint.RestorationSerializeData angleRestorationConstraint { get; } =
            new AngleConstraint.RestorationSerializeData();

        public SelfCollisionConstraint.SerializeData selfCollisionConstraint { get; } =
            new SelfCollisionConstraint.SerializeData();
    }

    internal sealed class ClothSerializeData2
    {
        public List<VertexAttribute[]> vertexAttributeList { get; } = new List<VertexAttribute[]>();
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
