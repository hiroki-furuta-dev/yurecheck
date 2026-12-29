import math
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

from yurecheck.assets import skeleton
from yurecheck.trace import canonical
from yurecheck.trace.canonical import Vector
from yurecheck.trace.manifest import Rejected

type Triangle = tuple[int, int, int]


@dataclass(frozen=True)
class Shell:
    triangles: tuple[Triangle, ...]


@dataclass(frozen=True)
class Samples:
    owners: tuple[int, ...]
    corners: tuple[Triangle, ...]
    shares: tuple[Vector, ...]
    areas: tuple[float, ...]


def edges(triangle: Triangle) -> tuple[tuple[int, int], ...]:
    first, second, third = triangle
    return ((first, second), (second, third), (third, first))


def top(above: dict[int, int], item: int) -> int:
    while above.setdefault(item, item) != item:
        above[item] = above.setdefault(above[item], above[item])
        item = above[item]
    return item


def groups(triangles: Sequence[Triangle]) -> list[list[Triangle]]:
    above: dict[int, int] = {}

    for triangle in triangles:
        for start, end in edges(triangle):
            above[top(above, start)] = top(above, end)
    found: dict[int, list[Triangle]] = {}
    for triangle in triangles:
        found.setdefault(top(above, triangle[0]), []).append(triangle)
    return list(found.values())


def volume(points: Sequence[Vector], triangles: Sequence[Triangle]) -> float:
    origin = next(iter(points))
    return math.fsum(
        skeleton.volume((origin, points[first], points[second], points[third])) for first, second, third in triangles
    )


def closed(triangles: Sequence[Triangle]) -> bool:
    counts = Counter(edge for triangle in triangles for edge in edges(triangle))
    return all(count == 1 and counts[(end, start)] == 1 for (start, end), count in counts.items())


def shells(points: Sequence[Vector], triangles: Sequence[Triangle]) -> tuple[Shell, ...]:
    if not triangles:
        raise Rejected("評価殻に三角形が無い。直し方: 体の表面を閉じた面にして渡す")
    found = groups(triangles)
    for number, part in enumerate(found):
        if not closed(part):
            raise Rejected(
                f"評価殻 {number} が閉じていないか、面の向きがそろっていない。"
                "直し方: 首や手首の穴をふさぎ、同じ位置の頂点を1つにまとめ、面の向きを外にそろえる"
            )
        if not volume(points, part) > 0.0:
            raise Rejected(
                f"評価殻 {number} の面が内側を向いている。直し方: 三角形の頂点の順を逆にする"
                "(内向きの殻では、体の中の点を外と数える)"
            )
    return tuple(Shell(tuple(part)) for part in found)


def cells(count: int) -> list[Vector]:
    size = 3.0 * count
    upright = [(row, column) for row in range(count) for column in range(count - row)]
    turned = [(row, column) for row in range(count) for column in range(count - 1 - row)]
    corners = [
        *((3.0 * row + 1.0, 3.0 * column + 1.0) for row, column in upright),
        *((3.0 * row + 2.0, 3.0 * column + 2.0) for row, column in turned),
    ]
    return [(first / size, second / size, (size - first - second) / size) for first, second in corners]


def samples(points: Sequence[Vector], triangles: Sequence[Triangle], spacing: float) -> Samples:
    owners: list[int] = []
    corners: list[Triangle] = []
    shares: list[Vector] = []
    areas: list[float] = []
    for number, triangle in enumerate(triangles):
        first, second, third = (points[corner] for corner in triangle)
        longest = max(math.dist(first, second), math.dist(second, third), math.dist(third, first))
        found = cells(max(1, math.ceil(longest / spacing)))
        normal = canonical.cross(skeleton.minus(second, first), skeleton.minus(third, first))
        owners.extend([number] * len(found))
        corners.extend([triangle] * len(found))
        shares.extend(found)
        areas.extend([math.hypot(*normal) / 2.0 / len(found)] * len(found))
    return Samples(tuple(owners), tuple(corners), tuple(shares), tuple(areas))
