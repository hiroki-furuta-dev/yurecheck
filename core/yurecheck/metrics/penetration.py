import math
from collections.abc import Sequence
from dataclasses import dataclass

from yurecheck.assets import shell
from yurecheck.assets.shell import Triangle
from yurecheck.ext import arrays, solids
from yurecheck.ext.arrays import Floats, Values
from yurecheck.trace.canonical import Vector
from yurecheck.trace.manifest import Rejected


@dataclass(frozen=True)
class Surface:
    rest: tuple[Vector, ...]
    triangles: tuple[Triangle, ...]


@dataclass(frozen=True)
class Dent:
    deepest_m: float
    frame: int
    share: float
    place: Vector | None = None


def checked(name: str, frames: Values, rest: Sequence[Vector], measure: str = "貫通") -> None:
    if arrays.shape(frames)[1:] != (len(rest), 3):
        raise Rejected(
            f"{name}の頂点の形が {arrays.shape(frames)} で、素材の {len(rest)} 頂点と違う。"
            "直し方: 素材と同じ頂点を同じ順で渡す"
        )
    if arrays.nonfinite(frames):
        raise Rejected(f"{name}の頂点に有限でない値がある。直し方: 層①の非有限で先に不合格にし、{measure}は測らない")


def corners(triangles: Sequence[Triangle]) -> list[list[float]]:
    return [[float(corner) for corner in triangle] for triangle in triangles]


def points(rest: Sequence[Vector]) -> Values:
    return arrays.of([list(point) for point in rest], "<f8")


def parts(body: Surface) -> list[Values]:
    return [arrays.of(corners(found.triangles), "<f8") for found in shell.shells(body.rest, body.triangles)]


def dent(body: Surface, cloth: Surface, bodies: Values, cloths: Values, spacing: float, slack: float) -> Dent:
    checked("体", bodies, body.rest)
    checked("揺れの面", cloths, cloth.rest)
    if arrays.shape(bodies)[0] != arrays.shape(cloths)[0]:
        raise Rejected("体と揺れの面の刻みの数が違う。直し方: 同じ実行の、同じ刻みの頂点を渡す")
    closed = parts(body)
    found = shell.samples(cloth.rest, cloth.triangles, spacing)
    owners = arrays.of([float(owner) for owner in found.owners], "<f8")
    places, shares = arrays.of(corners(found.corners), "<f8"), arrays.of([list(row) for row in found.shares], "<f8")
    faces, areas = arrays.of(corners(cloth.triangles), "<f8"), arrays.of(list(found.areas), "<f8")

    def depth(around: Values, over: Values) -> Floats:
        asked = solids.blended(over, places, shares)
        deepest = arrays.floats(arrays.of([0.0] * len(found.areas), "<f8"))
        for part in closed:
            reached = solids.touched(over, faces, around, part)
            deepest = solids.deepest(asked, owners, reached, around, part, deepest)
        return deepest

    rest = depth(points(body.rest), points(cloth.rest))
    worst: list[tuple[float, int]] = []
    dented: list[float] = []
    for index in range(arrays.shape(bodies)[0]):
        excess = solids.beyond(depth(arrays.frame(bodies, index), arrays.frame(cloths, index)), rest)
        worst.append(arrays.worst(excess))
        dented.append(solids.share(excess, areas, slack))
    deepest = max(value for value, _ in worst)
    frame = next(index for index, (value, _) in enumerate(worst) if value == deepest)
    asked = solids.blended(arrays.frame(cloths, frame), places, shares)
    x, y, z = arrays.numbers(arrays.rows(asked, worst[frame][1], 1))
    return Dent(deepest, frame, math.fsum(dented) / len(dented), (x, y, z) if deepest > 0.0 else None)
