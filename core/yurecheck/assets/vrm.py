import itertools
import struct
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from yurecheck.assets import skeleton
from yurecheck.assets.skeleton import Bone, Skeleton
from yurecheck.ext import jsonvalue
from yurecheck.ext.jsonvalue import Json
from yurecheck.trace.canonical import Vector
from yurecheck.trace.manifest import Rejected

MAGIC = b"glTF"
CONTAINER = 2
JSON_CHUNK = b"JSON"
BINARY_CHUNK = b"BIN\0"
UNTURNED = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
REQUIRED = (
    "hips",
    "spine",
    "head",
    "leftUpperLeg",
    "leftLowerLeg",
    "leftFoot",
    "rightUpperLeg",
    "rightLowerLeg",
    "rightFoot",
    "leftUpperArm",
    "leftLowerArm",
    "leftHand",
    "rightUpperArm",
    "rightLowerArm",
    "rightHand",
)
META: Mapping[str, Json] = {
    "name": "yurecheck synthetic",
    "version": "1",
    "authors": ["Yurecheck"],
    "licenseUrl": "https://vrm.dev/licenses/1.0/",
    "avatarPermission": "everyone",
    "commercialUsage": "corporation",
    "creditNotation": "unnecessary",
    "allowRedistribution": True,
    "modification": "allowModificationRedistribution",
}


@dataclass(frozen=True)
class SpringJoint:
    bone: int
    hit_radius: float
    stiffness: float
    gravity_power: float
    gravity_dir: Vector
    drag_force: float


def node(bones: Sequence[Bone], index: int) -> dict[str, Json]:
    bone = bones[index]
    if tuple(row[:3] for row in bone.rest_local) != UNTURNED:
        raise Rejected(f"骨 {bone.name} の rest に回転か拡大がある。直し方: 合成の VRM の骨は、rest を並進だけで置く")
    found: dict[str, Json] = {"name": bone.name, "translation": [row[3] for row in bone.rest_local]}
    children = [child for child, other in enumerate(bones) if other.parent == index]
    return {**found, "children": children} if children else found


def human_bones(bones: Sequence[Bone]) -> dict[str, Json]:
    found: dict[str, Json] = {
        bone.humanoid: {"node": index} for index, bone in enumerate(bones) if bone.humanoid is not None
    }
    missing = [name for name in REQUIRED if name not in found]
    if missing:
        raise Rejected(
            f"VRM 1.0 の必須の骨が無い: {', '.join(missing)}。直し方: 骨格の定義に、人型の役割の付いた骨を足す"
        )
    return found


def spring_joint(joint: SpringJoint) -> dict[str, Json]:
    return {
        "node": joint.bone,
        "hitRadius": joint.hit_radius,
        "stiffness": joint.stiffness,
        "gravityPower": joint.gravity_power,
        "gravityDir": list(joint.gravity_dir),
        "dragForce": joint.drag_force,
    }


def document(found: Skeleton, spring: Sequence[SpringJoint]) -> dict[str, Json]:
    trouble = skeleton.problem(found)
    if trouble is not None:
        raise Rejected(f"骨格の定義が使えない: {trouble}")
    broken = [
        found.bones[after.bone].name
        for before, after in itertools.pairwise(spring)
        if found.bones[after.bone].parent != before.bone
    ]
    if broken:
        raise Rejected(f"揺れの鎖が親子でつながっていない: {', '.join(broken)}。直し方: 根元から先へ、親子の順に並べる")
    return {
        "asset": {"version": "2.0", "generator": "yurecheck"},
        "extensionsUsed": ["VRMC_vrm", "VRMC_springBone"],
        "scene": 0,
        "scenes": [{"nodes": [index for index, bone in enumerate(found.bones) if bone.parent < 0]}],
        "nodes": [node(found.bones, index) for index in range(len(found.bones))],
        "extensions": {
            "VRMC_vrm": {
                "specVersion": "1.0",
                "meta": META,
                "humanoid": {"humanBones": human_bones(found.bones)},
            },
            "VRMC_springBone": {
                "specVersion": "1.0",
                "springs": [{"name": "chain", "joints": [spring_joint(joint) for joint in spring]}],
            },
        },
    }


def glb(found: Skeleton, spring: Sequence[SpringJoint]) -> bytes:
    text = jsonvalue.canonical(document(found, spring)).strip().encode("utf-8")
    body = text + b" " * (-len(text) % 4)
    chunks = struct.pack("<I", len(body)) + JSON_CHUNK + body + struct.pack("<I", 0) + BINARY_CHUNK
    return MAGIC + struct.pack("<II", CONTAINER, 12 + len(chunks)) + chunks
