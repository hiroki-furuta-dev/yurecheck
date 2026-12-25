import json
import struct
from dataclasses import replace

import pytest
from yurecheck.assets import mesh, skeleton, vrm
from yurecheck.assets.mesh import Mesh, Vertex
from yurecheck.synthetic import dress, humanoid
from yurecheck.trace.manifest import Rejected

CORNER = Vertex((0.0, 0.0, 0.0), (0, 1, 0, 0), (0.75, 0.25, 0.0, 0.0))
FLAT = Mesh("flat", (CORNER, CORNER, CORNER), ((0, 1, 2),))


def test_使えないメッシュは理由を返す_取り込みで頂点が消える素材を作らない() -> None:
    assert mesh.problem(FLAT, 2) is None
    for broken, wanted in (
        (replace(FLAT, vertices=(CORNER,) * 4), "三角形に使われない頂点か、無い頂点の番号がある"),
        (replace(FLAT, triangles=((0, 1, 3),)), "三角形に使われない頂点か、無い頂点の番号がある"),
        (replace(FLAT, vertices=(CORNER, CORNER, replace(CORNER, joints=(0, 2, 0, 0)))), "骨の番号が 0〜1 の外にある"),
        (replace(FLAT, vertices=(CORNER, CORNER, replace(CORNER, joints=(-1, 0, 0, 0)))), "骨の番号が 0〜1 の外にある"),
        (replace(FLAT, vertices=(CORNER, CORNER, replace(CORNER, weights=(0.5, 0.0, 0.0, 0.0)))), "合計が 1 でない"),
        (replace(FLAT, vertices=(CORNER, CORNER, replace(CORNER, weights=(1.5, -0.5, 0.0, 0.0)))), "重みが負か"),
    ):
        assert wanted in (mesh.problem(broken, 2) or "")


def test_いちばん重い骨だけのメッシュは頂点ごとに1本へ寄せる() -> None:
    found = mesh.strongest(replace(FLAT, vertices=(CORNER, CORNER, replace(CORNER, weights=(0.25, 0.75, 0.0, 0.0)))))
    assert [vertex.joints for vertex in found.vertices] == [(0, 0, 0, 0), (0, 0, 0, 0), (1, 1, 1, 1)]
    assert {vertex.weights for vertex in found.vertices} == {(1.0, 0.0, 0.0, 0.0)}


def test_筒は輪ごとに8点を置き隣の輪と三角形でつなぐ() -> None:
    ring = ((0, 0, 0, 0), (1.0, 0.0, 0.0, 0.0))
    found = mesh.tube("t", [(0.0, 0.0, 0.0), (0.0, 2.0, 0.0)], (0.5, 0.0, 0.25), [ring, ring])
    assert len(found.vertices) == 16
    assert len(found.triangles) == 16
    assert [vertex.point for vertex in found.vertices[:4]] == [
        (-0.5, 0.0, -0.25),
        (0.0, 0.0, -0.25),
        (0.5, 0.0, -0.25),
        (0.5, 0.0, 0.0),
    ]
    assert found.vertices[8].point == (-0.5, 2.0, -0.25)
    assert found.triangles[:2] == ((0, 1, 8), (1, 9, 8))
    assert found.triangles[-2:] == ((7, 0, 15), (0, 8, 15))
    assert mesh.problem(found, 1) is None
    with pytest.raises(ValueError, match="zip"):
        mesh.tube("t", [(0.0, 0.0, 0.0)], (0.5, 0.0, 0.25), [ring, ring])
    with pytest.raises(ValueError, match="zip"):
        mesh.tube("t", [(0.0, 0.0, 0.0)], (0.5, 0.5, 0.25), [ring])


def opened(data: bytes) -> tuple[dict[str, list[dict[str, object]]], bytes]:
    assert struct.unpack("<I", data[8:12]) == (len(data),)
    (size,) = struct.unpack("<I", data[12:16])
    (tail,) = struct.unpack("<I", data[20 + size : 24 + size])
    assert data[24 + size : 28 + size] == b"BIN\0"
    assert len(data) == 28 + size + tail
    return json.loads(data[20 : 20 + size]), data[28 + size :]


