import itertools
from collections.abc import Sequence
from enum import IntEnum

from yurecheck.ext import arrays
from yurecheck.ext.arrays import Values
from yurecheck.trace.manifest import Rejected


class Tag(IntEnum):
    MOVE = 0
    WARMUP = 1
    IDLE = 2
    SETTLE = 3
    TELEPORT = 4


def read(values: Values) -> tuple[Tag, ...]:
    found = [int(value) for value in arrays.numbers(values)]
    unknown = sorted(set(found) - set(Tag))
    if unknown:
        known = "、".join(f"{tag.value}={tag.name}" for tag in Tag)
        raise Rejected(f"区間の印に決まりの無い番号がある: {unknown}。直し方: frame_tags を {known} のどれかで書く")
    return tuple(Tag(value) for value in found)


def runs(marks: Sequence[Tag], spans: Sequence[tuple[int, int]], wanted: frozenset[Tag]) -> list[tuple[int, int]]:
    found: list[tuple[int, int]] = []
    for first, last in spans:
        for kept, group in itertools.groupby(range(first, last), lambda index: marks[index] in wanted):
            if kept:
                frames = list(group)
                found.append((frames[0], frames[-1] + 1))
    return found
