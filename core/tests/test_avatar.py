import json
import math
import struct
from collections.abc import Mapping, Sequence

import pytest
from yurecheck.assets import avatar, gltf
from yurecheck.assets.avatar import Hit
from yurecheck.engine import suite
from yurecheck.ext import arrays
from yurecheck.ext.jsonvalue import Json
from yurecheck.judge import deform
from yurecheck.ruler import bone
from yurecheck.ruler.bone import Capsule, Rigid, Sphere
from yurecheck.ruler.rot import IDENTITY
from yurecheck.synthetic import dress, humanoid
from yurecheck.trace.manifest import Rejected

type Path = tuple[str | int, ...]

DATA = dress.glb(0.25, 0.5, 0.75)
HALF = math.sqrt(0.5)
BONES = len(humanoid.BONES)


def put(tree: Json, value: Json, path: Path) -> Json:
    if not path:
        return value
    step, rest = path[0], path[1:]
    if isinstance(tree, Sequence) and not isinstance(tree, str):
        return [put(item, value, rest) if index == step else item for index, item in enumerate(tree)]
    kept = dict(tree) if isinstance(tree, Mapping) else {}
    if value is None and not rest:
        return {key: item for key, item in kept.items() if key != step}
    return {**kept, str(step): put(kept.get(str(step)), value, rest)}


def edited(*changes: tuple[Json, Path]) -> bytes:
    file = gltf.opened(DATA)
    root: Json = file.root
    for value, path in changes:
        root = put(root, value, path)
    text = json.dumps(root).encode("utf-8")
    parts = ((b"JSON", text + b" " * (-len(text) % 4)), (b"BIN\0", file.binary))
    body = b"".join(struct.pack("<I", len(data)) + kind + data for kind, data in parts)
    return b"glTF" + struct.pack("<II", 2, 12 + len(body)) + body


SPRING = ("extensions", "VRMC_springBone")
JOINT = (*SPRING, "springs", 0, "joints", 1)


def test_書き出した合成のVRMを読むと元の骨と揺れとメッシュに戻る() -> None:
    found = avatar.load(DATA)
    assert [(node.name, node.parent) for node in found.nodes[: len(humanoid.BONES)]] == [
        (entry.name, entry.parent) for entry in humanoid.BONES
    ]
    assert [node.rest for node in found.nodes[: len(humanoid.BONES)]] == [
        Rigid(suite.offset(index), IDENTITY) for index in range(len(humanoid.BONES))
    ]
    (strand,) = found.strands
    assert (strand.name, strand.center, strand.bones, strand.hits) == ("chain", None, humanoid.CHAIN, ())
    assert strand.chain.joints == tuple(entry.joint for entry in suite.chain(suite.Spring(0.25, 0.5, 0.75)))
    for worn, mesh in zip(found.worn, dress.meshes(), strict=True):
        assert (worn.mesh, worn.material) == (mesh.name, "")
        assert arrays.numbers(worn.points) == pytest.approx([v for vertex in mesh.vertices for v in vertex.point])
        assert arrays.numbers(worn.triangles) == tuple(float(c) for triangle in mesh.triangles for c in triangle)
        assert worn.bones == tuple(range(len(humanoid.BONES)))


def test_名前と揺れの値を省いたファイルは仕様の既定値で読む() -> None:
    joints: Json = [{"node": index} for index in humanoid.CHAIN]
    found = avatar.load(edited(([{"joints": joints}], (*SPRING, "springs")), (None, ("nodes", 1, "name"))))
    (strand,) = found.strands
    assert strand.name == "spring0"
    first = strand.chain.joints[0]
    assert (first.hit_radius, first.stiffness, first.gravity_power, first.drag_force) == (0.0, 1.0, 0.0, 0.5)
    assert first.gravity_dir == (0.0, -1.0, 0.0)
    assert found.nodes[1].name == "node1"


HUMANS = ("extensions", "VRMC_vrm", "humanoid")


def test_人型の骨は節の名前でなくファイルの対応表から読む() -> None:
    found = avatar.load(edited(("head 1", ("nodes", 2, "name")), ("head", ("nodes", 19, "name"))))
    assert found.humanoid == {
        entry.humanoid: index for index, entry in enumerate(humanoid.BONES) if entry.humanoid is not None
    }
    assert found.nodes[found.humanoid["head"]].name == "head 1"


def test_人型の対応表が無いファイルも読む_対応は空() -> None:
    assert avatar.load(edited((None, HUMANS))).humanoid == {}


def test_人型の骨は最後の節まで指せる_節の数と同じ番号は拒む() -> None:
    count = len(avatar.load(DATA).nodes)
    last = avatar.load(edited((count - 1, (*HUMANS, "humanBones", "head", "node"))))
    assert last.humanoid["head"] == count - 1
    for index in (count, -1):
        with pytest.raises(Rejected, match=rf"人型の骨 head が、無い節 {index} を指す。直し方: "):
            avatar.load(edited((index, (*HUMANS, "humanBones", "head", "node"))))


