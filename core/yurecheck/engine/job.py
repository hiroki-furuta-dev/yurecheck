from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum

from yurecheck.ext import tokens
from yurecheck.ext.jsonvalue import Json
from yurecheck.ruler.bone import Joint, Rigid
from yurecheck.trace.manifest import Rejected

FORMAT = "yurecheck.job/1.1.0"


class Tool(StrEnum):
    OFF = "off"
    REFERENCE = "reference"
    UNIVRM = "univrm"
    KAWAII = "kawaii"
    UNITY_CLOTH = "unity_cloth"
    MAGICACLOTH2_BONE = "magicacloth2_bone"
    MAGICACLOTH2_MESH = "magicacloth2_mesh"
    ANIM_DYNAMICS = "anim_dynamics"
    CHAOS_CLOTH = "chaos_cloth"
    CHIFFON = "chiffon"
    PHYSBONE = "physbone"


@dataclass(frozen=True)
class JobBone:
    name: str
    parent: int


@dataclass(frozen=True)
class ChainJoint:
    bone: int
    joint: Joint


@dataclass(frozen=True)
class JobMesh:
    kind: str
    name: str


@dataclass(frozen=True)
class Tick:
    poses: Mapping[int, Rigid]
    reset: bool = False
    teleport: bool = False
    check: bool = False
    knobs: Mapping[int, Joint] = field(default_factory=dict[int, Joint])


@dataclass(frozen=True)
class Job:
    sections: Mapping[str, Mapping[str, Json]]
    asset_file: str
    asset_sha256: str
    tool: Tool
    dt_num: int
    dt_den: int
    bones: Sequence[JobBone]
    chain: Sequence[ChainJoint]
    ticks: Sequence[Tick]
    meshes: Sequence[JobMesh] = ()


def doubles(*values: float) -> str:
    return " ".join(map(tokens.bits, values))


def joint_line(word: str, bone: int, joint: Joint) -> str:
    numbers = doubles(
        *joint.translation,
        *joint.rotation,
        joint.hit_radius,
        joint.stiffness,
        joint.gravity_power,
        *joint.gravity_dir,
        joint.drag_force,
    )
    return f"{word} {bone} {numbers}"


def tick_lines(tick: Tick) -> list[str]:
    marks = [
        name for name, wanted in (("reset", tick.reset), ("teleport", tick.teleport), ("check", tick.check)) if wanted
    ]
    poses = [f"pose {bone} {doubles(*pose.position, *pose.rotation)}" for bone, pose in sorted(tick.poses.items())]
    knobs = [joint_line("knob", bone, joint) for bone, joint in sorted(tick.knobs.items())]
    return [" ".join(("tick", *marks)), *poses, *knobs]


def circular(parents: Sequence[int]) -> bool:
    ended = {-1}
    for start in range(len(parents)):
        path: set[int] = set()
        above = start
        while above not in ended:
            if above in path:
                return True
            path.add(above)
            above = parents[above]
        ended |= path
    return False


def problem(job: Job) -> str | None:
    if not job.bones:
        return "骨が無い。直し方: 骨を1つ以上書く"
    names = [bone.name for bone in job.bones]
    if len(set(names)) != len(names):
        return "同じ名前の骨がある。直し方: 骨の名前を素材の中で1つずつにする"
    count = len(names)
    parents = [bone.parent for bone in job.bones]
    used = {bone for tick in job.ticks for bone in (*tick.poses, *tick.knobs)} | {found.bone for found in job.chain}
    if any(not -1 <= parent < count for parent in parents) or any(not 0 <= bone < count for bone in used):
        return f"骨の番号が 0〜{count - 1} の外にある。直し方: 骨の一覧にある番号を書く(親の無い骨の親は -1)"
    if circular(parents):
        return "骨の親をたどると同じ骨に戻る。直し方: 親をたどると、親の無い骨(親は -1)で必ず終わるようにする"
    if not job.ticks:
        return "刻みが無い。直し方: 刻みを1つ以上書く"
    chained = job.tool is Tool.REFERENCE or (job.tool in (Tool.ANIM_DYNAMICS, Tool.KAWAII) and bool(job.chain))
    if chained != bool(job.chain):
        return "道具と鎖の有無が合わない。直し方: 鎖は、reference・anim_dynamics・kawaii の仕事にだけ書く"
    if any(tick.check for tick in job.ticks) != bool(job.meshes):
        return "頂点を読む刻みとメッシュの有無が合わない。直し方: メッシュを書き、読む刻みに check の印を付ける"
    kinds = [mesh.kind for mesh in job.meshes]
    if len(set(kinds)) != len(kinds):
        return "同じ種類のメッシュが2つある。直し方: メッシュを種類ごとに1つ書く"
    if job.tool is Tool.OFF and any(tick.knobs for tick in job.ticks):
        return "道具の無い仕事につまみがある。直し方: つまみは、道具を入れた仕事にだけ書く"
    return None


def text(job: Job) -> str:
    trouble = problem(job)
    if trouble is not None:
        raise Rejected(f"仕事のファイルを書けない: {trouble}")
    lines = [FORMAT]
    for name, members in job.sections.items():
        lines.extend((f"section {name}", *tokens.bit_words(members)))
    lines.extend(
        (
            f"asset {tokens.named(job.asset_file)} {job.asset_sha256}",
            f"tool {job.tool}",
            f"dt {job.dt_num} {job.dt_den}",
            *(f"bone {tokens.named(bone.name)} {bone.parent}" for bone in job.bones),
            *(joint_line("joint", found.bone, found.joint) for found in job.chain),
            *(f"mesh {mesh.kind} {tokens.named(mesh.name)}" for mesh in job.meshes),
        )
    )
    for tick in job.ticks:
        lines.extend(tick_lines(tick))
    return "\n".join(lines) + "\n"
