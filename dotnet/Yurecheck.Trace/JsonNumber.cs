using System;
using System.Globalization;
using System.Numerics;
using System.Text;

namespace Yurecheck.Trace
{
    internal static class JsonNumber
    {
        private const int FractionBits = 52;
        private const int ExponentMask = 0x7FF;
        private const int ExponentBias = 1075;
        private const int SmallestFixedPoint = -4;
        private const int LargestFixedPoint = 16;
        private const long FractionMask = (1L << FractionBits) - 1;

        public static string Written(double value)
        {
            if (double.IsNaN(value) || double.IsInfinity(value))
            {
                throw new ArgumentException(
                    "有限の数でない。直し方: NaN と無限大は JSON に書かず、診断の配列に残す",
                    nameof(value));
            }

            long bits = BitConverter.DoubleToInt64Bits(value);
            return (bits < 0 ? "-" : string.Empty) + Magnitude(bits & long.MaxValue);
        }

        private static string Magnitude(long bits)
        {
            if (bits == 0)
            {
                return "0.0";
            }

            string digits = Shortest(bits, out int point);
            return point > SmallestFixedPoint && point <= LargestFixedPoint
                ? Fixed(digits, point)
                : Exponential(digits, point - 1);
        }

        private static string Fixed(string digits, int point)
        {
            if (point <= 0)
            {
                return "0." + new string('0', -point) + digits;
            }

            return point >= digits.Length
                ? digits + new string('0', point - digits.Length) + ".0"
                : digits.Substring(0, point) + "." + digits.Substring(point);
        }

        private static string Exponential(string digits, int power)
        {
            string rest = digits.Length > 1 ? "." + digits.Substring(1) : string.Empty;
            string size = Math.Abs(power).ToString("00", CultureInfo.InvariantCulture);
            return digits.Substring(0, 1) + rest + (power < 0 ? "e-" : "e+") + size;
        }

        private static string Shortest(long bits, out int point)
        {
            int stored = (int)(bits >> FractionBits) & ExponentMask;
            long fraction = bits & FractionMask;
            long mantissa = stored == 0 ? fraction : fraction | (1L << FractionBits);
            int power = Math.Max(stored, 1) - ExponentBias;
            bool uneven = fraction == 0 && stored > 1;
            bool even = mantissa % 2 == 0;

            BigInteger below = BigInteger.One << Math.Max(power, 0);
            BigInteger above = uneven ? below * 2 : below;
            BigInteger rest = below * mantissa * (uneven ? 4 : 2);
            BigInteger scale = (BigInteger.One << Math.Max(-power, 0)) * (uneven ? 4 : 2);

            point = 0;
            while (Reaches(rest + above, scale, even))
            {
                scale *= 10;
                point++;
            }

            while (!Reaches((rest + above) * 10, scale, even))
            {
                rest *= 10;
                below *= 10;
                above *= 10;
                point--;
            }

            var digits = new StringBuilder();
            while (true)
            {
                BigInteger digit = BigInteger.DivRem(rest * 10, scale, out rest);
                below *= 10;
                above *= 10;
                bool low = Reaches(below, rest, even);
                bool high = Reaches(rest + above, scale, even);
                if (low || high)
                {
                    return digits.Append(Last(digit, low, high, (rest * 2).CompareTo(scale))).ToString();
                }

                digits.Append(digit);
            }
        }

        private static bool Reaches(BigInteger value, BigInteger limit, bool inclusive) =>
            inclusive ? value >= limit : value > limit;

        private static BigInteger Last(BigInteger digit, bool low, bool high, int half)
        {
            bool up = low && high ? half > 0 || (half == 0 && !digit.IsEven) : high;
            return up ? digit + 1 : digit;
        }
    }
}
