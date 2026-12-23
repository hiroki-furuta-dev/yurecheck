using System;
using Xunit;

namespace Yurecheck.Trace.Tests
{
    public class CoordinatesTests
    {
        private const int Digits = 12;
        private const double Sixth = 1.0 / 6.0;

        private static readonly Vector3d[] UnitCorner =
        {
            new Vector3d(0.0, 0.0, 0.0),
            new Vector3d(1.0, 0.0, 0.0),
            new Vector3d(0.0, 1.0, 0.0),
            new Vector3d(0.0, 0.0, 1.0),
        };

        private static readonly Vector3d[] UnityCorner =
        {
            new Vector3d(0.0, 0.0, 0.0),
            new Vector3d(-1.0, 0.0, 0.0),
            new Vector3d(0.0, 1.0, 0.0),
            new Vector3d(0.0, 0.0, 1.0),
        };

        private static readonly int[] CanonicalWinding = { 0, 2, 1, 0, 1, 3, 0, 3, 2, 1, 2, 3 };
        private static readonly int[] UnityWinding = { 0, 1, 2, 0, 3, 1, 0, 2, 3, 1, 3, 2 };
        private static readonly int[] FourIndices = { 0, 1, 2, 3 };
        private static readonly int[] TwoIndices = { 0, 1 };

        private static readonly Basis QuarterTurn =
            new Basis(new Vector3d(0.0, 1.0, 0.0), new Vector3d(-1.0, 0.0, 0.0), new Vector3d(0.0, 0.0, 1.0));

        [Fact]
        public void Unityからの変換はUniVRMのVRM1取り込みと同じXの反転で非対称の目印が正しい側に出る()
        {
            Basis basis = Coordinates.UnityToCanonical;
            Assert.Equal(new Vector3d(0.0, 1.0, 0.0), Coordinates.Apply(basis, new Vector3d(0.0, 1.0, 0.0)));
            Assert.Equal(new Vector3d(0.2, 1.0, 0.0), Coordinates.Apply(basis, new Vector3d(-0.2, 1.0, 0.0)));
            Assert.Equal(new Vector3d(0.0, 1.3, 0.0), Coordinates.Apply(basis, new Vector3d(0.0, 1.3, 0.0)));
            Assert.Equal(new Vector3d(0.0, 1.0, 0.1), Coordinates.Apply(basis, new Vector3d(0.0, 1.0, 0.1)));
            Assert.Equal(-1.0, Coordinates.Determinant(basis));
        }

        [Fact]
        public void 鏡映の変換では巻き順を反転し閉じた四面体の体積が正()
        {
            Basis basis = Coordinates.UnityToCanonical;
            var points = Coordinates.Converted(basis, UnityCorner);
            var indices = Coordinates.Reoriented(basis, UnityWinding);
            Assert.Equal(UnitCorner, points);
            Assert.Equal(CanonicalWinding, indices);
            Assert.Equal(Sixth, Coordinates.SignedVolume(points, indices), Digits);
        }

        [Fact]
        public void 鏡映の変換で位置だけを写すと四面体の体積が負になる()
        {
            var points = Coordinates.Converted(Coordinates.UnityToCanonical, UnityCorner);
            Assert.Equal(-Sixth, Coordinates.SignedVolume(points, UnityWinding), Digits);
        }

        [Fact]
        public void 鏡映でない変換では巻き順を変えない()
        {
            var points = Coordinates.Converted(QuarterTurn, UnitCorner);
            Assert.Equal(new Vector3d(0.0, 1.0, 0.0), points[1]);
            Assert.Equal(new Vector3d(-1.0, 0.0, 0.0), points[2]);
            Assert.Equal(1.0, Coordinates.Determinant(QuarterTurn));
            Assert.Equal(CanonicalWinding, Coordinates.Reoriented(QuarterTurn, CanonicalWinding));
            Assert.Equal(Sixth, Coordinates.SignedVolume(points, CanonicalWinding), Digits);
        }

        [Fact]
        public void 三角形の頂点の番号の数が3の倍数でなければ受け付けない()
        {
            var error = Assert.Throws<ArgumentException>(
                () => Coordinates.Reoriented(Coordinates.UnityToCanonical, FourIndices));
            Assert.StartsWith("三角形の頂点の番号の数が 3 の倍数でない。直し方: ", error.Message, StringComparison.Ordinal);
            Assert.Throws<ArgumentException>(() => Coordinates.SignedVolume(UnitCorner, TwoIndices));
        }

        [Fact]
        public void 渡されなかった引数は名前を添えて拒む()
        {
            Assert.Equal("basis", Assert.Throws<ArgumentNullException>(() => Coordinates.Apply(null!, default)).ParamName);
            Assert.Equal("basis", Assert.Throws<ArgumentNullException>(() => Coordinates.Determinant(null!)).ParamName);
            Assert.Equal(
                "basis",
                Assert.Throws<ArgumentNullException>(() => Coordinates.Converted(null!, Array.Empty<Vector3d>())).ParamName);
            Assert.Equal(
                "points",
                Assert.Throws<ArgumentNullException>(() => Coordinates.Converted(QuarterTurn, null!)).ParamName);
            Assert.Equal(
                "indices",
                Assert.Throws<ArgumentNullException>(() => Coordinates.Reoriented(QuarterTurn, null!)).ParamName);
            Assert.Equal(
                "points",
                Assert.Throws<ArgumentNullException>(() => Coordinates.SignedVolume(null!, CanonicalWinding)).ParamName);
        }

        [Fact]
        public void ベクトルは成分が同じなら等しい()
        {
            var one = new Vector3d(1.0, -2.0, 0.5);
            Assert.True(one == new Vector3d(1.0, -2.0, 0.5));
            Assert.True(one != new Vector3d(1.0, -2.0, 0.25));
            Assert.True(one.Equals((object)new Vector3d(1.0, -2.0, 0.5)));
            Assert.False(one.Equals("(1, -2, 0.5)"));
            Assert.Equal(one.GetHashCode(), new Vector3d(1.0, -2.0, 0.5).GetHashCode());
            Assert.Equal("(1, -2, 0.5)", one.ToString());
        }
    }
}
