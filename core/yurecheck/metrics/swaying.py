import itertools
import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from yurecheck.assets.skeleton import Skeleton
from yurecheck.ext import arrays
from yurecheck.ext.arrays import Floats, Values
from yurecheck.metrics import breaking
from yurecheck.metrics.breaking import Part
from yurecheck.trace.store import Trace


@dataclass(frozen=True)
class Sway:
    offset_m: float
    swing_m: float
    flutter_m: float | None
    length_m: float


def spans(trace: Trace) -> list[tuple[int, int]]:
    cuts = [
        index
        for index, row in enumerate(trace.ticks)
        if index > 0 and (row.get("reset") is True or row.get("teleport") is True)
    ]
    return list(itertools.pairwise([0, *cuts, trace.manifest.frames]))


def pooled(pieces: Sequence[Values], measure: Callable[[Values], Floats]) -> float:
    squares = [list(arrays.numbers(measure(piece))) for piece in pieces]
    weights = [float(arrays.shape(piece)[0]) for piece in pieces]
    return math.sqrt(max(arrays.numbers(arrays.averaged(arrays.of(squares, "<f8"), arrays.of(weights, "<f8")))))


def sway(trace: Trace, bones: Skeleton, part: Part, cut: float, shortest: float) -> Sway:
    moved = breaking.swing(trace, bones, part)
    rate = trace.manifest.dt_den / trace.manifest.dt_num
    pieces = [arrays.rows(moved, first, last - first) for first, last in spans(trace)]
    long = [piece for piece in pieces if arrays.shape(piece)[0] >= shortest * rate and rate > 2.0 * cut]
    return Sway(
        pooled(pieces, arrays.mean_square),
        pooled(pieces, lambda piece: arrays.mean_square(arrays.centered(piece))),
        pooled(long, lambda piece: arrays.above(piece, rate, cut)) if long else None,
        breaking.reach(trace, bones, part),
    )
