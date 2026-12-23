using System;
using System.Buffers.Binary;
using System.Collections.Generic;
using System.Linq;
using System.Text;

namespace Yurecheck.Trace
{
    public sealed class ArrayBlock
    {
        private const int Prefix = 10;
        private const int Alignment = 64;

        private static readonly byte[] Magic = { 0x93, 0x4E, 0x55, 0x4D, 0x50, 0x59, 0x01, 0x00 };

        private readonly byte[] data;

        private ArrayBlock(string descr, IReadOnlyList<long> shape, int count, byte[] data)
        {
            if (shape is null)
            {
                throw new ArgumentNullException(nameof(shape));
            }

            if (shape.Count == 0 || shape.Aggregate(1L, (product, size) => product * size) != count)
            {
                throw new ArgumentException(
                    "配列の形と値の数が合わない。直し方: 1次元以上の形で、各次元の積を値の数にする",
                    nameof(shape));
            }

            Descr = descr;
            Shape = shape.ToArray();
            this.data = data;
        }

        public string Descr { get; }

        public IReadOnlyList<long> Shape { get; }

        public static ArrayBlock Of(IReadOnlyList<long> shape, ReadOnlySpan<double> values)
        {
            var data = new byte[values.Length * sizeof(double)];
            for (int index = 0; index < values.Length; index++)
            {
                BinaryPrimitives.WriteInt64LittleEndian(
                    data.AsSpan(index * sizeof(double)),
                    BitConverter.DoubleToInt64Bits(values[index]));
            }

            return new ArrayBlock("<f8", shape, values.Length, data);
        }

        public static ArrayBlock Of(IReadOnlyList<long> shape, ReadOnlySpan<float> values)
        {
            var data = new byte[values.Length * sizeof(float)];
            for (int index = 0; index < values.Length; index++)
            {
                BinaryPrimitives.WriteInt32LittleEndian(
                    data.AsSpan(index * sizeof(float)),
                    BitConverter.SingleToInt32Bits(values[index]));
            }

            return new ArrayBlock("<f4", shape, values.Length, data);
        }

        public static ArrayBlock Of(IReadOnlyList<long> shape, ReadOnlySpan<byte> values) =>
            new ArrayBlock("|u1", shape, values.Length, values.ToArray());

        public static string DigestOf(byte[] data) => TraceWriter.Digest(data);

        public string Digest() => DigestOf(data);

        public byte[] Npy()
        {
            string sizes = string.Join(", ", Shape) + (Shape.Count == 1 ? "," : string.Empty);
            string header = $"{{'descr': '{Descr}', 'fortran_order': False, 'shape': ({sizes}), }}";
            int used = Prefix + header.Length + 1;
            int length = header.Length + 1 + ((Alignment - (used % Alignment)) % Alignment);
            var size = new byte[sizeof(ushort)];
            BinaryPrimitives.WriteUInt16LittleEndian(size, (ushort)length);
            byte[] text = Encoding.ASCII.GetBytes(header.PadRight(length - 1) + "\n");
            return Magic.Concat(size).Concat(text).Concat(data).ToArray();
        }
    }
}
