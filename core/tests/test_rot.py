import math

import pytest
from yurecheck.ruler import rot, vec
from yurecheck.ruler.rot import Quat
from yurecheck.trace.canonical import Vector

S = math.sqrt(0.5)
X90: Quat = (S, 0.0, 0.0, S)
Z90: Quat = (0.0, 0.0, S, S)


def test_四元数の積はハミルトンの積でxyzwの順に持つ_正準の約束と同じ並び() -> None:
    assert rot.multiply((1.0, 2.0, 3.0, 4.0), (5.0, 6.0, 7.0, 8.0)) == (24.0, 48.0, 48.0, -6.0)
    assert rot.multiply(rot.IDENTITY, Z90) == Z90
    assert rot.multiply(Z90, rot.IDENTITY) == Z90


def test_積は右の回転を先に掛ける_親の回転を左に置く() -> None:
    assert rot.rotate(rot.multiply(Z90, X90), (0.0, 1.0, 0.0)) == pytest.approx((0.0, 0.0, 1.0), rel=0, abs=1e-15)
    assert rot.rotate(rot.multiply(X90, Z90), (0.0, 1.0, 0.0)) == pytest.approx((-1.0, 0.0, 0.0), rel=0, abs=1e-15)


def test_ベクトルの回転は右手系で軸の正の向きに反時計回り() -> None:
    assert rot.rotate(Z90, (1.0, 2.0, 3.0)) == pytest.approx((-2.0, 1.0, 3.0), rel=0, abs=1e-15)
    assert rot.rotate(X90, (1.0, 2.0, 3.0)) == pytest.approx((1.0, -3.0, 2.0), rel=0, abs=1e-15)
    assert rot.rotate(rot.IDENTITY, (1.0, 2.0, 3.0)) == (1.0, 2.0, 3.0)


def test_共役は逆の回転になる() -> None:
    assert rot.conjugate((1.0, -2.0, 3.0, 4.0)) == (-1.0, 2.0, -3.0, 4.0)
    turned = rot.rotate(Z90, (1.0, 2.0, 3.0))
    assert rot.rotate(rot.conjugate(Z90), turned) == pytest.approx((1.0, 2.0, 3.0), rel=0, abs=4e-15)


def test_四元数の正規化は4成分の長さで割る() -> None:
    assert rot.normalized((0.0, 0.0, 3.0, 4.0)) == (0.0, 0.0, 0.6, 0.8)
    assert rot.normalized((2.0, -4.0, 4.0, 0.0)) == pytest.approx((1 / 3, -2 / 3, 2 / 3, 0.0), rel=0, abs=1e-16)


def test_向きから向きへの回転は最短の回転_同じ向きなら恒等() -> None:
    assert rot.from_to((0.0, -1.0, 0.0), (1.0, 0.0, 0.0)) == pytest.approx(Z90, rel=0, abs=1e-15)
    assert rot.from_to((0.0, -1.0, 0.0), (0.0, -1.0, 0.0)) == rot.IDENTITY
    start: Vector = (0.6, 0.0, -0.8)
    end: Vector = (0.0, 1.0, 0.0)
    assert rot.rotate(rot.from_to(start, end), start) == pytest.approx(end, rel=0, abs=1e-15)


def test_ほぼ反対の向きでも閾の手前なら外積の軸で回す() -> None:
    angle = math.radians(179.0)
    end: Vector = (math.sin(angle), -math.cos(angle), 0.0)
    turn = rot.from_to((0.0, -1.0, 0.0), end)
    assert turn == pytest.approx((0.0, 0.0, math.sin(angle / 2.0), math.cos(angle / 2.0)), rel=0, abs=1e-12)
    assert rot.rotate(turn, (0.0, -1.0, 0.0)) == pytest.approx(end, rel=0, abs=1e-12)


@pytest.mark.parametrize(
    ("start", "turn"),
    [
        ((0.0, -1.0, 0.0), (0.0, 0.0, 1.0, 0.0)),
        ((1.0, 0.0, 0.0), (0.0, 0.0, 1.0, 0.0)),
        ((0.0, 0.0, 1.0), (0.0, 1.0, 0.0, 0.0)),
        ((0.6, 0.0, -0.8), (0.8, 0.0, 0.6, 0.0)),
    ],
)
def test_真反対の向きへは成分の絶対値が最小の座標軸との外積を軸に半回転する_軸が決まらない場合の規則(
    start: Vector, turn: Quat
) -> None:
    end = vec.scale(start, -1.0)
    assert rot.from_to(start, end) == pytest.approx(turn, rel=0, abs=1e-15)
    assert rot.rotate(rot.from_to(start, end), start) == pytest.approx(end, rel=0, abs=1e-15)
    nearly: Vector = (end[0] + 1e-14, end[1], end[2] + 1e-14)
    assert rot.from_to(start, nearly) == pytest.approx(turn, rel=0, abs=1e-15)


def test_絶対値が最小の成分の座標軸を選ぶ_同じなら番号の小さい軸() -> None:
    assert rot.least((0.5, -0.2, 0.3)) == (0.0, 1.0, 0.0)
    assert rot.least((0.5, -0.4, 0.3)) == (0.0, 0.0, 1.0)
    assert rot.least((-0.1, 0.4, 0.3)) == (1.0, 0.0, 0.0)
    assert rot.least((0.0, 0.0, 1.0)) == (1.0, 0.0, 0.0)
    assert rot.least((1.0, 0.0, 0.0)) == (0.0, 1.0, 0.0)


def test_内積と単位ベクトル_長さ0なら渡した向きを返す() -> None:
    assert vec.dot((1.0, 2.0, 3.0), (4.0, -5.0, 6.0)) == 12.0
    assert vec.unit((3.0, 0.0, -4.0), (0.0, 1.0, 0.0)) == (0.6, 0.0, -0.8)
    assert vec.unit((0.0, 0.0, 0.0), (0.0, 1.0, 0.0)) == (0.0, 1.0, 0.0)
