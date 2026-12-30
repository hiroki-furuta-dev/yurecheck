import math
from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum

from yurecheck.assets import shell
from yurecheck.ext import arrays, cloth_ops
from yurecheck.ext.arrays import Values
from yurecheck.metrics import penetration
from yurecheck.metrics.penetration import Surface
from yurecheck.trace.manifest import Rejected

SHARE = 0.99
REACH = 2


class Norm(Enum):
    L1 = "l1"
    L2 = "l2"


@dataclass(frozen=True)
class Strain:
    value: float
    frame: int
    edge: tuple[int, int]


@dataclass(frozen=True)
class Growth:
    ratio: float
    frame: int


@dataclass(frozen=True)
class Gap:
    high_m: float
    most_m: float
    frame: int
    vertex: int


@dataclass(frozen=True)
class Match:
    gap: Gap
    motion: Gap | None
    shift: int
    shifted: Gap


@dataclass(frozen=True)
class Chamfer:
    norm: Norm
    each_m: tuple[float, ...]
    mean_m: float
    most_m: float
    frame: int
    length_m: float

    @property
    def mean_ratio(self) -> float:
        return self.mean_m / self.length_m

    @property
    def most_ratio(self) -> float:
        return self.most_m / self.length_m


def moving(name: str, frames: Values) -> None:
    sizes = arrays.shape(frames)
    if len(sizes) != 3 or sizes[2] != 3 or 0 in sizes:
        raise Rejected(f"{name}の形が {sizes} で、測れない。直し方: (刻み, 頂点, 3) の形で、1刻み・1頂点以上を渡す")
    if arrays.nonfinite(frames):
        raise Rejected(f"{name}に有限でない値がある。直し方: 層①の非有限で先に不合格にし、布の指標は測らない")


def worn(cloth: Surface, frames: Values) -> Values:
    moving("布の頂点", frames)
    penetration.checked("布", frames, cloth.rest, "布の伸び")
    if not all(math.isfinite(part) for point in cloth.rest for part in point):
        raise Rejected("素材の布の頂点に有限でない値がある。直し方: rest の頂点を、素材から読み直す")
    return arrays.of([[list(point) for point in cloth.rest]], "<f8")


def edges(cloth: Surface) -> list[tuple[int, int]]:
    return sorted({(min(edge), max(edge)) for triangle in cloth.triangles for edge in shell.edges(triangle)})


def strain(cloth: Surface, frames: Values) -> Strain:
    rest = worn(cloth, frames)
    pairs = edges(cloth)
    if not pairs:
        raise Rejected("布に三角形が無く、辺の伸びを測れない。直し方: 三角形のある面を渡す")
    starts, ends = tuple(first for first, _ in pairs), tuple(second for _, second in pairs)
    wanted = arrays.spans(rest, starts, ends)
    if not min(arrays.numbers(wanted)) > 0.0:
        raise Rejected("素材の布に長さ 0 の辺があり、伸び率を出せない。直し方: 重なった頂点を1つにまとめる")
    value, frame, place = arrays.worst_cell(cloth_ops.grown(arrays.spans(frames, starts, ends), wanted))
    return Strain(value, frame, pairs[place])


def bbox_growth(cloth: Surface, frames: Values) -> Growth:
    rest = arrays.numbers(cloth_ops.extents(worn(cloth, frames)))[0]
    if not rest > 0.0:
        raise Rejected("素材の布を囲む箱の対角が 0 で、倍率を出せない。直し方: 広がりのある布を渡す")
    most, frame = arrays.worst(cloth_ops.extents(frames))
    return Growth(most / rest, frame)


def onset(frames: Values, floor: float) -> int | None:
    moving("布の頂点", frames)
    moved = arrays.highest(cloth_ops.distances(frames, arrays.rows(frames, 0, 1)))
    return next((frame for frame, distance in enumerate(moved) if distance > floor), None)


def gap(first: Values, second: Values, start: int = 0) -> Gap:
    apart = cloth_ops.distances(first, second)
    most, frame, vertex = arrays.worst_cell(apart)
    return Gap(cloth_ops.high(apart, SHARE), most, start + frame, vertex)


def late(solver: Values, render: Values, shift: int) -> Gap:
    count = arrays.shape(solver)[0] - abs(shift)
    first = max(shift, 0)
    return gap(arrays.rows(render, first, count), arrays.rows(solver, max(-shift, 0), count), first)


def match(solver: Values, render: Values) -> Match:
    moving("粒子の頂点", solver)
    moving("表示の頂点", render)
    if arrays.shape(solver) != arrays.shape(render):
        raise Rejected(
            f"粒子の形 {arrays.shape(solver)} と表示の形 {arrays.shape(render)} が違い、頂点ごとに照合できない。"
            "直し方: 粒子と表示の頂点が1対1の素材で、同じ刻みを同じ順に書く"
        )
    reach = min(REACH, arrays.shape(solver)[0] - 1)
    found = {shift: late(solver, render, shift) for shift in range(-reach, reach + 1)}
    best = min(found, key=lambda shift: (found[shift].high_m, found[shift].most_m, abs(shift), -shift))
    motion = late(solver, solver, 1) if reach else None
    return Match(found[0], motion, best, found[best])


def chamfer(first: Values, second: Values, length_m: float, norm: Norm = Norm.L1) -> Chamfer:
    moving("1つ目の布の頂点", first)
    moving("2つ目の布の頂点", second)
    if arrays.shape(first)[0] != arrays.shape(second)[0]:
        raise Rejected(
            f"2つの布の刻みの数が違う({arrays.shape(first)[0]} と {arrays.shape(second)[0]})。"
            "直し方: 時刻をそろえた、同じ刻みの頂点を渡す"
        )
    if not (math.isfinite(length_m) and length_m > 0.0):
        raise Rejected(f"部位の長さが {length_m} で、比を出せない。直し方: 固定端から自由端までの長さを m で渡す")
    each: Sequence[float] = cloth_ops.chamfers(first, second, norm is Norm.L2)
    most = max(each)
    return Chamfer(norm, tuple(each), math.fsum(each) / len(each), most, each.index(most), length_m)
