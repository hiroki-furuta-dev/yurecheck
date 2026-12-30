import math
from collections.abc import Sequence
from dataclasses import dataclass

from yurecheck.assets import shell
from yurecheck.assets.shell import Samples, Triangle
from yurecheck.ext import arrays, solids
from yurecheck.ext.arrays import Floats, Values
from yurecheck.ext.solids import Solid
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


@dataclass(frozen=True)
class Probe:
    closed: tuple[Solid, ...]
    samples: Samples
    places: Values
    shares: Values
    rest: Floats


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


def probe(body: Surface, cloth: Surface, bodies: Values, cloths: Values, spacing: float) -> Probe:
    checked("体", bodies, body.rest)
    checked("揺れの面", cloths, cloth.rest)
    if arrays.shape(bodies)[0] != arrays.shape(cloths)[0]:
        raise Rejected("体と揺れの面の刻みの数が違う。直し方: 同じ実行の、同じ刻みの頂点を渡す")
    found = shell.samples(cloth.rest, cloth.triangles, spacing)
    places, shares = (arrays.of(corners(found.corners), "<f8"), arrays.of([list(row) for row in found.shares], "<f8"))
    closed = tuple(solids.solid(part) for part in parts(body))
    rest = solids.sunk(solids.blended(points(cloth.rest), places, shares), points(body.rest), closed)
    return Probe(closed, found, places, shares, rest)


def excess(found: Probe, body: Values, cloth: Values) -> Floats:
    return solids.beyond(solids.sunk(solids.blended(cloth, found.places, found.shares), body, found.closed), found.rest)


def by_triangle(
    body: Surface, cloth: Surface, bodies: Values, cloths: Values, frame: int, spacing: float
) -> tuple[float, ...]:
    found = probe(body, cloth, bodies, cloths, spacing)
    if not 0 <= frame < arrays.shape(bodies)[0]:
        raise Rejected(f"刻み {frame} が無い。直し方: 0〜{arrays.shape(bodies)[0] - 1} の刻みを渡す")
    deepest = [0.0] * len(cloth.triangles)
    depths = arrays.numbers(excess(found, arrays.frame(bodies, frame), arrays.frame(cloths, frame)))
    for owner, depth in zip(found.samples.owners, depths, strict=True):
        deepest[owner] = max(deepest[owner], depth)
    return tuple(deepest)


def dent(body: Surface, cloth: Surface, bodies: Values, cloths: Values, spacing: float, slack: float) -> Dent:
    found = probe(body, cloth, bodies, cloths, spacing)
    areas = arrays.of(list(found.samples.areas), "<f8")
    worst: list[tuple[float, int]] = []
    dented: list[float] = []
    for index in range(arrays.shape(bodies)[0]):
        depths = excess(found, arrays.frame(bodies, index), arrays.frame(cloths, index))
        worst.append(arrays.worst(depths))
        dented.append(solids.share(depths, areas, slack))
    deepest = max(value for value, _ in worst)
    frame = next(index for index, (value, _) in enumerate(worst) if value == deepest)
    asked = solids.blended(arrays.frame(cloths, frame), found.places, found.shares)
    x, y, z = arrays.numbers(arrays.rows(asked, worst[frame][1], 1))
    return Dent(deepest, frame, math.fsum(dented) / len(dented), (x, y, z) if deepest > 0.0 else None)
