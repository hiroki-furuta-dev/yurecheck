using System;
using System.Runtime.InteropServices;

namespace Yurecheck.Trace
{
    internal static class NativeMethods
    {
        private const string Library = "yurecheck_refsolver";

        [DllImport(Library, EntryPoint = "yrc_bone_create", CallingConvention = CallingConvention.Cdecl)]
        [DefaultDllImportSearchPaths(DllImportSearchPath.SafeDirectories)]
        internal static extern int BoneCreate(
            uint abiMajor,
            [In] ReferenceJoint[] joints,
            uint jointCount,
            out ReferenceBoneHandle bone);

        [DllImport(Library, EntryPoint = "yrc_bone_reset", CallingConvention = CallingConvention.Cdecl)]
        [DefaultDllImportSearchPaths(DllImportSearchPath.SafeDirectories)]
        internal static extern int BoneReset(ReferenceBoneHandle bone, in ReferenceFrame frame);

        [DllImport(Library, EntryPoint = "yrc_bone_set_joint", CallingConvention = CallingConvention.Cdecl)]
        [DefaultDllImportSearchPaths(DllImportSearchPath.SafeDirectories)]
        internal static extern int BoneSetJoint(ReferenceBoneHandle bone, uint index, in ReferenceJoint joint);

        [DllImport(Library, EntryPoint = "yrc_bone_step", CallingConvention = CallingConvention.Cdecl)]
        [DefaultDllImportSearchPaths(DllImportSearchPath.SafeDirectories)]
        internal static extern int BoneStep(
            ReferenceBoneHandle bone,
            in ReferenceFrame frame,
            double dt,
            [In] ReferenceCapsule[] colliders,
            uint colliderCount);

        [DllImport(Library, EntryPoint = "yrc_bone_read", CallingConvention = CallingConvention.Cdecl)]
        [DefaultDllImportSearchPaths(DllImportSearchPath.SafeDirectories)]
        internal static extern int BoneRead(
            ReferenceBoneHandle bone,
            [Out] Quaterniond[] rotations,
            [Out] Vector3d[] positions,
            uint jointCount,
            [Out] Vector3d[] tails,
            uint tailCount);

        [DllImport(Library, EntryPoint = "yrc_bone_destroy", CallingConvention = CallingConvention.Cdecl)]
        [DefaultDllImportSearchPaths(DllImportSearchPath.SafeDirectories)]
        internal static extern void BoneDestroy(IntPtr bone);
    }
}
