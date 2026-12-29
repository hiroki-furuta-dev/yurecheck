import math

import pytest
from yurecheck.ext import stats
from yurecheck.ext.stats import Confusion, Estimate, Evaluation, Logistic, Measure, Resampling
from yurecheck.trace.manifest import Rejected

DRAWS = Resampling(1000, 7)


def judged(tp: int, fp: int, fn: int, tn: int, undecided: int = 0) -> tuple[list[int], list[int | None]]:
    truth = [1] * tp + [0] * fp + [1] * fn + [0] * tn + [1] * undecided
    return truth, [*([1] * (tp + fp)), *([0] * (fn + tn)), *([None] * undecided)]


def measured(tp: int, fp: int, fn: int, tn: int, undecided: int = 0) -> Evaluation:
    truth, predicted = judged(tp, fp, fn, tn, undecided)
    return stats.evaluate(truth, predicted, (["a"] * len(truth), ["m"] * len(truth)), DRAWS)


def value(found: Evaluation, measure: Measure) -> float | None:
    return found.measures[measure].value


def test_混同行列は不良を陽性に数え判定不能を別に数える() -> None:
    truth, predicted = judged(4, 3, 2, 1, 5)
    assert stats.confusion(truth, predicted) == Confusion(4, 3, 2, 1, 5)


def test_長さの違う正解と予測は比べない() -> None:
    with pytest.raises(ValueError, match="zip"):
        stats.confusion([1, 0], [1])


@pytest.mark.parametrize(
    ("counts", "wanted"),
    [((20, 5, 10, 15), 0.4), ((45, 15, 25, 15), 0.130435), ((25, 35, 5, 35), 0.259259), ((5, 0, 0, 5), 1.0)],
)
def test_カッパは教科書の表の値と合う(counts: tuple[int, int, int, int], wanted: float) -> None:
    assert stats.kappa(*judged(*counts)) == pytest.approx(wanted, abs=1e-6)
    assert value(measured(*counts), Measure.KAPPA) == pytest.approx(wanted, abs=1e-6)


def test_MCCと均衡正答率と見逃し率と判定できた割合は手で計算した値と合う() -> None:
    found = measured(6, 1, 2, 3, 4)
    assert found.confusion == Confusion(6, 1, 2, 3, 4)
    assert value(found, Measure.MCC) == pytest.approx(16 / math.sqrt(1120), abs=1e-12)
    assert value(found, Measure.BALANCED) == 0.75
    assert value(found, Measure.MISSED) == 0.25
    assert value(found, Measure.DECIDED) == 0.75


def test_逆の予測ならカッパもMCCもマイナス1になる() -> None:
    found = measured(0, 5, 5, 0)
    assert value(found, Measure.KAPPA) == -1.0
    assert value(found, Measure.MCC) == -1.0
    assert value(found, Measure.BALANCED) == 0.0


def test_正解が片方だけなら決まらない値を0や1にせずNoneにする() -> None:
    good = measured(0, 0, 0, 8)
    assert [value(good, measure) for measure in Measure] == [None, None, None, None, 1.0]
    empty = stats.evaluate([], [], ([], []), DRAWS)
    assert empty.confusion == Confusion(0, 0, 0, 0)
    assert set(empty.measures.values()) == {Estimate(None, None, None)}


def test_アルファはクリッペンドルフの公開の例の値と合う_欠けた評価は数えない() -> None:
    raters: list[list[int | None]] = [
        [1, 2, 3, 3, 2, 1, 4, 1, 2, None, None, None],
        [1, 2, 3, 3, 2, 2, 4, 1, 2, 5, None, 3],
        [None, 3, 3, 3, 2, 3, 4, 2, 2, 5, 1, None],
        [1, 2, 3, 3, 2, 4, 4, 1, 2, 5, 1, None],
    ]
    assert stats.alpha([list(unit) for unit in zip(*raters, strict=True)]) == pytest.approx(0.743, abs=5e-4)
    pairs = [[0, 1], [1, 1], [0, 1], [0, 0], [0, 0], [0, 1], [0, 0], [0, 0], [1, 0], [0, 0]]
    assert stats.alpha(pairs) == pytest.approx(0.095, abs=5e-4)


