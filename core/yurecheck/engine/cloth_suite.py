import hashlib
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from yurecheck.assets import vrm
from yurecheck.assets.skeleton import Bone, Skeleton
from yurecheck.assets.vrm import SpringJoint
from yurecheck.engine import suite, ue_suite
from yurecheck.engine.job import Job, JobBone, JobMesh, Tick, Tool
from yurecheck.engine.suite import Case
from yurecheck.ext import arrays
from yurecheck.judge import cloth as judges
from yurecheck.judge import deform, promises, thresholds
from yurecheck.judge.promises import unobserved
from yurecheck.judge.thresholds import Thresholds
from yurecheck.metrics import cloth as metrics
from yurecheck.metrics.cloth import Chamfer, Norm
from yurecheck.render import silhouette
from yurecheck.render.silhouette import Paint
from yurecheck.ruler import rot, vec
from yurecheck.ruler.bone import Rigid
from yurecheck.synthetic import chain, cloth, humanoid, scene
from yurecheck.synthetic.header import Engine
from yurecheck.trace import inspect, store
from yurecheck.trace.manifest import Rejected
from yurecheck.trace.store import Trace
from yurecheck.trace.verdict import Judgment, Outcome

SHEET = cloth.sheet()
LENGTH_M = vec.length(vec.sub(SHEET.points[-1], SHEET.points[SHEET.pins[-1]]))
ALLOWED = 0.01
LATE = 1
RENDER, SOLVER = f"mesh/render/{cloth.ID}", f"mesh/solver/{cloth.ID}"
CONTROL = f"負の対照 {LATE} 刻み遅れの表示"
ENGINES = ("unity", "unreal")
HOMES: Mapping[Tool, Engine] = {
    Tool.CHAOS_CLOTH: "unreal",
    Tool.UNITY_CLOTH: "unity",
    Tool.MAGICACLOTH2_MESH: "unity",
}
KIND = "body"
EXTRA = len(chain.SKELETON.bones) - 1
WORN = Skeleton(
    chain.SKELETON.asset_id,
    (
        *chain.SKELETON.bones,
        *(
            Bone(bone.name, bone.parent and bone.parent + EXTRA, bone.rest_local, bone.humanoid)
            for bone in humanoid.BONES[1:15]
        ),
    ),
    chain.SKELETON.probe,
)
SPRING = tuple(SpringJoint(bone, 0.0, 1.0, 0.0, (0.0, -1.0, 0.0), 0.4) for bone in (4, 5, 6))
USAGE = (
    "使い方: python -m yurecheck.engine.cloth_suite judge <フォルダ> | compare <左の軌跡> <右の軌跡>"
    " | write <unity か unreal> <道具> <フォルダ>\n"
)


@dataclass(frozen=True)
class Shots:
    pairs: Sequence[silhouette.Pair]
    back: Paint


@dataclass(frozen=True)
class Cases:
    rigid: Trace
    hanging: Trace
    delayed: Trace | None = None
    pair: tuple[Trace, Trace] | None = None
    shots: Shots | None = None


@dataclass(frozen=True)
class Comparison:
    left: tuple[Judgment, ...]
    right: tuple[Judgment, ...]
    chamfers: tuple[Chamfer, ...]
    reason: str

    @property
    def passed(self) -> bool:
        return bool(self.chamfers) and accepted((*self.left, *self.right))

    @property
    def report(self) -> str:
        rows = [f"| {first.name} | {cell(first)} | {cell(second)} |" for first, second in self.beside()]
        far = [
            f"| 双方向 Chamfer {found.norm.name} | {millimeters(found.mean_m)} | {millimeters(found.most_m)} | "
            f"{found.frame} | {found.mean_ratio:.3g} |"
            for found in self.chamfers
        ]
        missing = [f"| 双方向 Chamfer {norm.name} | {Outcome.NOT_OBSERVED.value} | — | — | — |" for norm in Norm]
        return (
            "\n".join(
                (
                    "| 項目 | 左 | 右 |",
                    "|---|---|---|",
                    *rows,
                    "",
                    "| 距離 | 刻みの平均(mm) | 最大(mm) | 最大のフレーム | 平均 / 布の長さ |",
                    "|---|---|---|---|---|",
                    *(far or missing),
                    "",
                    *([self.reason, ""] if self.reason else []),
                    f"2つの布の比較: {'合格' if self.passed else '合格でない'}(Chamfer 距離には線が無く、値だけを出す)",
                )
            )
            + "\n"
        )

    def beside(self) -> list[tuple[Judgment, Judgment]]:
        known = [{entry.name: entry for entry in side} for side in (self.left, self.right)]
        names = list(dict.fromkeys(entry.name for entry in (*self.left, *self.right)))
        first, second = ([side.get(name, skipped(name)) for name in names] for side in known)
        return list(zip(first, second, strict=True))


