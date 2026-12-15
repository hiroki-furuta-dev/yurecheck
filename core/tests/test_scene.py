import hashlib

import numpy as np
import pytest
from yurecheck.ext import arrays
from yurecheck.synthetic import header, scene


def test_合成の一次姿勢は根が左右に1Hzで5cm揺れる_手で計算できる動きにする() -> None:
    assert scene.pose(0.0) == [(0.0, 1.0, 0.0), (0.0, -0.1, 0.0), (0.0, -0.1, 0.0), (0.0, -0.1, 0.0)]
    assert scene.pose(0.25)[0] == pytest.approx((0.05, 1.0, 0.0))
    assert scene.pose(0.75)[0] == pytest.approx((-0.05, 1.0, 0.0))
    assert scene.pose(0.25)[1:] == list(scene.REST[1:])


def test_合成の骨の世界の位置は親からの差を足し合わせる() -> None:
    found = scene.world([(0.5, 1.0, -2.0), (0.0, -0.25, 0.5), (0.25, -0.25, 0.0)])
    assert found == [[0.5, 1.0, -2.0], [0.5, 0.75, -1.5], [0.75, 0.5, -1.5]]
    assert scene.local((1.0, 2.0, 3.0)) == [[1.0, 0.0, 0.0, 1.0], [0.0, 1.0, 0.0, 2.0], [0.0, 0.0, 1.0, 3.0]]


def test_合成の記録は決まった型と形の配列を持つ() -> None:
    found = scene.recording("unreal", 30, 120)
    assert found.header == header.header("unreal", 30, 120)
    assert {name: (str(values.dtype), arrays.shape(values)) for name, values in found.arrays.items()} == {
        "dt": ("float64", (30,)),
        "frame_tags": ("uint8", (30,)),
        "bones/primary": ("float64", (30, 4, 3, 4)),
        "bones/final": ("float64", (30, 4, 3, 4)),
        "bones/pos": ("float32", (30, 4, 3)),
        "bones/rot": ("float32", (30, 4, 4)),
    }
    assert found.arrays["dt"].tobytes() == np.full(30, 1.0 / 120.0).tobytes()
    assert found.arrays["bones/pos"][0:1].tobytes() == np.array(scene.world(scene.pose(0.0)), dtype="<f4").tobytes()
    assert (
        found.arrays["bones/pos"][29:30].tobytes() == np.array(scene.world(scene.pose(29 / 120)), dtype="<f4").tobytes()
    )
    assert (
        found.arrays["bones/primary"][15:16, 0:1].tobytes() == np.array(scene.local(scene.pose(15 / 120)[0])).tobytes()
    )
    assert found.arrays["bones/final"].tobytes() == found.arrays["bones/primary"].tobytes()
    assert found.arrays["bones/rot"].tobytes() == np.array([[[0, 0, 0, 1]] * 4] * 30, dtype="<f4").tobytes()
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
    assert found.summary == {
        "frames": 30,
        "bones": 4,
        "first_tick": 0,
        "last_tick": 29,
        "nonfinite": 0,
        "position_min": [0.0, float(np.float32(0.7)), 0.0],
        "position_max": [float(np.float32(scene.pose(29 / 120)[0][0])), 1.0, 0.0],
    }
