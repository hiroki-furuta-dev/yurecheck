import hashlib
import math
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from yurecheck.engine import job
from yurecheck.engine.job import ChainJoint, Job, JobBone, JobMesh, Tick, Tool
from yurecheck.ext.jsonvalue import Json
from yurecheck.judge import deform, promises, receiver, thresholds
from yurecheck.judge.thresholds import Thresholds
from yurecheck.ruler.bone import Joint, Rigid
from yurecheck.ruler.rot import IDENTITY
from yurecheck.synthetic import dress, header, humanoid
from yurecheck.synthetic.header import Engine
from yurecheck.trace import inspect, store
from yurecheck.trace.canonical import Vector
from yurecheck.trace.manifest import Rejected
from yurecheck.trace.store import Trace
from yurecheck.trace.verdict import Judgment, Outcome

FPS = 60
FRAMES = 60
SHORT = 10
RESTART = 30
STRUCK = 5
RATES = (30, 90, 120)
REPEATS = 3
CHECK_EVERY = 10
BENT = ((1, 0.25), (2, -0.375), (9, 0.5))
MESHES = (JobMesh("body", dress.BODY.name), JobMesh("spring", dress.SPRING.name))
SPRUNG = (Tool.REFERENCE, Tool.UNIVRM)
COMPARABLE = (Tool.OFF, *SPRUNG)
CHAINED = (Tool.REFERENCE, Tool.ANIM_DYNAMICS, Tool.KAWAII)
USAGE = "使い方: python -m yurecheck.engine.suite write|judge <フォルダ> [道具]\n"
RECEIVED: Mapping[str, tuple[str, ...]] = {
    "run": ("created_at",),
    "engine": ("version", "render", "rhi", "job_workers"),
    "tool": ("version", "source_sha256", "reference_library_sha256", "solver_mode"),
    "receiver": ("version", "commit"),
    "machine": ("cpu", "gpu", "driver", "os"),
}


@dataclass(frozen=True)
class Spring:
    stiffness: float
    gravity_power: float
    drag_force: float


@dataclass(frozen=True)
class Trial:
    engines: tuple[Engine, ...]
    hang: int = FRAMES
    told: bool = False


@dataclass(frozen=True)
class Case:
    name: str
    job: Job
    asset: bytes


type Poses = Mapping[int, Rigid]
type Read = Callable[[str], Trace]

TRIALS: Mapping[Tool, Trial] = {
    Tool.REFERENCE: Trial(("unity", "unreal")),
    Tool.UNIVRM: Trial(("unity",)),
    Tool.MAGICACLOTH2_BONE: Trial(("unity",), hang=300, told=True),
    Tool.ANIM_DYNAMICS: Trial(("unreal",), hang=1200),
    Tool.KAWAII: Trial(("unreal",), hang=180),
}
STILL = Spring(1.0, 0.0, 0.4)
HANGING = Spring(0.0, 1.0, 0.4)
SWAYING = Spring(0.6, 0.5, 0.4)
STIFF = Spring(0.9, 0.2, 0.7)


def offset(bone: int) -> Vector:
    rest = humanoid.BONES[bone].rest_local
    return (rest[0][3], rest[1][3], rest[2][3])


def placed(hips: Rigid) -> Poses:
    return {0: hips, **{bone: Rigid(offset(bone), IDENTITY) for bone in humanoid.CHAIN}}


def standing(shift: float = 0.0) -> Poses:
    return placed(Rigid((shift, offset(0)[1], 0.0), IDENTITY))


def wave(turns: float) -> float:
    phase = turns % 1.0
    if phase < 0.5:
        return 16.0 * phase * (0.5 - phase)
    return 16.0 * (phase - 0.5) * (phase - 1.0)


def swaying(frame: int) -> Poses:
    time = frame / FPS
    turn = 0.25 * wave(time)
    place = (0.2 * wave(1.5 * time), 1.0 + 0.05 * wave(2.0 * time), 0.3 * time)
    return placed(Rigid(place, (0.0, turn, 0.0, math.sqrt(1.0 - turn * turn))))


def bending(frame: int) -> Poses:
    turns = {bone: reach * wave(frame / FPS + 0.125) for bone, reach in BENT}
    bent = {bone: Rigid(offset(bone), (turn, 0.0, 0.0, math.sqrt(1.0 - turn * turn))) for bone, turn in turns.items()}
    return {**swaying(frame), **bent}


def chain(spring: Spring) -> tuple[ChainJoint, ...]:
    return tuple(
        ChainJoint(
            bone,
            Joint(
                offset(bone), IDENTITY, 0.0, spring.stiffness, spring.gravity_power, (0.0, -1.0, 0.0), spring.drag_force
            ),
        )
        for bone in humanoid.CHAIN
    )


def knobs(spring: Spring) -> Mapping[int, Joint]:
    return {found.bone: found.joint for found in chain(spring)}