@dataclass(frozen=True)
class Verdict:
    judgments: tuple[Judgment, ...]
    comparison: Comparison | None

    @property
    def passed(self) -> bool:
        return accepted(self.judgments) and (self.comparison is None or self.comparison.passed)

    @property
    def report(self) -> str:
        text = suite.report(self.judgments)
        return text if self.comparison is None else f"{text}\n{self.comparison.report}"


def accepted(found: Sequence[Judgment]) -> bool:
    return bool(found) and all(entry.outcome is Outcome.PASS for entry in found)


def cell(judgment: Judgment) -> str:
    return f"{judgment.outcome.value}: {judgment.detail}"


def millimeters(value: float) -> str:
    return f"{value * 1000.0:.3g}"


def skipped(name: str) -> Judgment:
    return Judgment(name, Outcome.NOT_OBSERVED, "頂点に有限でない値があり、測らない")


def finite(trace: Trace) -> Judgment:
    name = f"層① 布の非有限({cloth.ID})"
    blocked = unobserved(name, [trace], (RENDER,))
    if blocked is not None:
        return blocked
    counts = {array: arrays.nonfinite(trace.arrays[array]) for array in (SOLVER, RENDER) if array in trace.arrays}
    shown = "、".join(f"{array} に {count} 個" for array, count in counts.items() if count)
    if shown:
        return Judgment(
            name,
            Outcome.FAIL,
            f"NaN か無限大がある: {shown}。直し方: その値が出た最初の刻みの、道具の設定と入力を確かめる",
        )
    return Judgment(name, Outcome.PASS, "布の頂点は全部有限")


def follow(trace: Trace, lines: Thresholds) -> Judgment:
    name = f"剛体追従 布の頂点({cloth.ID})"
    blocked = unobserved(name, [trace], (RENDER, "bones/pos", "bones/rot"))
    if blocked is not None:
        return blocked
    wanted = cloth.stacked(
        [
            deform.skinned(SHEET.mesh, chain.SKELETON, deform.world_poses(trace, frame))
            for frame in range(trace.manifest.frames)
        ]
    )
    line = lines.value(deform.LINE)
    moved = metrics.gap(wanted, arrays.rows(wanted, 0, 1)).most_m
    if not moved > line:
        return Judgment(
            name,
            Outcome.NOT_OBSERVED,
            f"骨の動きが {moved:.3g} m しかなく、付いていかない布を見分けられない(線は {line:.3g} m)。"
            "直し方: 根が大きく動く場面を流す",
        )
    found = metrics.gap(trace.arrays[RENDER], wanted)
    detail = (
        f"骨に剛体で付いた位置との差は最大 {found.most_m:.3g} m"
        f"(線は {line:.3g} m。フレーム {found.frame} の頂点 {found.vertex})"
    )
    if found.most_m > line:
        return Judgment(
            name, Outcome.FAIL, f"{detail}。直し方: 布の物理が切れているか、布が付く骨と座標の変換を確かめる"
        )
    return Judgment(name, Outcome.PASS, detail)


