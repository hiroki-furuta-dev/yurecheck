from collections.abc import Sequence
from dataclasses import dataclass, replace

from yurecheck.assets.skeleton import Skeleton
from yurecheck.experiment import ledger
from yurecheck.experiment.ledger import Entry
from yurecheck.ext import arrays, jsonvalue
from yurecheck.ext.arrays import Values as Array
from yurecheck.judge import breaking
from yurecheck.judge.standards import Tool
from yurecheck.judge.thresholds import Thresholds
from yurecheck.metrics import lifting, penetration, settling, swaying
from yurecheck.metrics.breaking import Part
from yurecheck.metrics.penetration import Dent, Surface
from yurecheck.report.result import Result, Values
from yurecheck.trace.manifest import Manifest, Rejected
from yurecheck.trace.store import Trace
from yurecheck.trace.verdict import Judgment, Outcome, Status

SPACING = "L3.sample_spacing_m"
SLACK = "L3.dent_slack_m"
CUT = "L3.flutter_cut_hz"
SPAN = "L3.flutter_span_s"
SETTLED_FLOOR_M = 0.001


@dataclass(frozen=True)
class Figure:
    bones: Skeleton
    part: Part


@dataclass(frozen=True)
class Shapes:
    body: Surface
    cloth: Surface
    bodies: Array
    cloths: Array
    rigids: Array
    frames: tuple[int, ...]


@dataclass(frozen=True)
class Observed:
    trace: Trace
    figure: Figure
    breakage: tuple[Judgment, ...]
    official: tuple[Judgment, ...]
    dent: Dent | None
    result: Result


def tool_name(found: Manifest) -> str:
    return jsonvalue.text(jsonvalue.member(found.raw, "tool"), "name")


def linked(entry: Entry, found: Manifest) -> None:
    planned = entry.condition
    ledger.guard(tool_name(found), found.engine_name, entry.axis)
    pairs = {
        "エンジン": (str(planned.runtime.engine), found.engine_name),
        "PhysBone か": (planned.instrument.tool is Tool.PHYSBONE, ledger.is_physbone(tool_name(found))),
        "道具の有無": (planned.instrument.enabled, found.tool_enabled),
        "モード": (str(planned.mode), found.motion_mode),
        "fps": (planned.fps * found.dt_num, found.dt_den),
    }
    differing = [f"{name}(台帳 {want}、目録 {got})" for name, (want, got) in pairs.items() if want != got]
    if differing:
        raise Rejected(
            f"軌跡の目録が台帳の行と合わない: {'、'.join(differing)}。直し方: その行の条件で流した軌跡を結び付ける"
        )


def broken(trace: Trace, figure: Figure, lines: Thresholds) -> tuple[Judgment, ...]:
    return (
        breaking.finite(trace),
        breaking.stretch(trace, figure.bones, lines),
        breaking.swing(trace, figure.bones, figure.part, lines),
        breaking.speed(trace, figure.bones, figure.part, lines),
    )


def readable(trace: Trace) -> bool:
    return trace.status is Status.ESTABLISHED and breaking.finite(trace).outcome is Outcome.PASS


def settled(trace: Trace, figure: Figure) -> tuple[float | None, bool]:
    if "frame_tags" not in trace.arrays:
        return None, False
    found = settling.settle(trace, figure.bones, figure.part, SETTLED_FLOOR_M)
    if found is None:
        return None, False
    times = [one.settled_s for one in found if one.settled_s is not None]
    return (max(times), False) if len(times) == len(found) else (None, True)


def dented(shapes: Shapes, lines: Thresholds) -> Dent:
    found = penetration.dent(
        shapes.body, shapes.cloth, shapes.bodies, shapes.cloths, lines.value(SPACING), lines.value(SLACK)
    )
    return replace(found, frame=shapes.frames[found.frame])


def lifted(trace: Trace, shapes: Shapes, length: float, lines: Thresholds) -> float | None:
    if "frame_tags" not in trace.arrays:
        return None
    marks = arrays.numbers(trace.arrays["frame_tags"])
    picked = arrays.of([marks[frame] for frame in shapes.frames], "|u1")
    found = lifting.lift(
        shapes.body,
        shapes.cloth,
        shapes.bodies,
        shapes.cloths,
        shapes.rigids,
        picked,
        lines.value(SPACING),
        length,
    )
    return None if found is None else found.high_m


def measured(
    execution_id: str,
    trace: Trace,
    figure: Figure,
    lines: Thresholds,
    shapes: Shapes | None = None,
    official: Sequence[Judgment] = (),
    load_ms: float | None = None,
) -> Observed:
    found = broken(trace, figure, lines)
    outcomes = {one.outcome for one in found}
    values, dent = Values(load_ms=load_ms), None
    if outcomes <= {Outcome.PASS, Outcome.FAIL} and readable(trace):
        sway = swaying.sway(trace, figure.bones, figure.part, lines.value(CUT), lines.value(SPAN))
        settling_s, unsettled = settled(trace, figure)
        dent = None if shapes is None else dented(shapes, lines)
        values = Values(
            None if dent is None else dent.deepest_m,
            None if dent is None else dent.share,
            sway.flutter_m,
            sway.swing_m,
            None if shapes is None else lifted(trace, shapes, sway.length_m, lines),
            settling_s,
            load_ms,
            unsettled,
        )
    result = Result(execution_id, trace.status, breaking.layer(found), breaking.layer(official), values)
    return Observed(trace, figure, found, tuple(official), dent, result)


def observe(
    entry: Entry,
    trace: Trace,
    figure: Figure,
    lines: Thresholds,
    shapes: Shapes | None = None,
    official: Sequence[Judgment] = (),
    load_ms: float | None = None,
) -> Observed:
    linked(entry, trace.manifest)
    return measured(entry.execution_id, trace, figure, lines, shapes, official, load_ms)