def test_アルファは全部そろえば1で種類が1つか比べる組が無ければNone() -> None:
    assert stats.alpha([[1, 1, None], [0, 0, 0]]) == 1.0
    assert stats.alpha([[1, 1], [1, 1]]) is None
    assert stats.alpha([[1, None], [0]]) is None


@pytest.mark.parametrize("axis", [0, 1])
def test_区間は動画でなく系統を引き直す(axis: int) -> None:
    split = ["x"] * 50 + ["y"] * 50
    even = ["p", "q"] * 50
    truth = [1, 1, 0, 0] * 25
    predicted: list[int | None] = [*truth[:50], *([None] * 50)]
    crossed = (split, even) if axis == 0 else (even, split)
    assert stats.evaluate(truth, predicted, crossed, DRAWS).measures[Measure.DECIDED] == Estimate(0.5, 0.0, 1.0)


def test_系統の中で動画を複製しても並べ替えても区間は狭まらない() -> None:
    bodies = [f"b{index % 6}" for index in range(48)]
    motions = [f"m{index % 8}" for index in range(48)]
    truth = [index // 3 % 2 for index in range(48)]
    predicted: list[int | None] = [label if index % 5 else 1 - label for index, label in enumerate(truth)]
    once = stats.evaluate(truth, predicted, (bodies, motions), DRAWS).measures
    more = stats.evaluate(truth * 3, predicted * 3, (bodies * 3, motions * 3), DRAWS).measures
    turned = stats.evaluate(truth[::-1], predicted[::-1], (bodies[::-1], motions[::-1]), DRAWS).measures
    for measure in Measure:
        for other in (more, turned):
            assert other[measure].low == pytest.approx(once[measure].low, abs=1e-12)
            assert other[measure].high == pytest.approx(once[measure].high, abs=1e-12)
    found = once[Measure.KAPPA]
    assert found.low is not None and found.value is not None and found.high is not None
    assert found.low < found.value < found.high


def test_区間は種が同じなら同じで種が違えば変わる() -> None:
    truth = [index // 3 % 2 for index in range(40)]
    predicted: list[int | None] = [label if index % 7 else 1 - label for index, label in enumerate(truth)]
    crossed = ([f"b{index % 5}" for index in range(40)], [f"m{index % 8}" for index in range(40)])
    assert stats.evaluate(truth, predicted, crossed, DRAWS) == stats.evaluate(truth, predicted, crossed, DRAWS)
    assert stats.evaluate(truth, predicted, crossed, DRAWS) != stats.evaluate(
        truth, predicted, crossed, Resampling(1000, 8)
    )


@pytest.mark.parametrize("crossed", [(["a"] * 8, ["m", "n"] * 4), (["a", "b"] * 4, ["m"] * 8)])
def test_系統が1つしか無い軸があれば幅0の区間を出さない(crossed: tuple[list[str], list[str]]) -> None:
    found = stats.evaluate([1, 1, 0, 0] * 2, [1, 1, 0, 0] * 2, crossed, DRAWS)
    assert found.measures[Measure.KAPPA] == Estimate(1.0, None, None)


def test_引き直しの多くで決まらない値には区間を出さない() -> None:
    bodies = ["a", "a", "b", "b", "c", "c"]
    truth = [1, 1, 0, 0, 0, 0]
    found = stats.evaluate(truth, truth, (bodies, ["m", "n"] * 3), DRAWS).measures
    assert found[Measure.KAPPA] == Estimate(1.0, None, None)
    assert found[Measure.DECIDED] == Estimate(1.0, 1.0, 1.0)


def test_しきい値は分かれ目の真ん中に置く() -> None:
    found = stats.best_line([1.0, 2.0, 4.0, 5.0], [0, 0, 1, 1], 1.5)
    assert found is not None
    assert found.value == 3.0
    assert found.score == 1.0


def test_見逃しの重みを上げるとしきい値が下がる() -> None:
    values = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0]
    truth = [0, 0, 1, 0, 0, 1, 1, 1]
    light, heavy = stats.best_line(values, truth, 1.0), stats.best_line(values, truth, 4.0)
    assert light is not None and heavy is not None
    assert (light.value, light.score) == (5.5, 0.75)
    assert heavy.value == 2.5
    assert heavy.score == pytest.approx(1 - 8 * 2 / (4 * 4 * 2 + 4 * 6))


def test_隣り合う浮動小数点数の間でも良い側の値を不良にしない() -> None:
    above = math.nextafter(1.0, 2.0)
    found = stats.best_line([1.0, above], [0, 1], 1.0)
    assert found is not None
    assert found.value == above


def test_値か正解が1種類ならしきい値を決めない() -> None:
    assert stats.best_line([2.0, 2.0], [0, 1], 1.0) is None
    assert stats.best_line([1.0, 2.0], [1, 1], 1.0) is None
    assert stats.best_line([], [], 1.0) is None
    with pytest.raises(Rejected, match=r"見逃しの重みが正でない: 0.0。直し方: "):
        stats.best_line([1.0, 2.0], [0, 1], 0.0)


def test_ロジスティック回帰は罰則つきの尤度の傾きが0になる点を返す() -> None:
    rows = [(1.0, 30.0), (2.0, 10.0), (3.0, 25.0), (4.0, 20.0), (5.0, 45.0), (9.0, 15.0)]
    truth = [0, 0, 1, 0, 1, 1]
    model = stats.logistic(rows, truth, 0.7)
    assert model is not None
    assert model.center == pytest.approx((4.0, 145 / 6))
    assert model.scale[0] == pytest.approx(math.sqrt(40 / 6))
    errors = [chance - label for chance, label in zip(stats.probabilities(model, rows), truth, strict=True)]
    assert sum(errors) == pytest.approx(0.0, abs=1e-9)
    for column, weight in enumerate(model.weights):
        pull = sum(
            error * (row[column] - model.center[column]) / model.scale[column]
            for error, row in zip(errors, rows, strict=True)
        )
        assert pull + 0.7 * weight == pytest.approx(0.0, abs=1e-9)
    assert model.weights[0] > 0.0


def test_確率は手で計算した値と合い極端な値でもあふれない() -> None:
    model = Logistic((1.0, 0.0), (2.0, 1.0), (3.0, -1.0), 0.5)
    found = stats.probabilities(model, [(3.0, 2.0), (1.0, 0.5), (1e9, 0.0), (-1e9, 0.0)])
    assert found == pytest.approx((1 / (1 + math.exp(-1.5)), 0.5, 1.0, 0.0))
    assert stats.probabilities(model, []) == ()


def test_完全に分かれる正解でも変わらない列があっても重みは有限で大きい罰則ほど小さい() -> None:
    rows, truth = [(1.0, 5.0), (2.0, 5.0), (3.0, 5.0), (4.0, 5.0)], [0, 0, 1, 1]
    loose, tight = stats.logistic(rows, truth, 0.1), stats.logistic(rows, truth, 10.0)
    assert loose is not None and tight is not None
    assert loose.weights[0] > tight.weights[0] > 0.0
    assert loose.weights[1] == 0.0
    assert loose.scale[1] == 1.0
    assert loose.bias == pytest.approx(0.0, abs=1e-9)
    assert [chance >= 0.5 for chance in stats.probabilities(loose, rows)] == [False, False, True, True]


def test_回帰は正解が片方だけなら作らず罰則が正でないか収まらなければ拒む() -> None:
    assert stats.logistic([(1.0,), (2.0,)], [1, 1], 1.0) is None
    assert stats.logistic([], [], 1.0) is None
    for ridge in (0.0, math.nan):
        with pytest.raises(Rejected, match=r"L2 の重みが正でない.*直し方: "):
            stats.logistic([(1.0,), (2.0,)], [0, 1], ridge)
    with pytest.raises(Rejected, match=r"1 回で収まらない。直し方: "):
        stats.logistic([(1.0,), (2.0,)], [0, 1], 1.0, 1)