def rigid(trace: Trace, lines: Thresholds) -> tuple[Judgment, ...]:
    sound = finite(trace)
    still = (promises.rigid_follow(trace, lines), sound)
    if sound.outcome is Outcome.FAIL:
        return still
    return (*still, judges.stretch(trace, cloth.ID, SHEET.surface, 0.0, lines), follow(trace, lines))


def moving(trace: Trace, lines: Thresholds, allowed: float) -> tuple[Judgment, ...]:
    sound = finite(trace)
    if sound.outcome is Outcome.FAIL:
        return (sound,)
    return (
        sound,
        judges.stretch(trace, cloth.ID, SHEET.surface, allowed, lines),
        judges.particles(trace, cloth.ID, lines),
    )


def control(trace: Trace, lines: Thresholds) -> Judgment:
    sound = finite(trace)
    if sound.outcome is Outcome.FAIL:
        return replace(sound, name=CONTROL)
    found = judges.particles(trace, cloth.ID, lines)
    if found.outcome is Outcome.NOT_OBSERVED:
        return replace(found, name=CONTROL)
    matched = metrics.match(trace.arrays[SOLVER], trace.arrays[RENDER])
    explained = matched.shifted.high_m <= lines.value(judges.HIGH_LINE) and matched.shifted.most_m <= lines.value(
        judges.MOST_LINE
    )
    if found.outcome is Outcome.FAIL and matched.shift == LATE and explained:
        return Judgment(CONTROL, Outcome.PASS, f"照合は狙いどおり不合格になった: {found.detail}")
    return Judgment(
        CONTROL,
        Outcome.FAIL,
        f"照合が {LATE} 刻みの遅れを言い当てなかった(照合は{found.outcome.value}: {found.detail})。"
        f"直し方: 表示だけを {LATE} 刻み遅らせた軌跡を、負の対照に渡す",
    )


def labelled(label: str, found: Sequence[Judgment]) -> list[Judgment]:
    return [replace(entry, name=f"{label}: {entry.name}") for entry in found]


def compare(left: Trace, right: Trace, lines: Thresholds, allowed: float = ALLOWED) -> Comparison:
    steps = [(trace.manifest.frames, trace.manifest.dt_num / trace.manifest.dt_den) for trace in (left, right)]
    if steps[0] != steps[1]:
        raise Rejected(
            f"2つの布の刻みの数か長さが違う(左 {steps[0][0]} 刻み・{steps[0][1]:.3g} 秒、"
            f"右 {steps[1][0]} 刻み・{steps[1][1]:.3g} 秒)。直し方: 同じ仕事を同じ刻みで流した軌跡を渡す"
        )
    first, second = moving(left, lines, allowed), moving(right, lines, allowed)
    blocked = next((entry for entry in map(finite, (left, right)) if entry.outcome is not Outcome.PASS), None)
    if blocked is not None:
        return Comparison(first, second, (), f"Chamfer 距離は{Outcome.NOT_OBSERVED.value}: {blocked.detail}")
    both = (left.arrays[RENDER], right.arrays[RENDER])
    return Comparison(first, second, tuple(metrics.chamfer(*both, LENGTH_M, norm) for norm in Norm), "")


def judge(found: Cases, lines: Thresholds, allowed: float = ALLOWED) -> Verdict:
    judged = [
        *labelled("rigid", rigid(found.rigid, lines)),
        *labelled("hanging", moving(found.hanging, lines, allowed)),
    ]
    if found.delayed is not None:
        judged.append(control(found.delayed, lines))
    if found.shots is not None:
        judged.append(silhouette.aligned(found.shots.pairs, found.shots.back, lines))
    return Verdict(tuple(judged), None if found.pair is None else compare(*found.pair, lines, allowed))


def asset() -> bytes:
    vertices = tuple(replace(vertex, joints=(0, 1, 2, 3)) for vertex in SHEET.mesh.vertices)
    return vrm.glb(WORN, SPRING, (replace(SHEET.mesh, vertices=vertices),))


def root(frame: int) -> Rigid:
    _, height, depth = (row[3] for row in chain.SKELETON.bones[0].rest_local)
    return Rigid((scene.SWAY_M * suite.wave(scene.SWAY_HZ * frame / suite.FPS), height, depth), rot.IDENTITY)


