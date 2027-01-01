import hashlib
import math
import shutil
import subprocess
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path

from yurecheck.assets import avatar, casing, clips, counting, gltf, patch, swinging, variants, vrm
from yurecheck.assets.avatar import Avatar, Hit, Strand
from yurecheck.assets.casing import Cover
from yurecheck.assets.clips import Clip
from yurecheck.assets.patch import Patch, Resize, Turn
from yurecheck.assets.skeleton import Bone, Skeleton
from yurecheck.engine import denting, job, overrides, preview, suite, swaying
from yurecheck.engine.job import ChainJoint, Job, JobBone, Tick, Tool
from yurecheck.experiment import ledger
from yurecheck.experiment.ledger import (
    Axis,
    Condition,
    Config,
    Cross,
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
from yurecheck.ext.jsonvalue import Json
from yurecheck.judge import breaking, deform, standards, thresholds
from yurecheck.judge.standards import Official
from yurecheck.judge.thresholds import Thresholds
from yurecheck.metrics import breaking as peaks
from yurecheck.metrics import lifting, penetration, settling
from yurecheck.metrics import swaying as sway
from yurecheck.metrics.breaking import Part
from yurecheck.metrics.lifting import Lift
from yurecheck.metrics.penetration import Dent
from yurecheck.metrics.settling import Settling
from yurecheck.metrics.swaying import Sway
from yurecheck.report.measure import SETTLED_FLOOR_M
from yurecheck.ruler import bone
from yurecheck.ruler.bone import Joint, Rigid
from yurecheck.synthetic import header
from yurecheck.trace import inspect, orientation, store
from yurecheck.trace.manifest import Manifest, Rejected
from yurecheck.trace.store import Trace
from yurecheck.trace.tags import Tag
from yurecheck.trace.verdict import Finding, Judgment, Outcome, Status

SCHEMA = "yurecheck.dispatch/1.0.0"
PLAN_FILE = "dispatch.json"
JOB_FILE = "job.txt"
FAILURES = "failures.txt"
CUSTOM = "custom"
SLOWEST_FPS = 10
FASTEST_FPS = 240
NAMED = 16
LIMIT_S = 600.0
TAIL = 2000
PLACE_LINE = "P01.rest_abs"
BONED = ("bones/primary", "bones/final", "bones/pos", "bones/rot")
HEADERS: Mapping[Engine, header.Engine] = {Engine.UNITY: "unity", Engine.UNREAL: "unreal"}

LONE = (Tool.ANIM_DYNAMICS, Tool.KAWAII)
SHARED = (*LONE, Tool.MAGICACLOTH2_BONE)

type Scalar = str | int | float | bool
type Execute = Callable[[Sequence[str]], None]

NOTHING: Mapping[str, Scalar] = {}


@dataclass(frozen=True)
class Gear:
    word: Tool
    judged: standards.Tool | None
    steady: bool = True

    @property
    def homes(self) -> frozenset[Engine]:
        return ledger.UNITY | ledger.UNREAL if self.judged is None else ledger.HOMES[self.judged]


GEARS: Mapping[str, Gear] = {
    "none": Gear(Tool.OFF, None),
    "reference": Gear(Tool.REFERENCE, standards.Tool.REFERENCE),
    "univrm": Gear(Tool.UNIVRM, standards.Tool.UNIVRM),
    "kawaii": Gear(Tool.KAWAII, standards.Tool.KAWAII_PHYSICS, steady=False),
    "magicacloth2_bone": Gear(Tool.MAGICACLOTH2_BONE, standards.Tool.MAGICA_CLOTH_2, steady=False),
    "magicacloth2_mesh": Gear(Tool.MAGICACLOTH2_MESH, standards.Tool.MAGICA_CLOTH_2, steady=False),
    "anim_dynamics": Gear(Tool.ANIM_DYNAMICS, standards.Tool.ANIM_DYNAMICS, steady=False),
    "chaos_cloth": Gear(Tool.CHAOS_CLOTH, standards.Tool.CHAOS_CLOTH, steady=False),
    "chiffon": Gear(Tool.CHIFFON, standards.Tool.CHIFFON, steady=False),
    "physbone": Gear(Tool.PHYSBONE, standards.Tool.PHYSBONE, steady=False),
}


@dataclass(frozen=True)
class Target:
    engine: str
    tool: str
    seed: int = 0

    def __post_init__(self) -> None:
        if self.engine not in tuple(Engine):
            raise Rejected(f"エンジン {self.engine} が無い。直し方: 次のどれかを書く: {', '.join(Engine)}")
        if self.tool not in GEARS:
            raise Rejected(f"道具 {self.tool} が無い。直し方: 次のどれかを書く: {', '.join(GEARS)}")
        ledger.guard(self.tool, self.engine)
        if self.home not in self.gear.homes:
            raise Rejected(
                f"道具 {self.tool} は {self.engine} で動かない。"
                f"直し方: エンジンを {'、'.join(sorted(self.gear.homes))} にするか、道具を替える"
            )
        if self.seed < 0:
            raise Rejected(f"種 {self.seed} が負。直し方: 0 以上の整数で書く")

    @property
    def home(self) -> Engine:
        return Engine(self.engine)

    @property
    def gear(self) -> Gear:
        return GEARS[self.tool]


@dataclass(frozen=True)
class Order:
    target: Target
    motion: str | Clip | Sequence[swinging.Tick]
    variant: str = "default"
    values: Mapping[str, float] = field(default_factory=dict[str, float])
    groups: tuple[str, ...] = ()
    fps: int = clips.FPS
    seconds: float = clips.SECONDS


@dataclass(frozen=True)
class Plan:
    target: Target
    job: Job
    asset: bytes
    source_sha256: str
    found: Avatar
    moving: tuple[int, ...]
    clip: Clip
    still: tuple[tuple[Rigid, ...], ...]

    @property
    def run_id(self) -> str:
        return jsonvalue.text(self.job.sections["run"], "run_id")

    @property
    def name(self) -> str:
        return self.run_id[:NAMED]

    @property
    def changed(self) -> bool:
        return self.job.asset_sha256 != self.source_sha256

    def results(self, directory: Path) -> Path:
        return directory / "results" / self.name


@dataclass(frozen=True)
class Sample:
    looked: tuple[int, ...]
    idle: tuple[int, ...]


@dataclass(frozen=True)
class Scores:
    dent: Dent
    lift: Lift | None
    length_m: float


@dataclass(frozen=True)
class Swung:
    number: int
    name: str
    judgments: tuple[Judgment, ...]
    sway: Sway | None
    settling: tuple[Settling, ...] | None


@dataclass(frozen=True)
class Observation:
    run_id: str
    findings: tuple[Finding, ...]
    whole: tuple[Judgment, ...] = ()
    strands: tuple[Swung, ...] = ()
    official: Official | None = None
    scores: Scores | None = None
    manifest: Manifest | None = None

    @property
    def status(self) -> Status:
        return Status.NOT_ESTABLISHED if self.findings else Status.ESTABLISHED

    @property
    def judgments(self) -> tuple[Judgment, ...]:
        return (*self.whole, *(judgment for strand in self.strands for judgment in strand.judgments))

    @property
    def broken(self) -> Outcome:
        return breaking.layer(self.judgments) if self.judgments else Outcome.NOT_OBSERVED


def digest(value: Json) -> str:
    return hashlib.sha256(jsonvalue.canonical(value).encode("utf-8")).hexdigest()


def picked(count: int, every: int) -> tuple[int, ...]:
    if every < 1:
        raise Rejected(f"測る間隔 {every} が正でない。直し方: 1 以上の整数で書く")
    return tuple(range(count - 1, -1, -every))[::-1]


def acted(found: Avatar, order: Order) -> Clip:
    if isinstance(order.motion, str):
        checked_rate(order.fps)
        return clips.clip(found, order.motion, order.fps, order.seconds)
    if isinstance(order.motion, Clip):
        return order.motion
    return Clip(CUSTOM, order.fps, tuple(order.motion), (Tag.MOVE,) * len(order.motion))


def checked_rate(fps: int) -> None:
    if not SLOWEST_FPS <= fps <= FASTEST_FPS:
        raise Rejected(f"1秒の刻み {fps} が {SLOWEST_FPS}〜{FASTEST_FPS} の外。直し方: 範囲の中の整数で書く")


def checked_clip(found: Avatar, clip: Clip) -> None:
    checked_rate(clip.fps)
    if not clip.ticks or len(clip.marks) != len(clip.ticks):
        raise Rejected(
            f"動き {clip.name} の刻みが {len(clip.ticks)}、区間の印が {len(clip.marks)}。"
            "直し方: 刻みを1つ以上、印を刻みと同じ数だけ渡す"
        )
    for number, tick in enumerate(clip.ticks):
        if len(tick.poses) != len(found.nodes):
            raise Rejected(
                f"動き {clip.name} の刻み {number} の姿勢が {len(tick.poses)} 個で、節の {len(found.nodes)} 個と違う。"
                "直し方: 全部の節の局所の姿勢を、節の並び順で渡す"
            )
        if not all(math.isfinite(value) for pose in tick.poses for value in (*pose.position, *pose.rotation)):
            raise Rejected(f"動き {clip.name} の刻み {number} に有限でない数がある。直し方: 位置と回転を有限の数で渡す")


def swinging_strands(found: Avatar, target: Target) -> tuple[int, ...]:
    moving = tuple(number for number, strand in enumerate(found.strands) if overrides.reach(strand) > 0.0)
    if not moving:
        raise Rejected("長さのある揺れの鎖が無い。直し方: 骨を2本以上つないだ揺れの鎖のある VRM を渡す")
    for number in moving:
        strand = found.strands[number]
        if found.nodes[strand.bones[0]].parent < 0:
            raise Rejected(f"揺れの鎖 {strand.name} の根元に親が無い。直し方: 動きを受ける骨の下に鎖を置く")
    if target.gear.word is Tool.REFERENCE:
        only = found.strands[moving[0]]
        if len(moving) > 1 or only.hits or only.center is not None:
            raise Rejected(
                f"参照の道具は、当たり判定も中心も無い鎖を1本だけ動かす(鎖 {len(moving)} 本、"
                f"{only.name} の当たり判定 {len(only.hits)} 個)。直し方: univrm を使うか、鎖が1本の素材で変種 no_colliders を使う"
            )
    if target.gear.word in SHARED:
        confirm_bare(target, [found.strands[number] for number in moving])
    return moving


def confirm_bare(target: Target, strands: Sequence[Strand]) -> None:
    if target.gear.word in LONE and len(strands) > 1:
        raise Rejected(
            f"{target.tool} は、枝分かれの無い鎖を1本だけ動かす(鎖 {len(strands)} 本)。"
            "直し方: 長さのある揺れの鎖が1本だけの素材を使う"
        )
    for strand in strands:
        if strand.hits or strand.center is not None:
            raise Rejected(
                f"{target.tool} の受け口は、揺れの鎖の当たり判定と中心を道具に渡さない({strand.name} の当たり判定 "
                f"{len(strand.hits)} 個)。直し方: 中心の無い素材で、変種 no_colliders を使う"
            )


def settings(joint: Joint) -> tuple[float, float, tuple[float, float, float], float]:
    return (joint.stiffness, joint.gravity_power, joint.gravity_dir, joint.drag_force)


def shared_joints(strand: Strand) -> tuple[Joint, ...]:
    *held, last = strand.chain.joints
    first = held[0]
    if any(settings(joint) != settings(first) for joint in held):
        raise Rejected(
            f"揺れの鎖 {strand.name} の関節ごとに剛性・重力・減衰が違うが、この道具は鎖に1組しか持てない。"
            "直し方: 末端を除く全部の関節に同じ値を書いた素材を使う"
        )
    tail = replace(
        last,
        stiffness=first.stiffness,
        gravity_power=first.gravity_power,
        gravity_dir=first.gravity_dir,
        drag_force=first.drag_force,
    )
    return (*held, tail)


def joined(found: Avatar, moving: Sequence[int], word: Tool) -> tuple[ChainJoint, ...]:
    if word not in (Tool.REFERENCE, *SHARED):
        return ()
    strands = [found.strands[number] for number in moving]
    return tuple(
        ChainJoint(index, joint)
        for strand in strands
        for index, joint in zip(
            strand.bones, shared_joints(strand) if word in SHARED else strand.chain.joints, strict=True
        )
    )


def swayed_bones(found: Avatar) -> frozenset[int]:
    return frozenset(index for strand in found.strands for index in strand.bones)


def flowed(found: Avatar, clip: Clip) -> list[tuple[Rigid, ...]]:
    swaying_ = swayed_bones(found)
    posed = [avatar.settled(found, tick.poses) for tick in clip.ticks]
    for number, poses in enumerate(posed):
        turned = [found.nodes[index].name for index in sorted(swaying_) if poses[index] != found.nodes[index].rest]
        if turned:
            raise Rejected(
                f"動き {clip.name} の刻み {number} が、揺れの鎖の骨 {turned[0]} を動かしている。"
                "直し方: 揺れの鎖の骨は元の姿勢のままにし、動きは道具に計算させる"
            )
    return posed


def ticked(found: Avatar, clip: Clip, posed: Sequence[Sequence[Rigid]]) -> list[Tick]:
    swaying_ = swayed_bones(found)
    made: list[Tick] = []
    for number, poses in enumerate(posed):
        before = posed[number - 1] if number else ()
        kept = {
            index: pose for index, pose in enumerate(poses) if not before or index in swaying_ or pose != before[index]
        }
        made.append(Tick(kept, reset=clip.ticks[number].reset))
    return made


def resizes(old: Strand, new: Strand) -> dict[Hit, float]:
    if not new.hits:
        return {}
    return {before: after.shape.radius for before, after in zip(old.hits, new.hits, strict=True) if before != after}


def uncollided(data: bytes, bare: Sequence[int]) -> bytes:
    if not bare:
        return data
    root = patch.springs(data)
    springs = [
        {key: value for key, value in spring.items() if key != "colliderGroups"} if number in bare else spring
        for number, spring in enumerate(jsonvalue.tables(root, "springs"))
    ]
    text = dict(reversed(gltf.chunks(data)))[vrm.JSON_CHUNK].decode("utf-8")
    return patch.packed(data, patch.rewritten(text, {**root, "springs": springs}))


def turns(pairs: Sequence[tuple[Strand, Strand]]) -> list[Turn]:
    return [
        Turn(
            number,
            old.name,
            place,
            old.bones[place],
            {
                "stiffness": after.stiffness,
                "dragForce": after.drag_force,
                "gravityPower": after.gravity_power,
                "hitRadius": after.hit_radius,
            },
        )
        for number, (old, new) in enumerate(pairs)
        for place, (before, after) in enumerate(zip(old.chain.joints, new.chain.joints, strict=True))
        if before != after
    ]


def baked(source: bytes, trial: Avatar) -> bytes:
    refused = Rejected(
        "設定を VRM に書き込んでも、渡した揺れの設定にならない。"
        "直し方: 同じ VRM から読んだ体に、変種かつまみだけを当てて渡す"
    )
    original = avatar.load(source)
    try:
        pairs = list(zip(original.strands, trial.strands, strict=True))
        joints = turns(pairs)
        sizes = {hit: radius for old, new in pairs for hit, radius in resizes(old, new).items()}
    except ValueError as error:
        raise refused from error
    wanted = Patch(
        hashlib.sha256(source).hexdigest(), tuple(joints), tuple(Resize(hit, size) for hit, size in sizes.items())
    )
    bare = [number for number, (old, new) in enumerate(pairs) if old.hits and not new.hits]
    made = uncollided(patch.applied(source, wanted), bare)
    if avatar.load(made).strands != trial.strands:
        raise refused
    return made


def sections(
    source: str, trial: Avatar, clip: Clip, target: Target, settings: Mapping[str, Scalar], asset: str, springs: str
) -> dict[str, dict[str, Json]]:
    case, cloth = casing.built(trial)
    heights = [point[1] for point in case.cover.rest]
    counted = counting.counted(trial)
    gear = target.gear
    whole: dict[str, dict[str, Json]] = {}
    for name, members in header.header(HEADERS[target.home], len(clip.ticks), clip.fps).items():
        if isinstance(members, Mapping):
            whole[name] = {key: value for key, value in members.items() if key not in suite.RECEIVED.get(name, ())}
    changed: dict[str, dict[str, Json]] = {
        "tool": {
            "name": "none" if gear.word is Tool.OFF else str(gear.word),
            "enabled": gear.word is not Tool.OFF,
            "determinism": "deterministic" if gear.steady else "tolerance",
            "cross_engine_comparable": gear.word in (Tool.OFF, Tool.REFERENCE),
        },
        "receiver": {"name": f"yurecheck-{target.engine}"},
        "asset": {
            "id": f"vrm-{source[:NAMED]}",
            "sha256": asset,
            "format": "vrm1",
            "tier": "production",
            "height_m": max(heights) - min(heights),
            "closed_body": not case.holes,
            "role_inventory_sha256": digest([[strand.name, list(strand.bones)] for strand in trial.strands]),
        },
        "config": {
            "origin": str(Origin.DEFAULT if asset == source else Origin.YURECHECK),
            "source_sha256": springs,
            "requested": settings,
        },
        "motion": {"id": clip.name, "sha256": motion_sha256(clip)},
        "repeat": {"seed": target.seed, "process": "warm"},
        "counts": {
            "parts": counted.counts.components,
            "influencing_bones": counted.bones,
            "colliders": counted.counts.colliders,
            "collision_checks": counted.counts.collision_checks,
            "cloth_vertices": len(cloth.rest),
        },
    }
    return {name: {**members, **changed.get(name, {})} for name, members in whole.items()}


def motion_sha256(clip: Clip) -> str:
    return digest(
        {
            "marks": [int(mark) for mark in clip.marks],
            "resets": [tick.reset for tick in clip.ticks],
            "poses": [[[*pose.position, *pose.rotation] for pose in tick.poses] for tick in clip.ticks],
        }
    )


def run_id(found: Job, seed: int) -> str:
    kept: dict[str, Mapping[str, Json]] = {name: rows for name, rows in found.sections.items() if name != "run"}
    kept["repeat"] = {"seed": seed}
    return hashlib.sha256(job.text(replace(found, sections=kept)).encode("utf-8")).hexdigest()


def prepare(source: bytes, trial: Avatar, clip: Clip, target: Target, settings: Mapping[str, Scalar] = NOTHING) -> Plan:
    checked_clip(trial, clip)
    moving = swinging_strands(trial, target)
    posed = flowed(trial, clip)
    asset = baked(source, trial)
    sha256, original = (hashlib.sha256(data).hexdigest() for data in (asset, source))
    word = target.gear.word
    joints = joined(trial, moving, word)
    ticks = ticked(trial, clip, posed)
    if word is Tool.MAGICACLOTH2_BONE:
        ticks[0] = replace(ticks[0], knobs={entry.bone: entry.joint for entry in joints})
    whole = Job(
        sections(original, trial, clip, target, settings, sha256, patch.settings_sha256(source)),
        f"{sha256}.vrm",
        sha256,
        word,
        1,
        clip.fps,
        tuple(JobBone(node.name, node.parent) for node in trial.nodes),
        joints if word in suite.CHAINED else (),
        ticks,
    )
    run: dict[str, Json] = {"run_id": run_id(whole, target.seed), "attempt_id": "0001", "kind": "trace"}
    return Plan(
        target,
        replace(whole, sections={**whole.sections, "run": run}),
        asset,
        original,
        trial,
        moving,
        clip,
        tuple(avatar.world(trial, poses) for poses in posed),
    )


def described(plan: Plan) -> str:
    return jsonvalue.canonical(
        {
            "schema": SCHEMA,
            "name": plan.name,
            "run_id": plan.run_id,
            "engine": plan.target.engine,
            "tool": plan.target.tool,
            "source_sha256": plan.source_sha256,
            "frame_tags": [int(mark) for mark in plan.clip.marks],
            "manifest": plan.job.sections,
        }
    )


def write(plan: Plan, directory: Path) -> None:
    text = job.text(plan.job)
    own = f"{plan.name}.job"
    jobs, assets = directory / "jobs", directory / "assets"
    try:
        others = sorted(path.name for path in jobs.glob("*.job") if path.name != own)
        if others:
            raise Rejected(f"{jobs} に別の仕事 {others[0]} がある。直し方: 仕事ごとに別のフォルダを渡す")
        for home in (jobs, assets):
            home.mkdir(parents=True, exist_ok=True)
        (assets / plan.job.asset_file).write_bytes(plan.asset)
        for path, content in (
            (jobs / own, text),
            (directory / JOB_FILE, text),
            (directory / PLAN_FILE, described(plan)),
        ):
            path.write_text(content, encoding="utf-8", newline="\n")
    except OSError as error:
        raise Rejected(f"仕事を書けない: {error}。直し方: 書き込めるフォルダを渡す") from error


def requested(order: Order) -> Mapping[str, Scalar]:
    groups = {f"group{number}": name for number, name in enumerate(order.groups)}
    return {"variant": order.variant, **groups, **order.values}


def emit(path: Path, directory: Path, order: Order) -> Plan:
    try:
        source = path.read_bytes()
    except OSError as error:
        raise Rejected(f"VRM のファイルを読めない: {error}。直し方: ある VRM 1.0 のファイルを渡す") from error
    trial = variants.applied(avatar.load(source), order.variant)
    if order.values:
        trial = overrides.overridden(trial, order.groups, order.values)
    plan = prepare(source, trial, acted(trial, order), order.target, requested(order))
    write(plan, directory)
    return plan


def boned(plan: Plan) -> Skeleton:
    names = {index: name for name, index in plan.found.humanoid.items()}
    return Skeleton(
        jsonvalue.text(plan.job.sections["asset"], "id"),
        tuple(
            Bone(node.name, node.parent, bone.affine(node.rest), names.get(index))
            for index, node in enumerate(plan.found.nodes)
        ),
        (),
    )


def mismatched(plan: Plan, trace: Trace) -> list[Finding]:
    found = trace.manifest
    pairs: tuple[tuple[str, str | int | bool, str | int | bool], ...] = (
        ("run_id", plan.run_id, found.run_id),
        ("素材の SHA-256", plan.job.asset_sha256, found.asset_sha256),
        ("エンジン", plan.target.engine, found.engine_name),
        ("道具の有無", plan.job.tool is not Tool.OFF, found.tool_enabled),
        ("刻みの数", len(plan.clip.ticks), found.frames),
        ("1秒の刻み", plan.clip.fps * found.dt_num, found.dt_den),
    )
    return [
        Finding("job-mismatch", store.MANIFEST_FILE, f"{name}が仕事と違う(仕事 {want}、軌跡 {got})")
        for name, want, got in pairs
        if want != got
    ]


def unboned(plan: Plan, trace: Trace) -> list[Finding]:
    count = len(plan.found.nodes)
    return [
        Finding("asset-mismatch", name, f"骨の数が {size} で、素材の {count} と違う")
        for name in BONED
        if name in trace.arrays and (size := arrays.shape(trace.arrays[name])[1]) != count
    ]


def covering(name: str, cover: Cover | None, usual: Cover, count: int) -> Cover:
    if cover is None:
        return usual
    if max(corner for corners in cover.sources for corner in corners) >= count:
        raise Rejected(f"{name}が、素材の {count} 頂点に無い頂点を指す。直し方: 同じ VRM から作った面を渡す")
    return cover


def fixed_bones(found: Avatar) -> tuple[int, ...]:
    moved = set(swayed_bones(found))
    for index, node in enumerate(found.nodes):
        if node.parent in moved:
            moved.add(index)
    return tuple(index for index in range(len(found.nodes)) if index not in moved)


def misplaced(plan: Plan, trace: Trace, bones: Skeleton, lines: Thresholds) -> list[Finding]:
    wanted = arrays.of([[list(pose.position) for pose in poses] for poses in plan.still], "<f8")
    line = lines.value(PLACE_LINE)
    found: list[Finding] = []
    for name, actual, own in (
        ("bones/primary", peaks.points(peaks.followed(trace, bones)), tuple(range(len(plan.found.nodes)))),
        ("bones/pos", trace.arrays["bones/pos"], fixed_bones(plan.found)),
    ):
        apart = arrays.apart(arrays.columns(actual, own), arrays.columns(wanted, own))
        worst = max(apart)
        if worst > line:
            frame, place = divmod(apart.index(worst), len(own))
            found.append(
                Finding(
                    "pose-mismatch",
                    name,
                    f"揺れない骨か一次姿勢が、仕事の姿勢から {worst:.3g} m 離れている(線は {line:.3g} m)。"
                    f"刻み {frame} の {plan.found.nodes[own[place]].name}。"
                    "直し方: 受け口の座標の変換と、姿勢を書き込む順を確かめる",
                )
            )
    return found


def received(directory: Path, plan: Plan, lines: Thresholds) -> Trace | tuple[Finding, ...]:
    try:
        trace = store.read(directory)
    except Rejected as error:
        return (Finding("trace-unreadable", store.MANIFEST_FILE, str(error)),)
    found = [*trace.findings, *mismatched(plan, trace), *unboned(plan, trace)]
    if not found:
        found = [
            *inspect.timing_findings(trace, lines),
            *inspect.summary_findings(trace),
            *orientation.manifest_findings(trace.manifest),
            *inspect.rotation_findings(trace, lines),
            *misplaced(plan, trace, boned(plan), lines),
        ]
    if found:
        return tuple(found)
    marks = arrays.of([float(mark) for mark in plan.clip.marks], "|u1")
    return replace(trace, arrays={**trace.arrays, "frame_tags": marks})


def swung(trace: Trace, bones: Skeleton, plan: Plan, number: int, finite: bool, lines: Thresholds) -> Swung:
    strand = plan.found.strands[number]
    part = Part(strand.name, strand.bones)
    return Swung(
        number,
        strand.name,
        (breaking.swing(trace, bones, part, lines), breaking.speed(trace, bones, part, lines)),
        sway.sway(trace, bones, part, lines.value(swaying.CUT), lines.value(swaying.SPAN)) if finite else None,
        settling.settle(trace, bones, part, SETTLED_FLOOR_M) if finite else None,
    )


def scored(
    trace: Trace, plan: Plan, shell: Cover | None, cloth: Cover | None, sample: Sample, lines: Thresholds
) -> Scores:
    case, draped = casing.built(plan.found)
    count = sum(arrays.shape(piece.points)[0] for piece in plan.found.worn)
    body = covering("評価殻", shell, case.cover, count)
    worn = covering("揺れの面", cloth, draped, count)
    fit = avatar.fitted(plan.found.worn)
    points: dict[int, Values] = {
        frame: avatar.wrapped(fit, deform.world_poses(trace, frame)) for frame in {*sample.looked, *sample.idle}
    }
    spacing = lines.value(denting.SPACING)
    length = max(overrides.reach(plan.found.strands[number]) for number in plan.moving)

    def shown(cover: Cover, frames: Sequence[int]) -> Values:
        return arrays.stacked([casing.followed(cover, points[frame]) for frame in frames])

    dent = penetration.dent(
        preview.surface(body),
        preview.surface(worn),
        shown(body, sample.looked),
        shown(worn, sample.looked),
        spacing,
        lines.value(denting.SLACK),
    )
    idle = [frame for frame in sample.idle if plan.clip.marks[frame] is Tag.IDLE]
    lift = (
        lifting.lift(
            preview.surface(body),
            preview.surface(worn),
            shown(body, idle),
            shown(worn, idle),
            arrays.stacked([casing.followed(worn, avatar.wrapped(fit, plan.still[frame])) for frame in idle]),
            arrays.of([float(Tag.IDLE)] * len(idle), "<i8"),
            spacing,
            length,
        )
        if idle
        else None
    )
    return Scores(replace(dent, frame=sample.looked[dent.frame]), lift, length)


def official(plan: Plan) -> Official | None:
    tool = plan.target.gear.judged
    if tool is None:
        return None
    if tool is standards.Tool.PHYSBONE:
        return standards.physbone(standards.PhysBone(standards.Platform.PC, None), None)
    body = counting.counted(plan.found)
    if tool in standards.VRM_TOOLS:
        return standards.cluster(tool, body)
    return standards.unranked(tool, body.counts)


def sampled(plan: Plan, every: int = preview.EVERY, idle_every: int = preview.IDLE_EVERY) -> Sample:
    count = len(plan.clip.ticks)
    return Sample(picked(count, every), picked(count, idle_every))


def collect(
    directory: Path,
    plan: Plan,
    shell: Cover | None = None,
    cloth: Cover | None = None,
    sample: Sample | None = None,
    lines: Thresholds | None = None,
) -> Observation:
    ruled = lines or thresholds.load()
    trace = received(directory, plan, ruled)
    if not isinstance(trace, Trace):
        return Observation(plan.run_id, trace)
    bones = boned(plan)
    whole = (breaking.finite(trace), breaking.stretch(trace, bones, ruled))
    finite = not peaks.nonfinite(trace)
    return Observation(
        plan.run_id,
        (),
        whole,
        tuple(swung(trace, bones, plan, number, finite, ruled) for number in plan.moving),
        official(plan),
        scored(trace, plan, shell, cloth, sample or sampled(plan), ruled) if finite else None,
        trace.manifest,
    )


def entry(
    plan: Plan,
    seen: Observation,
    body: str,
    familiarity: Familiarity,
    axis: Axis = Axis.D_TOOLS_IN_ENGINE,
    cross: Cross | None = None,
) -> Entry:
    if seen.manifest is None or seen.run_id != plan.run_id:
        raise Rejected(
            "計測が成立していないか、別の仕事の観測を、台帳の行にしようとした。直し方: 成立した計測と、その仕事を渡す"
        )
    engine, tool, receiver = (jsonvalue.member(seen.manifest.raw, name) for name in ("engine", "tool", "receiver"))
    gear = plan.target.gear
    return Entry(
        axis,
        Condition(
            Subject(body, plan.source_sha256, familiarity),
            Subject(plan.clip.name, jsonvalue.text(plan.job.sections["motion"], "sha256"), familiarity),
            Config(Origin.YURECHECK if plan.changed else Origin.DEFAULT, patch.settings_sha256(plan.asset)),
            Runtime(
                plan.target.home,
                jsonvalue.text(engine, "version"),
                jsonvalue.text(engine, "build"),
                jsonvalue.text(engine, "render"),
                jsonvalue.text(receiver, "commit"),
            ),
            Instrument(
                gear.judged or standards.Tool.REFERENCE,
                jsonvalue.text(tool, "version"),
                jsonvalue.text(jsonvalue.member(tool, "solver_mode"), "actual"),
                gear.word is not Tool.OFF,
            ),
            Mode.P,
            plan.clip.fps,
            seed=plan.target.seed,
        ),
        cross,
    )


def execute(command: Sequence[str], limit_s: float = LIMIT_S) -> None:
    tool = shutil.which(command[0])
    if tool is None:
        raise Rejected(f"コマンド {command[0]} が無い。直し方: 実行できるコマンドの名前かパスを書く")
    try:
        done = subprocess.run((tool, *command[1:]), capture_output=True, timeout=limit_s, check=False)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise Rejected(f"コマンドを最後まで流せない: {error}。直し方: コマンドだけを手で流して原因を調べる") from error
    if done.returncode != 0:
        told = (done.stderr or done.stdout).decode("utf-8", errors="replace").strip()[-TAIL:]
        raise Rejected(f"コマンドが終了コード {done.returncode} で失敗した。直し方: 次の出力を読んで直す\n{told}")


def flow(plan: Plan, directory: Path, command: Sequence[str], run: Execute = execute) -> Path:
    home = directory.resolve()
    write(plan, home)
    results = plan.results(home)
    if results.exists():
        shutil.rmtree(results)
    try:
        run((*command, str(home)))
    except Rejected as error:
        path = home / FAILURES
        told = path.read_text(encoding="utf-8", errors="replace").strip()[-TAIL:] if path.is_file() else ""
        raise Rejected(f"仕事 {plan.name} を流せない: {error}\n{told}".rstrip()) from error
    return results
