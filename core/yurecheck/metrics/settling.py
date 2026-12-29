from collections.abc import Sequence
from dataclasses import dataclass

from yurecheck.assets.skeleton import Skeleton
from yurecheck.metrics import swaying
from yurecheck.metrics.breaking import Part
from yurecheck.trace import tags
from yurecheck.trace.store import Trace
from yurecheck.trace.tags import Tag

SHARE = 0.1


@dataclass(frozen=True)
class Settling:
    frame: int
    span_s: float
    peak_m: float
    settled_s: float | None


def quiet_from(sizes: Sequence[float], line: float) -> int | None:
    start = max((index + 1 for index, size in enumerate(sizes) if size > line), default=0)
    return start if start < len(sizes) else None


def settle(trace: Trace, bones: Skeleton, part: Part, floor: float) -> tuple[Settling, ...] | None:
    sizes = swaying.sizes(trace, bones, part)
    tick = trace.manifest.dt_num / trace.manifest.dt_den
    found: list[Settling] = []
    spans = swaying.spans(trace)
    for first, last in tags.runs(tags.read(trace.arrays["frame_tags"]), spans, frozenset({Tag.SETTLE})):
        span = sizes[first:last]
        peak = max(span)
        start = quiet_from(span, SHARE * peak if peak > floor else peak)
        found.append(Settling(first, len(span) * tick, peak, None if start is None else start * tick))
    return tuple(found) or None