def test_揺れの設定の無いVRMも読む() -> None:
    found = avatar.load(edited((None, SPRING)))
    assert (found.strands, len(found.worn)) == ((), 2)


def test_当たり判定は組の順に集めて球とカプセルに分ける_中心も読む() -> None:
    ball: Json = {"node": 1, "shape": {"sphere": {"offset": [0.1, 0.2, 0.3], "radius": 0.4}}}
    pill: Json = {"node": 2, "shape": {"capsule": {"offset": [1, 0, 0], "radius": 0.5, "tail": [0, 1, 0]}}}
    found = avatar.load(
        edited(
            ([ball, pill], (*SPRING, "colliders")),
            ([{"colliders": [0]}, {"colliders": [1, 0]}], (*SPRING, "colliderGroups")),
            ([1, 0], (*SPRING, "springs", 0, "colliderGroups")),
            (3, (*SPRING, "springs", 0, "center")),
        )
    )
    sphere = Hit(1, Sphere((0.1, 0.2, 0.3), 0.4))
    capsule = Hit(2, Capsule((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), 0.5))
    assert found.strands[0].hits == (capsule, sphere, sphere)
    assert found.strands[0].center == 3


def test_節の回転は長さ1に直して関節にも渡す() -> None:
    turned = edited(([0.0, 2.0, 0.0, 2.0], ("nodes", humanoid.CHAIN[1], "rotation")))
    found = avatar.load(turned)
    assert found.nodes[humanoid.CHAIN[1]].rest.rotation == pytest.approx((0.0, HALF, 0.0, HALF))
    assert found.strands[0].chain.joints[1].rotation == found.nodes[humanoid.CHAIN[1]].rest.rotation


def test_世界の姿勢は親の回転で子を運ぶ() -> None:
    found = avatar.load(DATA)
    locals_ = [node.rest for node in found.nodes]
    locals_[0] = Rigid((1.0, 2.0, 3.0), (0.0, HALF, 0.0, HALF))
    placed = avatar.world(found, locals_)
    assert placed[17].position == pytest.approx((1.1, 2.0, 3.0))
    assert placed[17].rotation == pytest.approx((0.0, HALF, 0.0, HALF))
    assert placed[BONES] == found.nodes[BONES].rest


def test_拘束の付いた節は元の節に合わせて回る_ほかの節は渡したまま() -> None:
    node, source = 14, 11
    constraint: Json = {"rotation": {"source": source}}
    found = avatar.load(edited(({"constraint": constraint}, ("nodes", node, "extensions", "VRMC_node_constraint"))))
    locals_ = [entry.rest for entry in found.nodes]
    locals_[source] = Rigid(locals_[source].position, (0.6, 0.0, 0.0, 0.8))
    solved = avatar.settled(found, locals_)
    assert solved[node].position == found.nodes[node].rest.position
    assert solved[node].rotation == pytest.approx((0.6, 0.0, 0.0, 0.8))
    assert [entry for index, entry in enumerate(solved) if index != node] == [
        entry for index, entry in enumerate(locals_) if index != node
    ]


def test_節の数と違う姿勢からは世界の姿勢を作らない() -> None:
    found = avatar.load(DATA)
    with pytest.raises(ValueError, match="zip"):
        avatar.world(found, [node.rest for node in found.nodes[:-1]])


def test_頂点は骨ごとの行列を使って動かす_元の姿勢と作った時の姿勢が違っても合う() -> None:
    found = avatar.load(DATA)
    locals_ = [node.rest for node in found.nodes]
    locals_[1] = Rigid(locals_[1].position, (0.6, 0.0, 0.0, 0.8))
    placed = avatar.world(found, locals_)
    for worn, mesh in zip(found.worn, dress.meshes(), strict=True):
        wanted = deform.skinned(mesh, humanoid.SKELETON, placed[:BONES])
        assert max(arrays.apart(avatar.dressed(worn, placed), wanted)) < 1e-6


def test_行列の回転と並進を縦の並びで読む_横に読むと頂点がずれる() -> None:
    file = gltf.opened(DATA)
    matrix = struct.pack("<16f", 0, 1, 0, 0, -1, 0, 0, 0, 0, 0, 1, 0, 5, 6, 7, 1)
    binds = avatar.binds(
        gltf.File({**file.root, "accessors": [ONE], "bufferViews": [{}]}, matrix), {"inverseBindMatrices": 0}, 1
    )
    assert binds == (((0.0, -1.0, 0.0, 5.0), (1.0, 0.0, 0.0, 6.0), (0.0, 0.0, 1.0, 7.0)),)
    moved = arrays.composed(
        arrays.of([[list(row) for row in bone.affine(Rigid((1.0, 2.0, 3.0), (0.0, 0.0, HALF, HALF)))]], "<f8"),
        arrays.of([[list(row) for row in binds[0]]], "<f8"),
    )
    assert arrays.numbers(moved) == pytest.approx((-1, 0, 0, -5, 0, -1, 0, 7, 0, 0, 1, 10), abs=1e-12)


