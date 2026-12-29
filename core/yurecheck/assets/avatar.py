import itertools
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from yurecheck.assets import gltf, tie
from yurecheck.assets.gltf import File
from yurecheck.assets.skeleton import Affine
from yurecheck.assets.tie import Tie
from yurecheck.ext import arrays, jsonvalue
from yurecheck.ext.arrays import Floats, Skin, Values
from yurecheck.ext.jsonvalue import Json
from yurecheck.ruler import bone
from yurecheck.ruler.bone import Capsule, Chain, Joint, Rigid, Sphere
from yurecheck.trace.canonical import Vector
from yurecheck.trace.manifest import Rejected

SCALE_SLACK = 0.002
SUM_SLACK = 1e-4
TRIANGLES = 4
SPRING = "VRMC_springBone"
MORE_WEIGHTS = "JOINTS_1"
NOTHING: Mapping[str, Json] = {}


@dataclass(frozen=True)
class Node:
    name: str
    parent: int
    rest: Rigid
    tie: Tie | None = None


@dataclass(frozen=True)
class Hit:
    bone: int
    shape: Sphere | Capsule


@dataclass(frozen=True)
class Strand:
    name: str
    center: int | None
    bones: tuple[int, ...]
    chain: Chain
    hits: tuple[Hit, ...]


@dataclass(frozen=True)
class Worn:
    mesh: str
    material: str
    points: Values
    joints: Values
    weights: Values
    triangles: Values
    bones: tuple[int, ...]
    binds: tuple[Affine, ...]


@dataclass(frozen=True)
class Fit:
    bones: tuple[int, ...]
    owners: Values
    binds: Values
    skin: Skin


@dataclass(frozen=True)
class Avatar:
    nodes: tuple[Node, ...]
    strands: tuple[Strand, ...]
    worn: tuple[Worn, ...]
    humanoid: Mapping[str, int] = field(default_factory=dict[str, int])


def three(found: Mapping[str, Json], key: str, default: Vector = (0.0, 0.0, 0.0)) -> Vector:
    x, y, z = jsonvalue.vector(found, key, default)
    return (x, y, z)


def title(found: Mapping[str, Json], fallback: str) -> str:
    return jsonvalue.text(found, "name") if "name" in found else fallback


def rest(found: Mapping[str, Json], name: str) -> Rigid:
    scale = three(found, "scale", (1.0, 1.0, 1.0))
    unused = "skin" in found and "children" not in found
    if not unused and ("matrix" in found or max(abs(value - 1.0) for value in scale) > SCALE_SLACK):
        raise Rejected(f"節 {name} に拡大か行列がある。直し方: 拡大を 1 に直し、位置と回転で書き出す")
    x, y, z, w = jsonvalue.vector(found, "rotation", (0.0, 0.0, 0.0, 1.0))
    length = math.hypot(x, y, z, w)
    if length == 0.0:
        raise Rejected(f"節 {name} の回転の長さが 0。直し方: 回転なしは (0, 0, 0, 1) と書く")
    return Rigid(three(found, "translation"), (x / length, y / length, z / length, w / length))


def nodes(file: File) -> tuple[Node, ...]:
    listed = jsonvalue.tables(file.root, "nodes")
    parents = {
        child: index
        for index, found in enumerate(listed)
        for child in (jsonvalue.sequence(found, "children") if "children" in found else ())
    }
    kept: list[Node] = []
    for index, found in enumerate(listed):
        name, parent = title(found, f"node{index}"), parents.get(index, -1)
        if parent >= index:
            raise Rejected(f"節 {name} の親が、自分より後に並んでいる。直し方: 親を子より前に並べて書き出す")
        kept.append(Node(name, parent, rest(found, name), tie.read(found, len(listed))))
    return tuple(kept)


def hit(found: Mapping[str, Json]) -> Hit:
    shape, node = jsonvalue.member(found, "shape"), jsonvalue.integer(found, "node")
    if "sphere" in shape:
        ball = jsonvalue.member(shape, "sphere")
        return Hit(node, Sphere(three(ball, "offset"), jsonvalue.number(ball, "radius", 0.0)))
    if "capsule" not in shape:
        raise Rejected("球とカプセルのどちらでもない当たり判定がある。直し方: VRM 1.0 の球かカプセルに直す")
    pill = jsonvalue.member(shape, "capsule")
    return Hit(node, Capsule(three(pill, "offset"), three(pill, "tail"), jsonvalue.number(pill, "radius", 0.0)))


