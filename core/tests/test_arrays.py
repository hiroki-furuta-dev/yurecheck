import math

import numpy as np
import pytest
from yurecheck.ext import arrays


def turned(degrees: float) -> list[list[float]]:
    angle = math.radians(degrees)
    return [
        [math.cos(angle), -math.sin(angle), 0.0, 0.0],
        [math.sin(angle), math.cos(angle), 0.0, 0.0],
        [0.0, 0.0, 1.0, 0.0],
    ]


def test_配列の差は最大の値とそのフレームで返す_どこで離れたかをエラー文に書ける() -> None:
    first = arrays.of([[0.0, 0.0], [1.0, 2.0], [5.0, 5.0]], "<f8")
    second = arrays.of([[0.0, 0.5], [1.0, -1.0], [5.0, 4.0]], "<f4")
    assert arrays.gap(first, second) == (3.0, 1)
    assert arrays.gap(second, first) == (3.0, 1)
    assert arrays.gap(first, first) == (0.0, 0)


def test_数でない要素のある行は無限に離れていると数える_NaNが差の比較をすり抜けない() -> None:
    first = arrays.of([[0.0, 0.0], [1.0, 2.0], [5.0, 5.0]], "<f8")
    broken = arrays.of([[0.0, 9.0], [1.0, 2.0], [5.0, math.nan]], "<f8")
    assert arrays.gap(first, broken) == (math.inf, 2)


def test_刻みごとの動きは前のフレームとの差の最大で最初は0() -> None:
    values = arrays.of([[[0.0, 0.0]], [[0.5, -2.0]], [[0.5, -2.0]], [[1.5, -2.5]]], "<f4")
    assert arrays.steps(values) == (0.0, 2.0, 0.0, 1.0)
    assert arrays.steps(values[0:1]) == (0.0,)


def test_変換の並進は4列目だけを取り出す_向きの成分を位置の線で測らない() -> None:
    affines = arrays.of([[turned(90.0)], [[[1.0, 0.0, 0.0, 7.0], [0.0, 1.0, 0.0, 8.0], [0.0, 0.0, 1.0, 9.0]]]], "<f8")
    found = arrays.translations(affines)
    assert arrays.shape(found) == (2, 1, 3, 1)
    assert arrays.numbers(found) == (0.0, 0.0, 0.0, 7.0, 8.0, 9.0)


@pytest.mark.parametrize("degrees", [0.03, 0.1, 45.0, 180.0])
def test_変換の向きの差は角度で返す_並進が違っても角度は変わらない(degrees: float) -> None:
    still = arrays.of([[turned(0.0)], [turned(0.0)], [turned(10.0)]], "<f8")
    moved = np.array([[turned(0.0)], [turned(degrees)], [turned(10.0)]])
    moved[:, :, :, 3] += 5.0
    apart, frame = arrays.turn_deg(still, moved)
    assert apart == pytest.approx(degrees, rel=1e-9)
    assert frame == 1


def test_同じ向きの変換の角度の差は0() -> None:
    same = arrays.of([[turned(30.0)], [turned(60.0)]], "<f8")
    assert arrays.turn_deg(same, same) == (0.0, 0)


@pytest.mark.parametrize("degrees", [0.03, 0.1, 90.0, 180.0])
def test_四元数の向きの差は角度で返す_符号だけ違う四元数は同じ向きと数える(degrees: float) -> None:
    half = math.radians(degrees) / 2.0
    still = arrays.of([[[0.0, 0.0, 0.0, 1.0]], [[0.0, 0.0, 0.0, 1.0]]], "<f8")
    moved = arrays.of([[[0.0, 0.0, 0.0, -1.0]], [[0.0, math.sin(half), 0.0, math.cos(half)]]], "<f8")
    flipped = arrays.of([[[0.0, 0.0, 0.0, -1.0]], [[0.0, -math.sin(half), 0.0, -math.cos(half)]]], "<f8")
    assert arrays.twist_deg(still, moved) == (pytest.approx(degrees, rel=1e-9), 1)
    assert arrays.twist_deg(still, flipped) == (pytest.approx(degrees, rel=1e-9), 1)


def test_float32の単位四元数どうしの角度は丸めで膨らまない_acosを使わない() -> None:
    tilted = [0.1, 0.2, 0.3, math.sqrt(1.0 - 0.14)]
    apart, frame = arrays.twist_deg(arrays.of([[tilted]], "<f4"), arrays.of([[[-part for part in tilted]]], "<f4"))
    assert apart == 0.0
    assert frame == 0


@pytest.mark.parametrize(
    ("share", "wanted"), [(0.0, 1.0), (0.25, 1.0), (0.26, 2.0), (0.5, 2.0), (0.51, 3.0), (1.0, 3.0)]
)
def test_重みつきの分位は重みの合計がその割合に初めて届く値_点の数では数えない(share: float, wanted: float) -> None:
    values, weights = arrays.of([3.0, 1.0, 2.0], "<f8"), arrays.of([2.0, 1.0, 1.0], "<f8")
    assert arrays.quantile(values, weights, share) == wanted
