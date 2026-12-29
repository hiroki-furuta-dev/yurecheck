from collections.abc import Sequence
from dataclasses import dataclass

from yurecheck.assets.skeleton import Skeleton
from yurecheck.ext import arrays
from yurecheck.metrics import breaking, swaying
from yurecheck.metrics.breaking import Part
from yurecheck.trace import tags
from yurecheck.trace.store import Trace
from yurecheck.trace.tags import Tag

MOVING = frozenset({Tag.MOVE, Tag.SETTLE})


@dataclass(frozen=True)
class Lag:
    frame: int
    input_m: float
    lag_s: float | None
    overshoot: float


def first_peak(sizes: Sequence[float], floor: float) -> int | None:
    low = top = 0
    for index, size in enumerate(sizes):
        if size > sizes[top]:
            top = index
        elif sizes[top] - sizes[low] > floor:
            if sizes[top] - size > floor:
                return top
        elif size < sizes[low]:
            low = top = index
    return top if sizes[top] - sizes[low] > floor and top + 1 < len(sizes) else None


def lag(trace: Trace, bones: Skeleton, part: Part, floor: float) -> tuple[Lag, ...] | None:
    sizes = swaying.sizes(trace, bones, part)
    fixed = breaking.parents(bones)[part.bones[0]]
    path = arrays.columns(breaking.points(breaking.followed(trace, bones)), (fixed,))
    tick = trace.manifest.dt_num / trace.manifest.dt_den
    found: list[Lag] = []
    for first, last in tags.runs(tags.read(trace.arrays["frame_tags"]), swaying.spans(trace), MOVING):
        moves = arrays.apart(arrays.rows(path, first, last - first), arrays.rows(path, first, 1))
        given = first_peak(moves, floor)
        if given is None:
            continue
        span = sizes[first:last]
        answered = first_peak(span, floor)
        late = None if answered is None else (answered - given) * tick
        found.append(Lag(first + given, moves[given], late, max(span) / moves[given]))
    return tuple(found) or None
