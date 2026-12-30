import math
from collections.abc import Sequence

import pytest
from yurecheck.ext import arrays, cmaes
from yurecheck.trace.manifest import Rejected

TARGET = (0.31, 0.77, 0.58)


def tilted(point: Sequence[float]) -> float:
    first, second, third = (own - goal for own, goal in zip(point, TARGET, strict=True))
    return (first + second) ** 2 + 1000.0 * (first - second) ** 2 + 10.0 * third**2


@pytest.mark.parametrize("seed", range(5))
def test_軸の傾いた細長い谷の底を高精度に見つける(seed: int) -> None:
    found = cmaes.minimize(tilted, (0.5, 0.5, 0.5), 2500, seed)
    assert found.point == pytest.approx(TARGET, abs=1e-7)
    assert found.score == tilted(found.point) < 1e-12
    assert found.settled and found.evaluations < 2500


def test_つまみが1つでも見つける() -> None:
    found = cmaes.minimize(lambda point: (point[0] - 0.123) ** 2, (0.9,), 400, 0)
    assert found.point == pytest.approx((0.123,), abs=1e-7)


def test_底が範囲の端でも_範囲の外を試さずに端へ寄る() -> None:
    tried: list[tuple[float, ...]] = []

    def score(point: tuple[float, ...]) -> float:
        tried.append(point)
        return point[0] + (1.0 - point[1])

    found = cmaes.minimize(score, (0.5, 0.5), 600, 3)
    assert found.point == pytest.approx((0.0, 1.0), abs=1e-6)
    assert all(0.0 <= value <= 1.0 for point in tried for value in point)


def test_同じ種は同じ点の列を試し_違う種は違う点を試す() -> None:
    def path(seed: int) -> list[tuple[float, ...]]:
        tried: list[tuple[float, ...]] = []

        def score(point: tuple[float, ...]) -> float:
            tried.append(point)
            return tilted(point)

        cmaes.minimize(score, (0.5, 0.5, 0.5), 70, seed)
        return tried

    assert path(4) == path(4)
    assert path(4) != path(5)


def test_予算を超えて試さず_世代の途中では止めない() -> None:
    count = cmaes.population(3)
    assert count == 7
    found = cmaes.minimize(tilted, (0.5, 0.5, 0.5), 3 * count - 1, 0)
    assert (found.evaluations, found.settled) == (2 * count, False)


def test_測れない点が無限大でも_測れた点の中から選ぶ() -> None:
    def score(point: tuple[float, ...]) -> float:
        return math.inf if point[0] < 0.5 else (point[0] - 0.6) ** 2

    assert cmaes.minimize(score, (0.4,), 400, 0).point == pytest.approx((0.6,), abs=1e-6)


def test_重みは和が1で_1点の寄与は大きい順に並ぶ() -> None:
    found = cmaes.rates(5, 8)
    weights = list(arrays.numbers(found.weights))
    assert weights == sorted(weights, reverse=True) and len(weights) == 4
    assert math.fsum(weights) == pytest.approx(1.0)
    assert found.mass == pytest.approx(2.600, abs=1e-3)
    assert (found.sigma, found.path) == pytest.approx((0.365079, 0.450200), abs=1e-5)
    assert (found.single, found.group) == pytest.approx((0.047292, 0.038173), abs=1e-5)


def test_始める点か予算が使えなければ拒む() -> None:
    for start in ((), (1.5,), (math.nan,)):
        with pytest.raises(Rejected, match=r"探し始める点が.*直し方: "):
            cmaes.minimize(tilted, start, 100, 0)
    with pytest.raises(Rejected, match=r"予算 6 が1世代の 7 点に足りない。直し方: 予算を 7 以上"):
        cmaes.minimize(tilted, (0.5, 0.5, 0.5), 6, 0)
