namespace Yurecheck.Trace
{
    public sealed class Basis
    {
        public Basis(Vector3d fromX, Vector3d fromY, Vector3d fromZ)
        {
            FromX = fromX;
            FromY = fromY;
            FromZ = fromZ;
        }

        public Vector3d FromX { get; }

        public Vector3d FromY { get; }

        public Vector3d FromZ { get; }
    }
}
