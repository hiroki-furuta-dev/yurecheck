import math
import sys
from collections.abc import Iterator, Sequence
from pathlib import Path

from yurecheck.assets.mesh import Mesh
from yurecheck.engine import breakage, denting, suite
from yurecheck.ext import arrays
from yurecheck.ext.arrays import Values
from yurecheck.judge import thresholds
from yurecheck.judge.thresholds import Thresholds
from yurecheck.metrics import breaking
from yurecheck.metrics.penetration import Dent
from yurecheck.render import drawing, movie
from yurecheck.render.drawing import Camera, Image, Part
from yurecheck.synthetic import dress, humanoid
from yurecheck.trace.canonical import FRONT, Vector
from yurecheck.trace.manifest import Rejected
from yurecheck.trace.store import Trace

WIDTH = 320
HEIGHT = 720
CLOSE = 3.0
LEVEL = 1e-6
SKIN = (0.9, 0.75, 0.65)
HAIR = (0.45, 0.33, 0.28)


def middle(points: Values) -> Vector:
    found = arrays.bounds(points)
    if found is None:
        raise Rejected("頂点が無い。直し方: 素材のメッシュを渡す")
    low, high = found
    return ((low[0] + high[0]) / 2.0, (low[1] + high[1]) / 2.0, (low[2] + high[2]) / 2.0)


def outward(start: Vector, end: Vector) -> Vector:
    across, along = end[0] - start[0], end[2] - start[2]
    reach = math.hypot(across, along)
    return FRONT if reach < LEVEL else (across / reach, 0.0, along / reach)


def closeup(body: Values, cloth: Values, found: Dent, length: float) -> Camera:
    center = middle(cloth) if found.place is None else found.place
    around = middle(body) if found.place is None else middle(arrays.frame(body, found.frame))
    return Camera(outward(around, center), center, CLOSE * length, WIDTH, HEIGHT)


def parts(body: Mesh, cloth: Mesh) -> tuple[Part, Part]:
    count = len(body.vertices)
    behind = tuple((first + count, second + count, third + count) for first, second, third in cloth.triangles)
    return (Part(body.triangles, SKIN), Part(behind, HAIR))


def film(trace: Trace, body: Mesh, cloth: Mesh, lines: Thresholds) -> Iterator[Image]:
    found = denting.dent(trace, body, cloth, lines)
    bodies, cloths = denting.worn(trace, body), denting.worn(trace, cloth)
    length = breaking.reach(trace, humanoid.SKELETON, breakage.PART)
    cameras = (*drawing.views(bodies, length, WIDTH, HEIGHT), closeup(bodies, cloths, found, length))
    painted = parts(body, cloth)
    for frame in range(trace.manifest.frames):
        points = arrays.join([arrays.frame(bodies, frame), arrays.frame(cloths, frame)])
        yield drawing.beside([drawing.draw(points, painted, camera) for camera in cameras])


def main(arguments: Sequence[str]) -> int:
    if len(arguments) != 3:
        sys.stderr.write("使い方: python -m yurecheck.engine.filming <結果のフォルダ> <実行の名前> <動画のファイル>\n")
        return 2
    directory, name, path = Path(arguments[0]), arguments[1], Path(arguments[2])
    cases = {entry.name: entry for entry in suite.cases()}
    if name not in cases:
        sys.stderr.write(f"実行 {name} が無い。直し方: 次のどれかを書く: {', '.join(cases)}\n")
        return 1
    lines = thresholds.load()
    try:
        trace = suite.reader(directory / "run", [cases[name]], lines)(name)
        rate = f"{trace.manifest.dt_den}/{trace.manifest.dt_num}"
        movie.write(film(trace, denting.BODY, dress.SPRING, lines), rate, path)
    except Rejected as error:
        sys.stderr.write(f"{error}\n")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
