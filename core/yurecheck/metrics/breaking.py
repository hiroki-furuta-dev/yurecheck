import math
from collections.abc import Sequence
from dataclasses import dataclass

from yurecheck.assets.skeleton import Skeleton
from yurecheck.ext import arrays
from yurecheck.ext.arrays import Floats, Values
from yurecheck.trace.store import Trace

SHARE = 0.99
INPUTS = frozenset({"bones/primary", "dt", "frame_tags"})


@dataclass(frozen=True)
class Part:
    name: str
    bones: tuple[int, ...]


@dataclass(frozen=True)
class Peak:
    value: float
    frame: int
    bone: int


@dataclass(frozen=True)
class Spread:
    high: float
    most: float
    turn: float


def nonfinite(trace: Trace) -> dict[str, int]:
    counts = {name: arrays.nonfinite(values) for name, values in trace.arrays.items() if name not in INPUTS}
    return {name: count for name, count in sorted(counts.items()) if count}


def parents(bones: Skeleton) -> tuple[int, ...]:
    return tuple(bone.parent for bone in bones.bones)


def followed(trace: Trace, bones: Skeleton) -> Floats:
    return arrays.chained(trace.arrays["bones/primary"], parents(bones))


def points(affines: Values) -> Values:
    return affines[..., 3]


def stretch(trace: Trace, bones: Skeleton, floor: float) -> Peak:
    ends = tuple(index for index, parent in enumerate(parents(bones)) if parent >= 0)
    starts = tuple(parents(bones)[index] for index in ends)
    wanted = arrays.spans(points(followed(trace, bones)), starts, ends)
    actual = arrays.spans(trace.arrays["bones/pos"], starts, ends)
    value, frame, place = arrays.worst_cell(arrays.stretched(actual, wanted, floor))
    return Peak(value, frame, ends[place])


def reach(trace: Trace, bones: Skeleton, part: Part) -> float:
    first = arrays.rows(points(followed(trace, bones)), 0, 1)
    return math.fsum(arrays.numbers(arrays.spans(first, part.bones[:-1], part.bones[1:])))


def swing(trace: Trace, bones: Skeleton, part: Part) -> Floats:
    rigid = followed(trace, bones)
    fixed = parents(bones)[part.bones[0]]
    return arrays.seen_from(
        rigid[:, fixed],
        arrays.columns(trace.arrays["bones/pos"], part.bones),
        arrays.columns(points(rigid), part.bones),
    )


def farthest(trace: Trace, bones: Skeleton, part: Part) -> Peak:
    value, frame, place = arrays.worst_cell(arrays.lengths(swing(trace, bones, part)))
    return Peak(value, frame, part.bones[place])


def fastest(trace: Trace, bones: Skeleton, part: Part) -> Peak:
    skipped = tuple(
        index for index, row in enumerate(trace.ticks) if row.get("reset") is True or row.get("teleport") is True
    )
    value, frame, place = arrays.worst_cell(arrays.moved(swing(trace, bones, part), skipped))
    return Peak(value * trace.manifest.dt_den / trace.manifest.dt_num, frame, part.bones[place])


def spread(first: Trace, others: Sequence[Trace]) -> Spread:
    apart = sorted(
        distance for other in others for distance in arrays.apart(first.arrays["bones/pos"], other.arrays["bones/pos"])
    )
    turns = [arrays.twist_deg(first.arrays["bones/rot"], other.arrays["bones/rot"])[0] for other in others]
    return Spread(apart[math.ceil(SHARE * len(apart)) - 1], apart[-1], max(turns))
