import functools
import hashlib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from yurecheck.assets import skeleton
from yurecheck.assets.census import Body, Counts
from yurecheck.assets.mesh import Mesh
from yurecheck.engine import breakage, denting, job, suite, timing
from yurecheck.engine.job import Tick
from yurecheck.engine.suite import Case, Poses, Read, Spring
from yurecheck.experiment.ledger import (
    Axis,
    Condition,
    Config,
    Engine,
    Entry,
    Familiarity,
    Instrument,
    Mode,
    Origin,
    Runtime,
    Subject,
)
from yurecheck.ext import arrays, jsonvalue
from yurecheck.ext.arrays import Values
from yurecheck.judge import deform, standards
from yurecheck.judge.standards import Tool
from yurecheck.judge.thresholds import Thresholds
from yurecheck.metrics import breaking
from yurecheck.report import measure
from yurecheck.report.measure import Figure, Observed, Shapes
from yurecheck.synthetic import dress, humanoid, player
from yurecheck.trace import inspect, store
from yurecheck.trace.manifest import Rejected
from yurecheck.trace.store import Trace
from yurecheck.trace.tags import Tag

MADE_EVERY = 10
READ_EVERY = 5
MOVED = 60
STOPPED = 85
FRAMES = 91
THICKER = 1.4
FIGURE = Figure(humanoid.SKELETON, breakage.PART)
CENSUS = Body(len(humanoid.BONES), Counts(1, len(humanoid.CHAIN), 0, 0))
TOOLS: Mapping[job.Tool, Tool] = {job.Tool.REFERENCE: Tool.REFERENCE, job.Tool.UNIVRM: Tool.UNIVRM}
KNOWN_BODY = denting.BODY
LOOSE = Spring(0.1, 0.5, 0.2)
FIRMER = Spring(1.0, 0.0, 0.6)
HEAVY = Spring(30.0, 0.2, 1.0)
DAMPED = Spring(0.1, 0.5, 0.7)
THICK = replace(
    KNOWN_BODY,
    name="mesh_body_thick",
    vertices=tuple(
        replace(vertex, point=(vertex.point[0], vertex.point[1], vertex.point[2] * THICKER))
        for vertex in KNOWN_BODY.vertices
    ),
)


@dataclass(frozen=True)
class Shot:
    label: str
    case: Case
    spring: Spring
    origin: Origin
    body: Mesh = KNOWN_BODY
    motion: str = "歩いて急に止まる"
    unseen_motion: bool = False


@dataclass(frozen=True)
class Scenario:
    source: str
    current: Shot
    candidates: tuple[Shot, ...]
    applied: Mapping[str, str]
    repeats: tuple[str, ...]
    unseen: Callable[[Shot], tuple[Shot, ...]]
    others: Callable[[Shot], tuple[Shot, ...]]
    read: Read
    every: int


def digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def config_sha256(spring: Spring) -> str:
    return digest("\n".join(job.joint_line("joint", found.bone, found.joint) for found in suite.chain(spring)))


def motion_sha256(ticks: Sequence[Tick]) -> str:
    return digest("\n".join(line for tick in ticks for line in job.tick_lines(replace(tick, knobs={}))))


def body_sha256(body: Mesh) -> str:
    points = [f"{vertex.point}{vertex.joints}{vertex.weights}" for vertex in body.vertices]
    return digest("\n".join((skeleton.sha256(humanoid.SKELETON), *points, str(body.triangles))))


def condition(shot: Shot, trace: Trace) -> Condition:
    raw, found = trace.manifest.raw, shot.case.job
    engine, tool = jsonvalue.member(raw, "engine"), jsonvalue.member(raw, "tool")
    known = Familiarity.KNOWN
    return Condition(
        Subject(shot.body.name, body_sha256(shot.body), known if shot.body is KNOWN_BODY else Familiarity.UNSEEN),
        Subject(shot.motion, motion_sha256(found.ticks), Familiarity.UNSEEN if shot.unseen_motion else known),
        Config(shot.origin, config_sha256(shot.spring)),
        Runtime(
            Engine(trace.manifest.engine_name),
            jsonvalue.text(engine, "version"),
            jsonvalue.text(engine, "build"),
            jsonvalue.text(engine, "render"),
            trace.manifest.receiver_commit,
        ),
        Instrument(
            TOOLS[found.tool],
            jsonvalue.text(tool, "version"),
            jsonvalue.text(jsonvalue.member(tool, "solver_mode"), "actual"),
        ),
        Mode(trace.manifest.motion_mode),
        found.dt_den // found.dt_num,
    )


def rigid(found: Mesh, poses: Values, frame: int) -> Values:
    rest = skeleton.world([bone.parent for bone in humanoid.BONES], [bone.rest_local for bone in humanoid.BONES])
    undone = arrays.of([[list(row) for row in deform.undone(home)] for home in rest], "<f8")
    return arrays.skinned(
        arrays.of([list(vertex.point) for vertex in found.vertices], "<f8"),
        arrays.of([[float(joint) for joint in vertex.joints] for vertex in found.vertices], "<f8"),
        arrays.of([list(vertex.weights) for vertex in found.vertices], "<f8"),
        arrays.composed(arrays.frame(poses, frame), undone),
    )


def shapes(trace: Trace, body: Mesh, every: int) -> Shapes:
    frames = tuple(range(0, trace.manifest.frames, every))
    primary = breaking.followed(trace, humanoid.SKELETON)

    def worn(found: Mesh) -> Values:
        return arrays.stacked(
            [
                arrays.floats(deform.skinned(found, humanoid.SKELETON, deform.world_poses(trace, frame)))
                for frame in frames
            ]
        )

    return Shapes(
        denting.surface(body),
        denting.surface(dress.SPRING),
        worn(body),
        worn(dress.SPRING),
        arrays.stacked([arrays.floats(rigid(dress.SPRING, primary, frame)) for frame in frames]),
        frames,
    )