ONE: Json = {"bufferView": 0, "componentType": 5126, "type": "MAT4", "count": 1}


def test_行列を省いた骨は動かさない行列として読む() -> None:
    found = avatar.load(edited((None, ("skins", 0, "inverseBindMatrices"))))
    assert found.worn[0].binds == (bone.affine(bone.WORLD),) * BONES


def test_材質の名前を部品ごとに持つ_髪と肌を分けるため() -> None:
    found = avatar.load(edited(([{"name": "hair"}], ("materials",)), (0, ("meshes", 1, "primitives", 0, "material"))))
    assert [worn.material for worn in found.worn] == ["", "hair"]


@pytest.mark.parametrize(
    ("value", "path", "why"),
    [
        (None, ("extensions", "VRMC_vrm"), "VRM 1.0 のファイルでない"),
        (None, ("extensions",), "VRM 1.0 のファイルでない"),
        ([1.0, 1.0, 1.003], ("nodes", 4, "scale"), "節 left_lower_leg に拡大か行列がある"),
        ([1.0] * 16, ("nodes", 4, "matrix"), "拡大か行列がある"),
        ([0.0] * 4, ("nodes", 4, "rotation"), "回転の長さが 0"),
        ([0.0] * 3, ("nodes", 4, "rotation"), "rotation が 4 個の数でない"),
        ([0.0, "x", 0.0], ("nodes", 4, "translation"), "translation が 3 個の数でない"),
        ([True, 0.0, 0.0], ("nodes", 4, "translation"), "translation が 3 個の数でない"),
        ([], ("nodes", BONES, "children"), "節 mesh_body に拡大か行列がある"),
        ([0], ("nodes", 4, "children"), "節 hips の親が、自分より後に並んでいる"),
        ([1], ("nodes",), "nodes に表でない要素がある"),
        ([], (*SPRING, "springs", 0, "joints"), "骨が無いか、無い骨の番号"),
        (99, (*JOINT, "node"), "骨が無いか、無い骨の番号"),
        (-1, (*JOINT, "node"), "骨が無いか、無い骨の番号"),
        (5, (*JOINT, "node"), "親子でつながっていない"),
        ("x", (*JOINT, "stiffness"), "stiffness が 1 個の数でない"),
        (99, (*SPRING, "springs", 0, "center"), "無い節を指す"),
        ([0], (*SPRING, "springs", 0, "colliderGroups"), "colliderGroups"),
        (None, ("nodes", BONES + 1, "skin"), "メッシュ mesh_spring が骨に付いていない"),
        (0, ("meshes", 0, "primitives", 0, "mode"), "三角形の並びでない"),
        (2, ("meshes", 0, "primitives", 0, "attributes", "JOINTS_1"), "4本を超える"),
        ([0, 1], ("skins", 0, "joints"), "頂点・骨の番号・重みが合わない"),
        ([*range(BONES - 1), 99], ("skins", 0, "joints"), "頂点・骨の番号・重みが合わない"),
        (1, ("meshes", 0, "primitives", 0, "attributes", "WEIGHTS_0"), "頂点・骨の番号・重みが合わない"),
        (6, ("meshes", 0, "primitives", 0, "attributes", "WEIGHTS_0"), "頂点・骨の番号・重みが合わない"),
        (4, ("meshes", 1, "primitives", 0, "indices"), "頂点・骨の番号・重みが合わない"),
        (4, ("accessors", 4, "count"), "頂点・骨の番号・重みが合わない"),
        (BONES - 1, ("accessors", 0, "count"), "行列の数が違う"),
    ],
)
def test_扱えないVRMは直し方を付けて拒む_誤った形で測らない(value: Json, path: Path, why: str) -> None:
    with pytest.raises(Rejected, match=rf"(?:{why}).*直し方: "):
        avatar.load(edited((value, path)))


@pytest.mark.parametrize(
    ("node", "shape", "why"), [(1, {}, "球とカプセルのどちらでもない"), (99, {"sphere": {}}, "無い節を指す")]
)
def test_扱えない当たり判定は拒む(node: int, shape: Json, why: str) -> None:
    changes = (
        ([{"node": node, "shape": shape}], (*SPRING, "colliders")),
        ([{"colliders": [0]}], (*SPRING, "colliderGroups")),
        ([0], (*SPRING, "springs", 0, "colliderGroups")),
    )
    with pytest.raises(Rejected, match=rf"{why}.*直し方: "):
        avatar.load(edited(*changes))


def test_ごく小さい拡大のずれは受け付ける_書き出しの丸めで拒まない() -> None:
    found = avatar.load(edited(([1.0015, 1.0, 0.9985], ("nodes", 4, "scale"))))
    assert found.nodes[4].rest == avatar.load(DATA).nodes[4].rest
