import math
from dataclasses import replace

import pytest
from yurecheck.search import evaluate
from yurecheck.search.evaluate import Judged, Limits, Reading, Score
from yurecheck.trace.manifest import Rejected

LIMITS = Limits(min_swing=0.02, max_swing=0.2, max_lift=0.05, max_change=0.5, max_load=2.0, min_coverage=0.8)
GOOD = Reading(failures=0, penetration=0.01, flutter=0.002, load=1.0, swing=0.1, lift=0.01, coverage=1.0)


def judged(reading: Reading = GOOD, change: float = 0.1) -> Judged:
    return evaluate.judged(evaluate.gathered([reading], evaluate.worst), change, LIMITS)


def test_集約は悪い側を見る() -> None:
    values = [float(value) for value in range(20, 0, -1)]
    assert evaluate.p95(values) == 19.0
    assert evaluate.cvar(values) == (20.0 + 19.0 + 18.0 + 17.0) / 4
    assert evaluate.worst(values) == 20.0


def test_条件が少なくても上位の割合は切り上げて悪い側を必ず含む() -> None:
    assert evaluate.p95([1.0, 3.0, 2.0]) == 3.0
    assert evaluate.cvar([1.0, 3.0, 2.0]) == 3.0
    assert evaluate.cvar([1.0, 2.0, 3.0, 4.0, 5.0, 6.0]) == 5.5
    assert evaluate.p95([float(value) for value in range(1, 22)]) == 20.0


@pytest.mark.parametrize("gather", [evaluate.p95, evaluate.cvar, evaluate.worst])
def test_空か有限でない列の集約は拒む(gather: evaluate.Gather) -> None:
    assert gather([0.25]) == 0.25
    with pytest.raises(Rejected, match=r"1つも無い。直し方: "):
        gather([])
    for bad in (math.nan, math.inf, -math.inf):
        with pytest.raises(Rejected, match=r"有限でない数がある。直し方: "):
            gather([1.0, bad])


@pytest.mark.parametrize("bad", [-0.1, math.nan, math.inf])
def test_負か有限でない測定は拒む(bad: float) -> None:
    for make in (
        lambda: replace(GOOD, penetration=bad),
        lambda: replace(GOOD, flutter=bad),
        lambda: replace(GOOD, load=bad),
        lambda: replace(GOOD, swing=bad),
        lambda: replace(GOOD, lift=bad),
        lambda: replace(GOOD, coverage=bad),
    ):
        with pytest.raises(Rejected, match=r"負か有限でない数.*直し方: "):
            make()
    with pytest.raises(Rejected, match=r"負か有限でない数.*直し方: "):
        replace(GOOD, failures=-1)
    with pytest.raises(Rejected, match=r"1 を超える面の範囲.*直し方: "):
        replace(GOOD, coverage=1.01)


def test_条件をまたぐと下限の値は小さい側_上限の値は大きい側を見る() -> None:
    other = Reading(failures=2, penetration=0.0, flutter=0.004, load=1.5, swing=0.3, lift=0.0, coverage=0.7)
    again = replace(GOOD, failures=1, swing=0.01)
    assert evaluate.gathered([GOOD, other, again], evaluate.worst) == Score(3, (0.01, 0.004, 1.5), 0.01, 0.3, 0.01, 0.7)


@pytest.mark.parametrize("name", ["min_swing", "max_swing", "max_lift", "max_change", "max_load", "min_coverage"])
@pytest.mark.parametrize("bad", [0.0, -1.0, math.nan, math.inf])
def test_制約を外すのと同じになる限度は拒む(name: str, bad: float) -> None:
    values = {
        "min_swing": 0.02,
        "max_swing": 0.2,
        "max_lift": 0.05,
        "max_change": 0.5,
        "max_load": 2.0,
        "min_coverage": 0.8,
    }
    assert Limits(**values) == LIMITS
    with pytest.raises(Rejected, match=rf"制約の {name} が .*直し方: "):
        Limits(**{**values, name: bad})