def planned(tool: Tool, frames: int, fps: int, asset: str) -> dict[str, dict[str, Json]]:
    found: dict[str, dict[str, Json]] = {}
    for name, members in header.header("unity", frames, fps).items():
        if isinstance(members, Mapping):
            found[name] = {key: value for key, value in members.items() if key not in RECEIVED.get(name, ())}
    enabled = tool is not Tool.OFF
    found["tool"] = {**found["tool"], "name": str(tool) if enabled else "none", "enabled": enabled}
    if tool not in COMPARABLE:
        found["tool"]["cross_engine_comparable"] = False
    found["asset"] = {**found["asset"], "id": humanoid.SKELETON.asset_id, "sha256": asset, "format": "vrm1"}
    found["receiver"] = {"name": "yurecheck-unity"}
    return found


def case(name: str, tool: Tool, spring: Spring, ticks: Sequence[Tick], fps: int = FPS, repeat: int = 0) -> Case:
    asset = humanoid.glb(spring.stiffness, spring.gravity_power, spring.drag_force)
    return packed(name, tool, spring, ticks, fps, repeat, asset, ())


def deforming(tool: Tool = Tool.UNIVRM) -> Case:
    ticks = [Tick(bending(frame), check=frame % CHECK_EVERY == 0) for frame in range(FRAMES)]
    asset = dress.glb(SWAYING.stiffness, SWAYING.gravity_power, SWAYING.drag_force)
    return packed(f"{tool}-deform", tool, SWAYING, ticks, FPS, 0, asset, MESHES)


def run_id(found: Job) -> str:
    kept = {name: members for name, members in found.sections.items() if name not in ("run", "repeat")}
    return hashlib.sha256(job.text(replace(found, sections=kept)).encode("utf-8")).hexdigest()


def packed(
    name: str,
    tool: Tool,
    spring: Spring,
    ticks: Sequence[Tick],
    fps: int,
    repeat: int,
    asset: bytes,
    meshes: Sequence[JobMesh],
) -> Case:
    digest = hashlib.sha256(asset).hexdigest()
    sections = planned(tool, len(ticks), fps, digest)
    bones = tuple(JobBone(bone.name, bone.parent) for bone in humanoid.BONES)
    joints = chain(spring) if tool in CHAINED else ()
    return identified(
        name, Job(sections, f"{digest}.vrm", digest, tool, 1, fps, bones, joints, ticks, meshes), asset, repeat
    )


def identified(name: str, whole: Job, asset: bytes, repeat: int = 0) -> Case:
    sections: dict[str, Mapping[str, Json]] = {
        **whole.sections,
        "run": {"run_id": run_id(whole), "attempt_id": f"{repeat + 1:04d}", "kind": "trace"},
        "repeat": {**whole.sections["repeat"], "index": repeat, "process": "warm"},
    }
    return Case(name, replace(whole, sections=sections), asset)


def trial(tool: Tool) -> Trial:
    if tool not in TRIALS:
        raise Rejected(f"揺れの骨の約束の試験に無い道具: {tool}。直し方: 次のどれかを渡す: {', '.join(TRIALS)}")
    return TRIALS[tool]


def told(ticks: Sequence[Tick], spring: Spring) -> list[Tick]:
    first, *rest = ticks
    return [first if first.knobs else replace(first, knobs=knobs(spring)), *rest]


def sprung(tool: Tool) -> list[Case]:
    wanted = trial(tool)

    def made(kind: str, spring: Spring, ticks: Sequence[Tick], fps: int = FPS, repeat: int = 0) -> Case:
        given = told(ticks, spring) if wanted.told else ticks
        return case(f"{tool}-{kind}", tool, spring, given, fps, repeat)

    sway = [Tick(swaying(frame)) for frame in range(FRAMES)]
    before = [Tick(standing(0.01 * frame)) for frame in range(RESTART)]
    after = [Tick(swaying(frame), reset=frame == 0) for frame in range(RESTART)]
    struck = [Tick(standing(0.5 if frame >= STRUCK else 0.0), teleport=frame == STRUCK) for frame in range(SHORT)]
    first = [Tick(swaying(frame), knobs=knobs(STIFF) if frame == 0 else {}) for frame in range(FRAMES)]
    later = [Tick(swaying(frame), knobs=knobs(STIFF) if frame == RESTART else {}) for frame in range(FRAMES)]
    return [
        made("still", STILL, [Tick(standing())] * FRAMES),
        made("hang", HANGING, [Tick(standing())] * wanted.hang),
        *(made(f"sway-{index}", SWAYING, sway, repeat=index) for index in range(REPEATS)),
        *(made(f"rate-{fps}", SWAYING, sway[:SHORT], fps) for fps in RATES),
        made("reset", SWAYING, [*before, *after]),
        made("struck", STILL, struck),
        made("stiff", STIFF, sway),
        made("knob-first", SWAYING, first),
        made("knob-later", SWAYING, later),
    ]