def cells(root: dict[str, list[dict[str, object]]], binary: bytes, index: int) -> list[tuple[float, ...]]:
    accessor, view = root["accessors"][index], root["bufferViews"][index]
    width = {"SCALAR": 1, "VEC3": 3, "VEC4": 4, "MAT4": 16}[str(accessor["type"])]
    code = {5123: "H", 5125: "I", 5126: "f"}[int(str(accessor["componentType"]))]
    start, size = int(str(view["byteOffset"])), int(str(view["byteLength"]))
    assert start % 4 == 0
    assert view["buffer"] == 0
    found = list(struct.iter_unpack(f"<{width}{code}", binary[start : start + size]))
    assert len(found) == accessor["count"]
    return found


def test_着せたVRMから読み戻した頂点と骨と重みと三角形は元のメッシュと同じ() -> None:
    root, binary = opened(dress.glb(1.0, 0.5, 0.4))
    bones = len(humanoid.BONES)
    assert root["buffers"] == [{"byteLength": len(binary)}]
    for index, found in enumerate(dress.meshes()):
        first = 1 + 4 * index
        assert root["meshes"][index] == {
            "name": found.name,
            "primitives": [
                {
                    "attributes": {"POSITION": first, "JOINTS_0": first + 1, "WEIGHTS_0": first + 2},
                    "indices": first + 3,
                }
            ],
        }
        points = cells(root, binary, first)
        assert points == [struct.unpack("<3f", struct.pack("<3f", *vertex.point)) for vertex in found.vertices]
        assert cells(root, binary, first + 1) == [vertex.joints for vertex in found.vertices]
        assert cells(root, binary, first + 2) == [vertex.weights for vertex in found.vertices]
        corners = [corner for triangle in found.triangles for corner in triangle]
        assert [corner for (corner,) in cells(root, binary, first + 3)] == corners
        assert root["accessors"][first]["min"] == [min(point[axis] for point in points) for axis in range(3)]
        assert root["accessors"][first]["max"] == [max(point[axis] for point in points) for axis in range(3)]
        assert root["nodes"][bones + index] == {
            "name": found.name,
            "mesh": index,
            "skin": 0,
            "translation": list(found.offset),
            "scale": [found.scale] * 3,
        }
    assert root["scenes"] == [{"nodes": [0, bones, bones + 1]}]


def test_体のメッシュの節だけに拡大とずらしを付ける_受け口が節の拡大を二重に掛ければ変形の試験で分かる() -> None:
    assert (dress.BODY.offset, dress.BODY.scale) == ((0.5, 0.25, -0.125), 2.0)
    assert (dress.SPRING.offset, dress.SPRING.scale) == ((0.0, 0.0, 0.0), 1.0)
    assert mesh.strongest(dress.BODY).scale == 2.0


def test_着せたVRMの骨の逆行列はrestの位置を原点へ戻す() -> None:
    root, binary = opened(dress.glb(1.0, 0.5, 0.4))
    assert root["skins"] == [{"joints": list(range(len(humanoid.BONES))), "inverseBindMatrices": 0}]
    for matrix, point in zip(cells(root, binary, 0), skeleton.rest_positions(humanoid.SKELETON), strict=True):
        assert matrix[:12] == (1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0)
        assert matrix[12:] == (*struct.unpack("<3f", struct.pack("<3f", *(-axis for axis in point))), 1.0)


def test_着せるメッシュは素材にする前に確かめ無ければ骨だけの素材と同じバイト列() -> None:
    spring = humanoid.spring(1.0, 0.5, 0.4)
    with pytest.raises(Rejected, match="メッシュ flat が使えない: 三角形に"):
        vrm.glb(humanoid.SKELETON, spring, (replace(FLAT, triangles=()),))
    assert vrm.glb(humanoid.SKELETON, spring, ()) == humanoid.glb(1.0, 0.5, 0.4)


def test_合成の服は骨の境で重みを混ぜ4本の骨に付く頂点を持つ() -> None:
    for found in dress.meshes():
        assert mesh.problem(found, len(humanoid.BONES)) is None
        assert any(min(vertex.weights) > 0.0 for vertex in found.vertices)
    rest = skeleton.rest_positions(humanoid.SKELETON)
    assert dress.SPRING.vertices[0].point[2] == rest[humanoid.CHAIN[0]][2]
    assert dress.SPRING.vertices[-1].point[2] == rest[humanoid.CHAIN[-1]][2]
    widths = [vertex.point[0] for vertex in dress.BODY.vertices]
    assert (min(widths), max(widths)) == (-0.09375, 0.15625)