def load_ms(directory: Path) -> float | None:
    if not (directory / timing.FILE).exists():
        return None
    return timing.spent(timing.read(directory)).cpu_p95_ms


def observed(shot: Shot, scenario: Scenario, lines: Thresholds) -> tuple[Entry, Observed]:
    trace = scenario.read(shot.case.name)
    entry = Entry(Axis.A_BEFORE_AFTER, condition(shot, trace))
    official = standards.cluster(TOOLS[shot.case.job.tool], CENSUS).judgments
    worn = shapes(trace, shot.body, scenario.every) if measure.readable(trace) else None
    return entry, measure.observe(entry, trace, FIGURE, lines, worn, official, load_ms(trace.directory))


def stopping(move: Callable[[int], Poses]) -> list[Tick]:
    return [Tick(move(min(frame, MOVED))) for frame in range(FRAMES)]


def marks() -> Values:
    tags = [Tag.MOVE if frame < MOVED else Tag.SETTLE if frame < STOPPED else Tag.IDLE for frame in range(FRAMES)]
    return arrays.of([float(tag) for tag in tags], "|u1")


def synthetic(directory: Path, lines: Thresholds) -> Scenario:
    known: dict[str, tuple[Case, Spring]] = {}

    def shot(name: str, label: str, spring: Spring, origin: Origin, ticks: Sequence[Tick], repeat: int = 0) -> Shot:
        case = suite.case(name, job.Tool.REFERENCE, spring, ticks, repeat=repeat)
        known[name] = (case, spring)
        return Shot(label, case, spring, origin)

    walk, bend = stopping(suite.swaying), stopping(suite.bending)
    current = shot("current", "今の設定", LOOSE, Origin.DEFAULT, walk)
    candidates = (
        shot("candidate-stiffer", "候補1 剛性と抗力を上げ、重力を切る", FIRMER, Origin.YURECHECK, walk),
        shot("candidate-heavy", "候補2 固める", HEAVY, Origin.YURECHECK, walk),
        shot("candidate-damped", "候補3 抗力だけ上げる", DAMPED, Origin.YURECHECK, walk),
    )
    applied: dict[str, str] = {}
    for one in candidates:
        name = f"applied-{one.case.name}"
        first = replace(walk[0], knobs=suite.knobs(one.spring))
        shot(name, one.label, LOOSE, Origin.YURECHECK, [first, *walk[1:]])
        applied[one.case.name] = name
    repeats = [shot(f"repeat-{index}", "反復", LOOSE, Origin.DEFAULT, walk, index) for index in range(1, suite.REPEATS)]

    def unseen(found: Shot) -> tuple[Shot, ...]:
        turned = shot(f"bend-{found.case.name}", found.label, found.spring, found.origin, bend)
        moved = replace(turned, motion="体をひねって止まる", unseen_motion=True)
        return (moved, replace(found, body=THICK), replace(moved, body=THICK))

    @functools.cache
    def read(name: str) -> Trace:
        case, spring = known[name]
        made = player.simulated(case.job, spring)
        store.write(directory / name, replace(made, arrays={**made.arrays, "frame_tags": marks()}))
        return inspect.examine(store.read(directory / name), lines, humanoid.SKELETON, case.job.asset_sha256)

    return Scenario(
        "同梱の合成の軌跡。参照の計算をこの場で流した。エンジンは動かしていない(目録のエンジン名は形式を満たすための値)",
        current,
        candidates,
        applied,
        tuple(one.case.name for one in (current, *repeats)),
        unseen,
        lambda _: (),
        read,
        MADE_EVERY,
    )


def recorded(directory: Path, lines: Thresholds) -> Scenario:
    if not (directory / "run" / "results").is_dir():
        raise Rejected(
            f"結果のフォルダに run/results が無い: {directory}。"
            "直し方: runs/unity/results.tar.xz を展開した中の、run と reversed のあるフォルダを渡す"
        )
    cases = suite.cases()
    known = {entry.name: entry for entry in cases}
    motion = "1秒の揺すり"

    def pair(tool: job.Tool) -> tuple[Shot, Shot]:
        return (
            Shot("今の設定", known[f"{tool}-sway-0"], suite.SWAYING, Origin.DEFAULT, motion=motion),
            Shot("候補1 剛性と抗力を上げる", known[f"{tool}-stiff"], suite.STIFF, Origin.YURECHECK, motion=motion),
        )

    current, stiff = pair(job.Tool.UNIVRM)

    def unseen(found: Shot) -> tuple[Shot, ...]:
        if found is not current:
            return ()
        bent = Shot(
            found.label, known["univrm-deform"], suite.SWAYING, found.origin, motion="体をひねる", unseen_motion=True
        )
        rates = tuple(
            replace(found, case=known[f"univrm-rate-{fps}"], motion="短い揺すり", unseen_motion=True)
            for fps in suite.RATES
        )
        return (bent, *rates)

    def others(found: Shot) -> tuple[Shot, ...]:
        return (pair(job.Tool.REFERENCE)[0 if found is current else 1],)

    return Scenario(
        "渡されたフォルダの、エンジンが書いた軌跡",
        current,
        (stiff,),
        {stiff.case.name: "univrm-knob-first"},
        tuple(f"univrm-sway-{index}" for index in range(suite.REPEATS)),
        unseen,
        others,
        functools.cache(suite.reader(directory / "run", cases, lines)),
        READ_EVERY,
    )
