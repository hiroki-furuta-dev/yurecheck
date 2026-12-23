using System;
using System.Linq;

namespace Yurecheck.Unity
{
    internal static class Glb
    {
        private const int SizePlace = 8;
        private const int HeaderSize = 12;
        private const int ChunkHeaderSize = 8;

        private static readonly byte[] EmptyBinary = { 0, 0, 0, 0, (byte)'B', (byte)'I', (byte)'N', 0 };

        public static byte[] WithBinary(byte[] file)
        {
            if (HeaderSize + ChunkHeaderSize + BitConverter.ToUInt32(file, HeaderSize) != file.Length)
            {
                return file;
            }

            byte[] whole = file.Concat(EmptyBinary).ToArray();
            BitConverter.GetBytes((uint)whole.Length).CopyTo(whole, SizePlace);
            return whole;
        }
    }
}