def cases() -> tuple[Case, ...]:
    moving = [Tick(swaying(frame)) for frame in range(FRAMES)]
    return (
        case("loaded", Tool.OFF, SWAYING, [Tick({})] * 3),
        case("off-sway", Tool.OFF, SWAYING, moving),
        *(found for tool in SPRUNG for found in sprung(tool)),
        deforming(),
    )


def write(directory: Path, found: Sequence[Case]) -> None:
    (directory / "assets").mkdir(parents=True, exist_ok=True)
    (directory / "jobs").mkdir(parents=True, exist_ok=True)
    for entry in found:
        (directory / "assets" / entry.job.asset_file).write_bytes(entry.asset)
        (directory / "jobs" / f"{entry.name}.job").write_text(job.text(entry.job), encoding="utf-8", newline="\n")


def judged_tool(tool: Tool, read: Read, lines: Thresholds) -> list[Judgment]:
    sway = [read(f"{tool}-sway-{index}") for index in range(REPEATS)]
    plain = next(iter(sway))
    ends = (humanoid.CHAIN[0], humanoid.CHAIN[-1])
    found = [
        *(receiver.passed_step(trace) for trace in (sway[0], *(read(f"{tool}-rate-{fps}") for fps in RATES))),
        receiver.still(read(f"{tool}-still"), lines),
        receiver.hang(read(f"{tool}-hang"), ends, lines),
        receiver.reset(read(f"{tool}-reset"), sway[0]),
        promises.determinism(sway),
        receiver.reaction(read(f"{tool}-struck"), humanoid.CHAIN, lines),
        receiver.applied(read(f"{tool}-knob-first"), read(f"{tool}-stiff"), plain),
        receiver.timely(read(f"{tool}-knob-later"), plain, RESTART),
    ]
    return [replace(entry, name=f"{tool}: {entry.name}") for entry in found]


def reader(directory: Path, found: Sequence[Case], lines: Thresholds) -> Read:
    known = {entry.name: entry for entry in found}

    def read(name: str) -> Trace:
        trace = store.read(directory / "results" / name)
        wanted = known[name].job.sections["run"]["run_id"]
        if trace.manifest.run_id != wanted:
            raise Rejected(f"{name} の軌跡が、今の仕事の結果でない。直し方: 仕事を書き直した後に、受け口で流し直す")
        return inspect.examine(trace, lines, humanoid.SKELETON, known[name].job.asset_sha256)

    return read


def judge(directory: Path, found: Sequence[Case], lines: Thresholds) -> list[Judgment]:
    read = reader(directory, found, lines)
    loaded = read("loaded")
    bent = read("univrm-deform")
    return [
        receiver.facing(loaded, humanoid.SKELETON, lines),
        receiver.unit(loaded, humanoid.RULER, 1.0, lines),
        promises.rigid_follow(read("off-sway"), lines),
        *(entry for tool in SPRUNG for entry in judged_tool(tool, read, lines)),
        deform.deform(bent, "body", dress.BODY, humanoid.SKELETON, lines),
        deform.deform(bent, "spring", dress.SPRING, humanoid.SKELETON, lines),
    ]


def named(word: str) -> Tool:
    if word not in tuple(Tool):
        raise Rejected(f"知らない道具: {word}。直し方: 次のどれかを渡す: {', '.join(Tool)}")
    return Tool(word)


def tool_jobs(tool: Tool, engine: Engine = "unity") -> tuple[Case, ...]:
    homes = trial(tool).engines
    if engine not in homes:
        raise Rejected(
            f"道具 {tool} は {engine} で動かない。直し方: {'・'.join(homes)} の一式(Unity は suite、UE は ue_suite)で流す"
        )
    return tuple(sprung(tool))


def judge_tool(directory: Path, tool: Tool, lines: Thresholds) -> list[Judgment]:
    return judged_tool(tool, reader(directory, tool_jobs(tool), lines), lines)


def report(found: Sequence[Judgment]) -> str:
    rows = [f"| {entry.name} | {entry.outcome.value} | {entry.detail} |" for entry in found]
    passed = sum(entry.outcome is Outcome.PASS for entry in found)
    return "\n".join(("| 約束 | 判定 | 詳しく |", "|---|---|---|", *rows, "", f"合格 {passed} / {len(found)}")) + "\n"


def main(arguments: Sequence[str]) -> int:
    if len(arguments) not in (2, 3) or arguments[0] not in ("write", "judge"):
        sys.stderr.write(USAGE)
        return 2
    action, directory, *words = arguments
    home = Path(directory)
    try:
        tools = [named(word) for word in words]
        if action == "write":
            write(home, tool_jobs(tools[0]) if tools else cases())
            return 0
        lines = thresholds.load()
        judged = judge_tool(home, tools[0], lines) if tools else judge(home, cases(), lines)
    except Rejected as error:
        sys.stderr.write(f"{error}\n")
        return 1
    sys.stdout.buffer.write(report(judged).encode("utf-8"))
    return 0 if all(entry.outcome is Outcome.PASS for entry in judged) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
