import hashlib

import numpy as np
import pytest
from yurecheck.assets import skeleton
from yurecheck.ext import arrays
from yurecheck.synthetic import chain, header, scene


def test_合成の一次姿勢は根が左右に1Hzで5cm揺れる_手で計算できる動きにする() -> None:
    rest = [bone.rest_local for bone in chain.SKELETON.bones]
    assert scene.pose(0.0) == rest
    assert scene.pose(0.25)[0][0] == pytest.approx((1.0, 0.0, 0.0, 0.05))
    assert scene.pose(0.75)[0][0] == pytest.approx((1.0, 0.0, 0.0, -0.05))
    assert scene.pose(0.25)[0][1:] == rest[0][1:]
    assert scene.pose(0.25)[1:] == rest[1:]


def test_合成の骨の世界の位置は親の変換を重ねて出す_目印は根に付き鎖は根から下がる() -> None:
    found = scene.world(scene.pose(0.25))
    assert found == [
        pytest.approx([0.05, 1.0, 0.0]),
        pytest.approx([0.25, 1.0, 0.0]),
        pytest.approx([0.05, 1.3, 0.0]),
        pytest.approx([0.05, 1.0, 0.1]),
        pytest.approx([0.05, 0.9, 0.0]),
        pytest.approx([0.05, 0.8, 0.0]),
        pytest.approx([0.05, 0.7, 0.0]),
    ]
    assert scene.nested([chain.at(1.0, 2.0, 3.0)]) == [
        [[1.0, 0.0, 0.0, 1.0], [0.0, 1.0, 0.0, 2.0], [0.0, 0.0, 1.0, 3.0]]
    ]


def test_合成の骨格の目印は左がX上がY前がZの側にある_向きの取り違えを体積の符号で見つける() -> None:
    rest = skeleton.rest_positions(chain.SKELETON)
    root, left, up, front = (rest[index] for index in chain.SKELETON.probe)
    assert skeleton.minus(left, root) == pytest.approx((0.2, 0.0, 0.0))
    assert skeleton.minus(up, root) == pytest.approx((0.0, 0.3, 0.0))
    assert skeleton.minus(front, root) == pytest.approx((0.0, 0.0, 0.1))
    assert skeleton.rest_volume(chain.SKELETON) == pytest.approx(0.001)
    assert chain.PARENTS == (-1, 0, 0, 0, 0, 4, 5)
    assert skeleton.problem(chain.SKELETON) is None


def test_合成の記録は決まった型と形の配列を持つ() -> None:
    found = scene.recording("unreal", 30, 120)
    assert found.header == header.header("unreal", 30, 120)
    assert {name: (str(values.dtype), arrays.shape(values)) for name, values in found.arrays.items()} == {
        "dt": ("float64", (30,)),
        "frame_tags": ("uint8", (30,)),
        "bones/primary": ("float64", (30, 7, 3, 4)),
        "bones/final": ("float64", (30, 7, 3, 4)),
        "bones/pos": ("float32", (30, 7, 3)),
        "bones/rot": ("float32", (30, 7, 4)),
    }
    assert found.arrays["dt"].tobytes() == np.full(30, 1.0 / 120.0).tobytes()
    assert found.arrays["bones/pos"][0:1].tobytes() == np.array(scene.world(scene.pose(0.0)), dtype="<f4").tobytes()
    assert (
        found.arrays["bones/pos"][29:30].tobytes() == np.array(scene.world(scene.pose(29 / 120)), dtype="<f4").tobytes()
    )
    assert found.arrays["bones/primary"][15:16].tobytes() == np.array(scene.pose(15 / 120)).tobytes()
    assert found.arrays["bones/final"].tobytes() == found.arrays["bones/primary"].tobytes()
    assert found.arrays["bones/rot"].tobytes() == np.array([[[0, 0, 0, 1]] * 7] * 30, dtype="<f4").tobytes()
    assert found.arrays["frame_tags"].tobytes() == bytes(30)
    assert [row["tick"] for row in found.ticks] == list(range(30))
    assert found.ticks[7] == {
        **scene.TICK,
        "tick": 7,
        "primary_sample": 7,
        "primary_sha256": hashlib.sha256(found.arrays["bones/primary"][7:8].tobytes()).hexdigest(),
        "outer_dt": 1.0 / 120.0,
        "inner_dts": [1.0 / 120.0],
        "solver_update": 7,
    }
    assert found.ticks[7]["primary_sha256"] != found.ticks[8]["primary_sha256"]
    assert list(found.events) == []
    sway = scene.pose(29 / 120)[0][0][3]
    assert found.summary == {
        "frames": 30,
        "bones": 7,
        "first_tick": 0,
        "last_tick": 29,
        "nonfinite": 0,
        "position_min": [0.0, float(np.float32(1.0 - 0.1 - 0.1 - 0.1)), 0.0],
        "position_max": [float(np.float32(0.2 + sway)), float(np.float32(1.3)), float(np.float32(0.1))],
    }
