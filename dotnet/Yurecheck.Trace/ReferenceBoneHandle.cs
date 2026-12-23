using System;
using System.Runtime.InteropServices;

namespace Yurecheck.Trace
{
    internal sealed class ReferenceBoneHandle : SafeHandle
    {
        public ReferenceBoneHandle()
            : base(IntPtr.Zero, true)
        {
        }

        public override bool IsInvalid => handle == IntPtr.Zero;

        protected override bool ReleaseHandle()
        {
            NativeMethods.BoneDestroy(handle);
            return true;
        }
    }
}