def joint(found: Mapping[str, Json], pose: Rigid) -> Joint:
    return Joint(
        pose.position,
        pose.rotation,
        jsonvalue.number(found, "hitRadius", 0.0),
        jsonvalue.number(found, "stiffness", 1.0),
        jsonvalue.number(found, "gravityPower", 0.0),
        three(found, "gravityDir", (0.0, -1.0, 0.0)),
        jsonvalue.number(found, "dragForce", 0.5),
    )


def whole(found: Mapping[str, Json], key: str) -> tuple[int, ...]:
    listed = jsonvalue.sequence(found, key) if key in found else ()
    return tuple(jsonvalue.integer({key: item}, key) for item in listed)


def strand(root: Mapping[str, Json], found: Mapping[str, Json], given: Sequence[Node], number: int) -> Strand:
    name, listed = title(found, f"spring{number}"), jsonvalue.tables(found, "joints")
    bones = tuple(jsonvalue.integer(row, "node") for row in listed)
    if not bones or not all(0 <= index < len(given) for index in bones):
        raise Rejected(f"揺れの鎖 {name} に骨が無いか、無い骨の番号がある。直し方: ある骨の番号を、根元から先へ書く")
    if any(given[after].parent != before for before, after in itertools.pairwise(bones)):
        raise Rejected(f"揺れの鎖 {name} が親子でつながっていない。直し方: 途中の骨を飛ばさず、根元から先へ並べる")
    groups = [gltf.entry(root, "colliderGroups", index) for index in whole(found, "colliderGroups")]
    hits = [hit(gltf.entry(root, "colliders", index)) for group in groups for index in whole(group, "colliders")]
    center = jsonvalue.integer(found, "center") if found.get("center") is not None else None
    if any(not 0 <= index < len(given) for index in (*(entry.bone for entry in hits), center or 0)):
        raise Rejected(f"揺れの鎖 {name} の中心か当たり判定が、無い節を指す。直し方: ある節の番号を書く")
    chain = Chain(tuple(joint(row, given[jsonvalue.integer(row, "node")].rest) for row in listed))
    return Strand(name, center, bones, chain, tuple(hits))


def binds(file: File, skin: Mapping[str, Json], count: int) -> tuple[Affine, ...]:
    if "inverseBindMatrices" not in skin:
        return (((1.0, 0.0, 0.0, 0.0), (0.0, 1.0, 0.0, 0.0), (0.0, 0.0, 1.0, 0.0)),) * count
    cells = arrays.numbers(gltf.values(file, jsonvalue.integer(skin, "inverseBindMatrices")))
    found = [tuple(itertools.batched(part, 4)) for part in itertools.batched(cells, 16)]
    if len(found) != count:
        raise Rejected("骨の数と、骨ごとの行列の数が違う。直し方: 書き出し直したファイルを渡す")
    return tuple(tuple(tuple(column[row] for column in columns) for row in range(3)) for columns in found)


def piece(file: File, found: Mapping[str, Json], mesh: str, skin: Mapping[str, Json], limit: int) -> Worn:
    attributes = jsonvalue.member(found, "attributes")
    if jsonvalue.number(found, "mode", TRIANGLES) != TRIANGLES or MORE_WEIGHTS in attributes:
        raise Rejected(f"メッシュ {mesh} が三角形の並びでないか、1頂点の骨が4本を超える。直し方: 三角形と4本までに直す")
    points, joints, weights = (
        gltf.values(file, jsonvalue.integer(attributes, name)) for name in ("POSITION", "JOINTS_0", "WEIGHTS_0")
    )
    corners = arrays.numbers(gltf.values(file, jsonvalue.integer(found, "indices")))
    bones, count = whole(skin, "joints"), arrays.shape(points)[0]
    sums = arrays.numbers(arrays.totals(weights))
    if (
        len(corners) % 3
        or max(corners) >= count
        or {arrays.shape(joints), arrays.shape(weights)} != {(count, 4)}
        or max(arrays.numbers(joints)) >= len(bones)
        or any(not 0 <= index < limit for index in bones)
        or max(abs(total - 1.0) for total in sums) > SUM_SLACK
    ):
        raise Rejected(f"メッシュ {mesh} の頂点・骨の番号・重みが合わない。直し方: 書き出し直したファイルを渡す")
    material = (
        gltf.entry(file.root, "materials", jsonvalue.integer(found, "material")) if "material" in found else NOTHING
    )
    triangles = arrays.of(arrays.triples(gltf.values(file, jsonvalue.integer(found, "indices"))), "<i8")
    return Worn(mesh, title(material, ""), points, joints, weights, triangles, bones, binds(file, skin, len(bones)))