def case(name: str, tool: Tool, ticks: Sequence[Tick], meshes: Sequence[JobMesh] = ()) -> Case:
    data = asset()
    digest = hashlib.sha256(data).hexdigest()
    sections = suite.planned(tool, len(ticks), suite.FPS, digest)
    sections["asset"]["id"] = chain.SKELETON.asset_id
    sections["counts"]["cloth_vertices"] = len(SHEET.points)
    bones = tuple(JobBone(bone.name, bone.parent) for bone in chain.SKELETON.bones)
    return suite.identified(
        name, Job(sections, f"{digest}.vrm", digest, tool, 1, suite.FPS, bones, (), ticks, meshes), data
    )


def cases(engine: str, tool: Tool) -> tuple[Case, ...]:
    if HOMES.get(tool) != engine:
        known = "、".join(f"{home} {found}" for found, home in HOMES.items())
        raise Rejected(f"布の約束の試験に無い組: {engine} {tool}。直し方: 次のどれかを渡す: {known}")
    swayed = [Tick({0: root(frame)}, check=True) for frame in range(suite.FRAMES)]
    found = (
        case("rigid", Tool.OFF, swayed, (JobMesh(KIND, cloth.ID),)),
        case("hanging", tool, [Tick({0: root(0)})] * suite.FRAMES),
    )
    return tuple(map(ue_suite.rehosted, found)) if engine == ue_suite.UNREAL else found


def write(directory: Path, engine: str, tool: Tool) -> None:
    suite.write(directory, cases(engine, tool))


def skinned(trace: Trace) -> Trace:
    frames = deform.checked(trace, KIND)
    if trace.manifest.tool_enabled or RENDER in trace.arrays or frames != list(range(trace.manifest.frames)):
        return trace
    shown = cloth.stacked([trace.arrays[f"check/{KIND}/{frame}"] for frame in frames])
    return replace(trace, arrays={**trace.arrays, RENDER: shown})


def read(directory: Path, lines: Thresholds) -> Trace:
    trace, digest = store.read(directory), hashlib.sha256(asset()).hexdigest()
    known = digest if trace.manifest.asset_sha256 == digest else None
    return skinned(inspect.examine(trace, lines, chain.SKELETON, known))


def engines(directory: Path, lines: Thresholds) -> tuple[Trace, Trace] | None:
    there = [name for name in ENGINES if (directory / name).is_dir()]
    if not there:
        return None
    if len(there) != len(ENGINES):
        raise Rejected(f"両エンジンの組が {there[0]} だけ。直し方: {' と '.join(ENGINES)} の両方のフォルダを置く")
    unity, unreal = (read(directory / name, lines) for name in ENGINES)
    for wanted, trace in zip(ENGINES, (unity, unreal), strict=True):
        if trace.manifest.engine_name != wanted:
            raise Rejected(
                f"{wanted} のフォルダに {trace.manifest.engine_name} の軌跡がある。"
                "直し方: フォルダの名前と同じエンジンの軌跡を置く"
            )
    return unity, unreal


def load(directory: Path, lines: Thresholds) -> Cases:
    late = directory / "delayed"
    return Cases(
        read(directory / "rigid", lines),
        read(directory / "hanging", lines),
        read(late, lines) if late.is_dir() else None,
        engines(directory, lines),
    )


def main(arguments: Sequence[str]) -> int:
    lines = thresholds.load()
    try:
        match arguments:
            case ["judge", directory]:
                found = judge(load(Path(directory), lines), lines)
            case ["compare", left, right]:
                found = compare(read(Path(left), lines), read(Path(right), lines), lines)
            case ["write", engine, word, directory]:
                write(Path(directory), engine, suite.named(word))
                return 0
            case _:
                sys.stderr.write(USAGE)
                return 2
    except Rejected as error:
        sys.stderr.write(f"{error}\n")
        return 1
    sys.stdout.buffer.write(found.report.encode("utf-8"))
    return 0 if found.passed else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
