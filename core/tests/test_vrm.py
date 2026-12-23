import struct
from dataclasses import replace

import pytest
from yurecheck.assets import skeleton, vrm
from yurecheck.assets.skeleton import Skeleton
from yurecheck.ext import jsonvalue
from yurecheck.ext.jsonvalue import Json
from yurecheck.synthetic import chain, humanoid
from yurecheck.trace.manifest import Rejected


def parsed(data: bytes) -> dict[str, Json]:
    return dict(jsonvalue.table(jsonvalue.parse(data[20:-8].decode("utf-8"))) or {})


def test_合成のVRMはGLBの入れ物の決まりどおり_長さと4バイトの揃えが合う() -> None:
    data = humanoid.glb(1.0, 0.5, 0.4)
    assert data[:4] == b"glTF"
    assert struct.unpack("<II", data[4:12]) == (2, len(data))
    assert struct.unpack("<I", data[12:16]) == (len(data) - 28,)
    assert data[16:20] == b"JSON"
    assert len(data) % 4 == 0
    assert humanoid.glb(1.0, 0.5, 0.4) == data


def test_合成のVRMは空のBINを持つ_UniGLTFはBINの無いGLBを読まない() -> None:
    assert humanoid.glb(1.0, 0.5, 0.4)[-8:] == b"\0\0\0\0BIN\0"


def test_合成のVRMの節は骨格の定義と同じ番号と親子と並進を持つ_受け口の骨の順を定義に合わせる() -> None:
    nodes = [jsonvalue.table(item) or {} for item in jsonvalue.sequence(parsed(humanoid.glb(1.0, 0.0, 0.4)), "nodes")]
    assert [found["name"] for found in nodes] == [bone.name for bone in humanoid.BONES]
    assert [found["translation"] for found in nodes] == [[row[3] for row in bone.rest_local] for bone in humanoid.BONES]
    parents = {
        child: index for index, found in enumerate(nodes) for child in jsonvalue.items(found.get("children")) or ()
    }
    assert [parents.get(index, -1) for index in range(len(nodes))] == [bone.parent for bone in humanoid.BONES]
    assert all(found.get("children") != [] for found in nodes)


def test_合成のVRMは仕様の必須の骨と揺れの設定を持つ() -> None:
    root = parsed(humanoid.glb(0.25, 0.5, 0.75))
    extensions = jsonvalue.member(root, "extensions")
    bones = jsonvalue.member(jsonvalue.member(jsonvalue.member(extensions, "VRMC_vrm"), "humanoid"), "humanBones")
    assert set(vrm.REQUIRED) <= set(bones)
    assert bones["rightHand"] == {"node": 14}
    assert jsonvalue.member(extensions, "VRMC_springBone")["springs"] == [
        {
            "name": "chain",
            "joints": [
                {
                    "node": bone,
                    "hitRadius": 0.0,
                    "stiffness": 0.25,
                    "gravityPower": 0.5,
                    "gravityDir": [0.0, -1.0, 0.0],
                    "dragForce": 0.75,
                }
                for bone in (19, 20, 21, 22)
            ],
        }
    ]
    assert root["scene"] == 0
    assert root["scenes"] == [{"nodes": [0]}]
    assert root["extensionsUsed"] == ["VRMC_vrm", "VRMC_springBone"]


def test_合成の人型は左右と上と前の目印と1mの骨と横に伸びる鎖を持つ() -> None:
    rest = skeleton.rest_positions(humanoid.SKELETON)
    hips, left, up, front = (rest[index] for index in humanoid.SKELETON.probe)
    assert (left[0] > hips[0], up[1] > hips[1], front[2] > hips[2]) == (True, True, True)
    assert skeleton.problem(humanoid.SKELETON) is None
    start, end = (rest[index] for index in humanoid.RULER)
    assert skeleton.minus(end, start) == pytest.approx((0.0, 0.0, 1.0), abs=1e-12)
    heights = {round(rest[index][1], 12) for index in humanoid.CHAIN}
    assert heights == {1.7}
    assert [humanoid.BONES[index].parent for index in humanoid.CHAIN] == [2, 19, 20, 21]


def test_必須の骨の無い骨格はVRMにしない_UniVRMが読めない素材を作らない() -> None:
    with pytest.raises(Rejected, match="必須の骨が無い: spine, head"):
        vrm.glb(chain.SKELETON, ())


def test_restに回転のある骨と並びの壊れた骨格はVRMにしない() -> None:
    turned = ((0.0, -1.0, 0.0, 0.0), (1.0, 0.0, 0.0, 0.1), (0.0, 0.0, 1.0, 0.0))
    bones = (humanoid.BONES[0], replace(humanoid.BONES[1], rest_local=turned), *humanoid.BONES[2:])
    with pytest.raises(Rejected, match="骨 spine の rest に回転か拡大がある"):
        vrm.glb(replace(humanoid.SKELETON, bones=bones), ())
    flat = Skeleton("flat", humanoid.BONES, (0, 1, 2, 15))
    with pytest.raises(Rejected, match="骨格の定義が使えない"):
        vrm.glb(flat, ())


def test_親子でつながらない揺れの鎖は拒む_途中を飛ばした鎖を黙って流さない() -> None:
    joints = humanoid.spring(1.0, 0.0, 0.4)
    with pytest.raises(Rejected, match="親子でつながっていない: chain2"):
        vrm.glb(humanoid.SKELETON, (joints[0], *joints[2:]))