def test_かみ合わない限度は拒む() -> None:
    assert replace(LIMITS, min_swing=0.2, max_change=1.0, min_coverage=1.0).min_swing == 0.2
    with pytest.raises(Rejected, match=r"下限が上限より大きい。直し方: "):
        replace(LIMITS, min_swing=0.3)
    with pytest.raises(Rejected, match=r"1 を超える。直し方: "):
        replace(LIMITS, max_change=1.1)
    with pytest.raises(Rejected, match=r"1 を超える。直し方: "):
        replace(LIMITS, min_coverage=1.1)


@pytest.mark.parametrize(
    ("reading", "change", "name", "violation"),
    [
        (replace(GOOD, failures=2), 0.1, "c1", 2.0),
        (replace(GOOD, swing=0.01), 0.1, "c2", 0.5),
        (replace(GOOD, lift=0.1), 0.1, "c3", 1.0),
        (GOOD, 0.75, "c4", 0.5),
        (replace(GOOD, swing=0.3), 0.1, "c5", 0.5),
        (replace(GOOD, load=5.0), 0.1, "c6", 1.5),
        (replace(GOOD, coverage=0.4), 0.1, "c7", 0.5),
    ],
)
def test_制約は1つずつ破ると_その名前と限度で割った違反量が出る(
    reading: Reading, change: float, name: str, violation: float
) -> None:
    found = judged(reading, change)
    assert not found.feasible
    assert found.violated == (name,)
    assert found.violation == pytest.approx(violation)
    assert [one.name for one in found.constraints] == ["c1", "c2", "c3", "c4", "c5", "c6", "c7"]
    assert [one.name for one in found.constraints if one.excess > 0.0] == [name]


def test_限度ちょうどは実行可能() -> None:
    low = Reading(0, 0.0, 0.0, LIMITS.max_load, LIMITS.min_swing, LIMITS.max_lift, LIMITS.min_coverage)
    for reading in (low, replace(low, swing=LIMITS.max_swing)):
        found = judged(reading, LIMITS.max_change)
        assert found.feasible is True
        assert found.violated == ()
        assert found.violation == 0.0


def test_複数の違反は足す_守った制約の余りで打ち消さない() -> None:
    found = judged(replace(GOOD, swing=0.01, lift=0.1), 0.0)
    assert found.violated == ("c2", "c3")
    assert found.violation == pytest.approx(1.5)


@pytest.mark.parametrize("change", [-0.1, math.nan, math.inf])
def test_有限でない変更量は拒む(change: float) -> None:
    with pytest.raises(Rejected, match=r"変更量 .*直し方: "):
        judged(GOOD, change)


def test_優越は実行可能が先_次に違反の小ささ_最後にパレート() -> None:
    good, better = judged(), judged(replace(GOOD, penetration=0.005))
    traded = judged(replace(GOOD, penetration=0.005, flutter=0.1))
    slight, heavy = judged(replace(GOOD, penetration=0.0, lift=0.06)), judged(replace(GOOD, penetration=0.0, lift=0.5))
    pairs = [(better, good), (good, slight), (good, heavy), (slight, heavy)]
    for first, second in pairs:
        assert evaluate.dominates(first, second) is True
        assert evaluate.dominates(second, first) is False
    for first, second in ((good, traded), (traded, good), (good, good), (slight, slight)):
        assert evaluate.dominates(first, second) is False


def test_代表は制約_貫通_ばたつき_負荷_変更量の順で選ぶ() -> None:
    broken = judged(replace(GOOD, penetration=0.0, swing=0.0))
    deep = judged(replace(GOOD, penetration=0.02, flutter=0.0), 0.0)
    shaky = judged(replace(GOOD, flutter=0.01), 0.0)
    slow = judged(replace(GOOD, load=1.5), 0.0)
    moved, best = judged(GOOD, 0.3), judged(GOOD, 0.2)
    found = [broken, deep, shaky, slow, moved, best]
    assert evaluate.chosen(found) == 5
    assert evaluate.chosen(found[:5]) == 4
    assert evaluate.chosen(found[:4]) == 3
    assert evaluate.chosen(found[:3]) == 2
    assert evaluate.chosen(found[:2]) == 1
    assert evaluate.chosen(found[:1]) is None
    assert evaluate.chosen([]) is None
