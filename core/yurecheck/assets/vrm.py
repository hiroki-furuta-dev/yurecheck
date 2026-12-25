import itertools
import struct
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from yurecheck.assets import mesh as shapes
from yurecheck.assets import skeleton
from yurecheck.assets.mesh import Mesh
from yurecheck.assets.skeleton import Bone, Skeleton
from yurecheck.ext import jsonvalue
from yurecheck.ext.jsonvalue import Json
from yurecheck.trace.canonical import Vector
from yurecheck.trace.manifest import Rejected

MAGIC = b"glTF"
CONTAINER = 2
JSON_CHUNK = b"JSON"
BINARY_CHUNK = b"BIN\0"
UNSIGNED_SHORT = 5123
UNSIGNED_INT = 5125
FLOAT = 5126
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


@dataclass(frozen=True)
class Block:
    data: bytes
    component: int
    kind: str
    count: int
    limits: Mapping[str, Json]


def packed(code: str, rows: Sequence[Sequence[float]] | Sequence[Sequence[int]]) -> bytes:
    return b"".join(struct.pack(f"<{len(row)}{code}", *row) for row in rows)


def limits(points: Sequence[Vector]) -> dict[str, Json]:
    stored = [struct.unpack("<3f", struct.pack("<3f", *point)) for point in points]
    return {
        "min": [float(min(point[axis] for point in stored)) for axis in range(3)],
        "max": [float(max(point[axis] for point in stored)) for axis in range(3)],
    }


def unbound(found: Skeleton) -> list[list[float]]:
    return [
        [1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, -point[0], -point[1], -point[2], 1.0]
        for point in skeleton.rest_positions(found)
    ]


def blocks(mesh: Mesh) -> tuple[Block, ...]:
    points = [vertex.point for vertex in mesh.vertices]
    count = len(points)
    return (
        Block(packed("f", points), FLOAT, "VEC3", count, limits(points)),
        Block(packed("H", [vertex.joints for vertex in mesh.vertices]), UNSIGNED_SHORT, "VEC4", count, {}),
        Block(packed("f", [vertex.weights for vertex in mesh.vertices]), FLOAT, "VEC4", count, {}),
        Block(packed("I", mesh.triangles), UNSIGNED_INT, "SCALAR", 3 * len(mesh.triangles), {}),
    )


def worn(mesh: Mesh, index: int) -> dict[str, Json]:
    return {
        "name": mesh.name,
        "mesh": index,
        "skin": 0,
        "translation": list(mesh.offset),
        "scale": [mesh.scale, mesh.scale, mesh.scale],
    }


def dressed(root: Mapping[str, Json], found: Skeleton, given: Sequence[Mesh]) -> tuple[dict[str, Json], bytes]:
    for mesh in given:
        trouble = shapes.problem(mesh, len(found.bones))
        if trouble is not None:
            raise Rejected(f"メッシュ {mesh.name} が使えない: {trouble}")
    bind = Block(packed("f", unbound(found)), FLOAT, "MAT4", len(found.bones), {})
    laid = [bind, *(block for mesh in given for block in blocks(mesh))]
    starts = [sum(len(block.data) for block in laid[:index]) for index in range(len(laid))]
    data = b"".join(block.data for block in laid)
    first = len(found.bones)
    roots = [index for index, bone in enumerate(found.bones) if bone.parent < 0]
    return {
        **root,
        "scenes": [{"nodes": [*roots, *range(first, first + len(given))]}],
        "nodes": [
            *(node(found.bones, index) for index in range(first)),
            *(worn(mesh, index) for index, mesh in enumerate(given)),
        ],
        "meshes": [
            {
                "name": mesh.name,
                "primitives": [
                    {
                        "attributes": {
                            "POSITION": 1 + index * 4,
                            "JOINTS_0": 2 + index * 4,
                            "WEIGHTS_0": 3 + index * 4,
                        },
                        "indices": 4 + index * 4,
                    }
                ],
            }
            for index, mesh in enumerate(given)
        ],
        "skins": [{"joints": list(range(first)), "inverseBindMatrices": 0}],
        "accessors": [
            {
                "bufferView": index,
                "componentType": block.component,
                "type": block.kind,
                "count": block.count,
                **block.limits,
            }
            for index, block in enumerate(laid)
        ],
        "bufferViews": [
            {"buffer": 0, "byteOffset": starts[index], "byteLength": len(block.data)}
            for index, block in enumerate(laid)
        ],
        "buffers": [{"byteLength": len(data)}],
    }, data


def glb(found: Skeleton, spring: Sequence[SpringJoint], given: Sequence[Mesh] = ()) -> bytes:
    root, data = document(found, spring), b""
    if given:
        root, data = dressed(root, found, given)
    text = jsonvalue.canonical(root).strip().encode("utf-8")
    body = text + b" " * (-len(text) % 4)
    chunks = struct.pack("<I", len(body)) + JSON_CHUNK + body + struct.pack("<I", len(data)) + BINARY_CHUNK + data
    return MAGIC + struct.pack("<II", CONTAINER, 12 + len(chunks)) + chunks