def worn(file: File, limit: int) -> tuple[Worn, ...]:
    kept: list[Worn] = []
    for found in jsonvalue.tables(file.root, "nodes"):
        if "mesh" not in found:
            continue
        mesh = gltf.entry(file.root, "meshes", jsonvalue.integer(found, "mesh"))
        name = title(mesh, "mesh")
        if "skin" not in found:
            raise Rejected(f"メッシュ {name} が骨に付いていない。直し方: 全部のメッシュに骨と重みを付けて書き出す")
        skin = gltf.entry(file.root, "skins", jsonvalue.integer(found, "skin"))
        kept.extend(piece(file, part, name, skin, limit) for part in jsonvalue.tables(mesh, "primitives"))
    return tuple(kept)


def humanoid(root: Mapping[str, Json], limit: int) -> dict[str, int]:
    if "humanoid" not in root:
        return {}
    listed = jsonvalue.member(jsonvalue.member(root, "humanoid"), "humanBones")
    found = {name: jsonvalue.integer(jsonvalue.member(listed, name), "node") for name in listed}
    for name, index in found.items():
        if not 0 <= index < limit:
            raise Rejected(f"人型の骨 {name} が、無い節 {index} を指す。直し方: ある節の番号を書く")
    return found


def load(data: bytes) -> Avatar:
    file = gltf.opened(data)
    try:
        extensions = jsonvalue.member(file.root, "extensions") if "extensions" in file.root else NOTHING
        if "VRMC_vrm" not in extensions:
            raise Rejected("VRM 1.0 のファイルでない。直し方: VRM 1.0 の形で書き出したファイルを渡す(0.x は扱わない)")
        given = nodes(file)
        root = jsonvalue.member(extensions, SPRING) if SPRING in extensions else NOTHING
        springs = jsonvalue.tables(root, "springs")
        strands = tuple(strand(root, found, given, number) for number, found in enumerate(springs))
        bones = humanoid(jsonvalue.member(extensions, "VRMC_vrm"), len(given))
        return Avatar(given, strands, worn(file, len(given)), bones)
    except jsonvalue.MalformedJson as error:
        raise Rejected(f"VRM の中身を読めない: {error}") from error


def settled(found: Avatar, locals_: Sequence[Rigid]) -> tuple[Rigid, ...]:
    return tie.settled(
        [node.parent for node in found.nodes],
        [node.rest for node in found.nodes],
        [node.tie for node in found.nodes],
        locals_,
    )


def world(found: Avatar, locals_: Sequence[Rigid]) -> tuple[Rigid, ...]:
    placed: list[Rigid] = []
    for node, own in zip(found.nodes, locals_, strict=True):
        placed.append(own if node.parent < 0 else bone.under(placed[node.parent], own))
    return tuple(placed)


def fitted(found: Sequence[Worn]) -> Fit:
    used = [index for piece in found for index in piece.bones]
    bones = tuple(dict.fromkeys(used))
    numbers = {index: number for number, index in enumerate(bones)}
    starts = itertools.accumulate((len(piece.bones) for piece in found[:-1]), initial=0)
    joints = [arrays.shifted(piece.joints, start) for piece, start in zip(found, starts, strict=True)]
    return Fit(
        bones,
        arrays.of([float(numbers[index]) for index in used], "<i8"),
        arrays.of([[list(row) for row in bind] for piece in found for bind in piece.binds], "<f8"),
        arrays.skin(
            arrays.join([piece.points for piece in found]),
            arrays.join(joints),
            arrays.join([piece.weights for piece in found]),
        ),
    )


def wrapped(fit: Fit, placed: Sequence[Rigid]) -> Floats:
    moves = arrays.of([[list(row) for row in bone.affine(placed[index])] for index in fit.bones], "<f8")
    return arrays.wrapped(fit.skin, arrays.composed(arrays.picked(moves, fit.owners), fit.binds))


def dressed(found: Worn, placed: Sequence[Rigid]) -> Floats:
    return wrapped(fitted([found]), placed)
