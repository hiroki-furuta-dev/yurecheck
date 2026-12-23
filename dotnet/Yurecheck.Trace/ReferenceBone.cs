using System;
using System.Collections.Generic;
using System.Linq;

namespace Yurecheck.Trace
{
    public sealed class ReferenceBone : IDisposable
    {
        public const int AbiMajor = 1;

        private readonly ReferenceBoneHandle handle;
        private readonly Quaterniond[] rotations;
        private readonly Vector3d[] positions;
        private readonly Vector3d[] tails;

        public ReferenceBone(IReadOnlyList<ReferenceJoint> joints)
        {
            if (joints is null || joints.Count == 0)
            {
                throw new ArgumentException("関節が無い。直し方: 鎖の関節を根元から順に渡す", nameof(joints));
            }

            rotations = new Quaterniond[joints.Count];
            positions = new Vector3d[joints.Count];
            tails = new Vector3d[joints.Count - 1];
            Confirm(NativeMethods.BoneCreate(AbiMajor, joints.ToArray(), (uint)joints.Count, out handle));
        }

        public IReadOnlyList<Quaterniond> Rotations => rotations;

        public IReadOnlyList<Vector3d> Positions => positions;

        public IReadOnlyList<Vector3d> Tails => tails;

        public static void Confirm(int status)
        {
            string? problem = status switch
            {
                0 => null,
                1 => "引数が合わない。直し方: 配列の数と関節の番号を、生成したときの鎖に合わせる",
                2 => $"ABI の版が違う。直し方: 版 {AbiMajor} の DLL を、この受け口と同じ commit から作り直す",
                _ => "DLL の中で失敗した。直し方: 同じ入力を ctest で流して原因を調べる",
            };
            if (problem != null)
            {
                throw new InvalidOperationException($"参照の DLL が {status} を返した。{problem}");
            }
        }

        public void Reset(ReferenceFrame frame) => Confirm(NativeMethods.BoneReset(handle, frame));

        public void SetJoint(int index, ReferenceJoint joint) =>
            Confirm(NativeMethods.BoneSetJoint(handle, checked((uint)index), joint));

        public void Step(ReferenceFrame frame, double dt, IReadOnlyList<ReferenceCapsule> colliders)
        {
            ReferenceCapsule[] given = colliders.ToArray();
            Confirm(NativeMethods.BoneStep(handle, frame, dt, given, (uint)given.Length));
            Read();
        }

        public void Read() => Confirm(NativeMethods.BoneRead(
            handle,
            rotations,
            positions,
            (uint)rotations.Length,
            tails,
            (uint)tails.Length));

        public void Dispose() => handle.Dispose();
    }
}
