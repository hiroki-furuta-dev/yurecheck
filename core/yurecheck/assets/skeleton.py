import hashlib
from collections.abc import Sequence
from dataclasses import dataclass

from yurecheck.ext import jsonvalue, schema
from yurecheck.ext.jsonvalue import Json
from yurecheck.trace import canonical, manifest
from yurecheck.trace.canonical import Vector
from yurecheck.trace.manifest import Rejected

SCHEMA_ID = "yurecheck.skeleton/1.0.0"
SKELETON_SCHEMA = manifest.SCHEMAS / "asset-1.0.0" / "skeleton.schema.json"
Affine = tuple[tuple[float, ...], ...]


@dataclass(frozen=True)
class Bone:
    name: str
    parent: int
    rest_local: Affine
    humanoid: str | None


@dataclass(frozen=True)
class Skeleton:
    asset_id: str
    bones: tuple[Bone, ...]
    probe: tuple[int, ...]


def compose(outer: Affine, inner: Affine) -> Affine:
    return tuple(
        (
            *(sum(outer[row][k] * inner[k][column] for k in range(3)) for column in range(3)),
            sum(outer[row][k] * inner[k][3] for k in range(3)) + outer[row][3],
        )
        for row in range(3)
    )


def world(parents: Sequence[int], locals_: Sequence[Affine]) -> list[Affine]:
    found: list[Affine] = []
    for parent, local in zip(parents, locals_, strict=True):
        found.append(local if parent < 0 else compose(found[parent], local))
    return found


def positions(affines: Sequence[Affine]) -> list[Vector]:
    return [(affine[0][3], affine[1][3], affine[2][3]) for affine in affines]


def minus(first: Vector, second: Vector) -> Vector:
    return (first[0] - second[0], first[1] - second[1], first[2] - second[2])


def volume(points: Sequence[Vector]) -> float:
    origin, first, second, third = points
    normal = canonical.cross(minus(first, origin), minus(second, origin))
    reach = minus(third, origin)
    return (normal[0] * reach[0] + normal[1] * reach[1] + normal[2] * reach[2]) / 6.0


def rest_positions(skeleton: Skeleton) -> list[Vector]:
    return positions(world([bone.parent for bone in skeleton.bones], [bone.rest_local for bone in skeleton.bones]))


def rest_volume(skeleton: Skeleton) -> float:
    rest = rest_positions(skeleton)
    return volume([rest[index] for index in skeleton.probe])


def as_json(skeleton: Skeleton) -> dict[str, Json]:
    return {
        "schema": SCHEMA_ID,
        "asset_id": skeleton.asset_id,
        "bones": [
            {
                "name": bone.name,
                "parent": bone.parent,
                "humanoid": bone.humanoid,
                "rest_local": [list(row) for row in bone.rest_local],
            }
            for bone in skeleton.bones
        ],
        "probe": list(skeleton.probe),
    }


def text(skeleton: Skeleton) -> str:
    return jsonvalue.canonical(as_json(skeleton))


def sha256(skeleton: Skeleton) -> str:
    return hashlib.sha256(text(skeleton).encode("utf-8")).hexdigest()


def problem(skeleton: Skeleton) -> str | None:
    for index, bone in enumerate(skeleton.bones):
        if bone.parent >= index:
            return f"骨 {index}({bone.name})の親 {bone.parent} が、自分より前に無い。直し方: 親を子より前に並べる"
    if max(skeleton.probe) >= len(skeleton.bones):
        return f"検算の骨の番号 {max(skeleton.probe)} が、骨の数 {len(skeleton.bones)} を超える。直し方: probe に、ある骨の番号を書く"
    if rest_volume(skeleton) == 0.0:
        return "検算の4本の骨が rest で同じ平面にある。直し方: probe に、左右・上下・前後に離れた4本の骨を選ぶ"
    return None


def load(source: str) -> Skeleton:
    try:
        raw = jsonvalue.table(jsonvalue.parse(source))
    except jsonvalue.MalformedJson as error:
        raise Rejected(f"骨格の定義を読めない: {error}") from error
    problems = schema.violations(manifest.load_schema(SKELETON_SCHEMA), raw)
    if raw is None or problems:
        raise Rejected(
            f"骨格の定義がスキーマに合わない: {'; '.join(problems[:3])}。"
            "直し方: schemas/asset-1.0.0/skeleton.schema.json の形に合わせる"
        )
    bones = tuple(
        Bone(
            jsonvalue.text(entry, "name"),
            jsonvalue.integer(entry, "parent"),
            jsonvalue.matrix(entry, "rest_local"),
            humanoid if isinstance(humanoid := entry.get("humanoid"), str) else None,
        )
        for entry in (jsonvalue.table(item) or {} for item in jsonvalue.sequence(raw, "bones"))
    )
    probe = tuple(index for index in jsonvalue.sequence(raw, "probe") if isinstance(index, int))
    found = Skeleton(jsonvalue.text(raw, "asset_id"), bones, probe)
    trouble = problem(found)
    if trouble is not None:
        raise Rejected(f"骨格の定義が使えない: {trouble}")
    return found
