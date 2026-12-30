import ast
import math
import random
from collections.abc import Mapping, Sequence
from pathlib import Path

import pytest
from yurecheck.ext import stats
from yurecheck.search import optimize, sensitivity
from yurecheck.search.evaluate import Limits, Reading
from yurecheck.search.knobs import Knob, Setting, Space, Timing
from yurecheck.search.optimize import Plan, Problem
from yurecheck.search.sensitivity import Direction, Effect
from yurecheck.trace.manifest import Rejected

CORE = Path(__file__).resolve().parents[1]
NAMES = ("x1", "x2", "x3")
SPACE = Space(tuple(Knob(name, 0.0, 1.0, "1", 0.5, "髪", Timing.NEXT_TICK, None, name) for name in NAMES))
LIMITS = Limits(min_swing=0.04, max_swing=0.2, max_lift=0.03, max_change=0.6, max_load=2.0, min_coverage=0.9)


def drawn(count: int, seed: int = 3) -> list[Setting]:
    chance = random.Random(seed)
    return [tuple(chance.random() for _ in NAMES) for _ in range(count)]


def linear(setting: Setting) -> float:
    return 3.0 * setting[0] - 0.5 * setting[1] + 0.0 * setting[2]


@pytest.mark.parametrize("seed", range(5))
def test_既知の主効果から_寄与の順と向きを戻す(seed: int) -> None:
    settings = drawn(2000, seed)
    found = sensitivity.explained(SPACE, settings, {"指標": [linear(one) for one in settings]})
    first, second, third = found.rankings["指標"]
    assert (first.knob, second.knob, third.knob) == NAMES
    assert (first.direction, second.direction) == (Direction.UP, Direction.DOWN)
    assert first.share == pytest.approx(9.0 / 9.25 * (1.0 - 1.0 / 64.0), abs=0.02)
    assert second.share == pytest.approx(0.25 / 9.25, abs=0.03)
    assert third.share is not None and third.share < 0.03
    assert first.rank is not None and first.rank > 0.95
    assert first.by_chance == pytest.approx(7.0 / 1999.0)


def test_山形の効き方は_向きは出ないが寄与に出る() -> None:
    settings = drawn(400)
    found = sensitivity.explained(SPACE, settings, {"山": [(one[1] - 0.5) ** 2 for one in settings]})
    top = found.rankings["山"][0]
    assert (top.knob, top.direction) == ("x2", Direction.UNCLEAR)
    assert top.share is not None and top.share > 0.9


def test_動かない指標とつまみと少ない標本は未定にし_順位の最後に置く() -> None:
    settings = [(one[0], 0.5, one[2]) for one in drawn(40)]
    found = sensitivity.explained(
        SPACE, settings, {"一定": [2.5] * 40, "零": [0.0] * 40, "動く": [one[2] for one in settings]}
    )
    nothing = Effect("x1", "髪", None, None, None, None)
    assert found.rankings["一定"][0] == nothing
    assert {entry.share for name in ("一定", "零") for entry in found.rankings[name]} == {None}
    assert [entry.knob for entry in found.rankings["動く"]] == ["x3", "x1", "x2"]
    assert found.rankings["動く"][2].rank is None
    few, enough = (
        sensitivity.explained(SPACE, drawn(count), {"指標": [linear(one) for one in drawn(count)]}).rankings["指標"]
        for count in (7, 8)
    )
    assert {entry.share for entry in few} == {None}
    assert None not in {entry.share for entry in enough}
    empty = sensitivity.explained(SPACE, [], {"指標": []})
    assert (empty.samples, empty.rankings["指標"][0].share) == (0, None)


@pytest.mark.parametrize(
    ("settings", "metrics", "why"),
    [
        (drawn(9), {"指標": [1.0] * 8}, "9 個で、指標の値が 8 個"),
        (drawn(9), {"指標": [1.0] * 8 + [math.nan]}, "有限でない"),
        ([*drawn(8), (math.inf, 0.0, 0.0)], {"指標": [float(place) for place in range(9)]}, "有限でない"),
        ([(0.1, 0.2)] * 9, {"指標": [1.0] * 9}, "つまみの数と違う"),
        (drawn(9), {}, "指標が1つも無い"),
    ],
)
def test_有限でない値と長さの違いは拒む(
    settings: Sequence[Setting], metrics: Mapping[str, Sequence[float]], why: str
) -> None:
    with pytest.raises(Rejected, match=f"{why}.*直し方: "):
        sensitivity.explained(SPACE, settings, metrics)


def test_寄与は同じ値を同じ組に入れ_桁によらない() -> None:
    values = [0.0, 0.0, 0.0, 0.0, 1.0, 1.0, 2.0, 2.0]
    answers = [1.0, 1.0, 1.0, 1.0, 3.0, 3.0, 2.0, 2.0]
    found = stats.main_effect(values, answers, 8)
    assert found is not None
    assert (found.value, found.by_chance) == (pytest.approx(1.0), pytest.approx(2.0 / 7.0))
    noisy = [1.0, 2.0, 1.0, 2.0, 3.0, 4.0, 2.0, 3.0]
    plain = stats.main_effect(values, noisy, 8)
    assert plain is not None
    assert plain.value == pytest.approx(5.5 / 7.5)
    for scale in (1e-200, 1e200, -1.0):
        scaled = stats.main_effect(values, [scale * one for one in noisy], 8)
        assert scaled is not None and scaled.value == pytest.approx(plain.value)
    rare = stats.main_effect([0.0] * 9 + [1.0], [0.0] * 9 + [1.0], 4)
    assert rare is not None and rare.value == pytest.approx(1.0)
    with pytest.raises(Rejected, match="2 より小さい"):
        stats.main_effect(values, answers, 1)


def test_順位相関は同じ値に平均の順位を付ける() -> None:
    assert stats.rank_correlation([1.0, 2.0, 3.0, 4.0], [1.0, 10.0, 100.0, 1e6]) == pytest.approx(1.0)
    assert stats.rank_correlation([1.0, 2.0, 3.0], [9.0, 5.0, 1.0]) == pytest.approx(-1.0)
    assert stats.rank_correlation([1.0, 2.0, 2.0, 3.0], [1.0, 3.0, 2.0, 4.0]) == pytest.approx(4.5 / math.sqrt(22.5))
    assert stats.rank_correlation([1.0, 1.0], [1.0, 2.0]) is None


def scored(values: Mapping[str, float]) -> list[Reading]:
    first, second, third = (values[name] for name in NAMES)
    if third > 0.9:
        raise Rejected("測れない")
    return [
        Reading(0, 0.05 * first, 0.02 * second, 1.0, swing, 0.01 + 0.05 * third, 1.0)
        for swing in (0.1 * (1.0 - 0.8 * first), 0.1 + 0.05 * second)
    ]


def test_探索の履歴から_指標ごとに効くつまみを当てる() -> None:
    outcome = optimize.scattered(Problem(SPACE, scored, LIMITS, 2), Plan(200, 1))
    found = sensitivity.from_trials(SPACE, outcome.trials)
    lost = sum(trial.judged is None for trial in outcome.trials)
    assert lost > 0
    assert (found.samples, found.left_out) == (200 - lost, lost)
    tops = {name: (effects[0].knob, effects[0].direction) for name, effects in found.rankings.items()}
    assert tops == {
        "貫通": ("x1", Direction.UP),
        "ばたつき": ("x2", Direction.UP),
        "負荷": ("x1", None),
        "揺れ(最小)": ("x1", Direction.DOWN),
        "揺れ(最大)": ("x2", Direction.UP),
        "浮き": ("x3", Direction.UP),
    }
    judged = outcome.trials[0].judged
    assert judged is not None
    assert [pick(judged) for pick in sensitivity.METRICS.values()] == pytest.approx(
        [0.025, 0.01, 1.0, 0.06, 0.125, 0.035]
    )


def test_表は順位と寄与と向きを書き_縦線を置き換え_未定を分ける() -> None:
    named = Space((Knob("x1", 0.0, 1.0, "1", 0.5, "髪|前", Timing.NEXT_TICK, None, "x1"), *SPACE.knobs[1:]))
    settings = drawn(100)
    metrics = {"貫通": [linear(one) for one in settings], "負荷": [1.0] * 100}
    text = sensitivity.report(sensitivity.explained(named, settings, metrics, 4))
    lines = text.splitlines()
    assert lines[0] == "試した設定 100 個から計算した(測れずに除いた設定 4 個)"
    assert lines[2:6] == [
        "### 貫通",
        "",
        "| 順位 | つまみ | 部位 | 寄与 | 偶然の目安 | 順位相関 | 向き |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    cells = [cell.strip() for cell in lines[6].split("|")]
    assert cells[1:4] == ["1", "x1", "髪/前"]
    assert cells[5:8] == ["7.1 %", cells[6], "上げると増える"]
    assert cells[4].endswith(" %") and float(cells[4][:-2]) > 90.0
    assert float(cells[6]) > 0.9 and cells[6].startswith("+")
    assert "| — | x2 | 髪 | — | — | — | 未定 |" in lines


def imported(path: Path) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found |= {entry.name for entry in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            found |= {node.module, *(f"{node.module}.{entry.name}" for entry in node.names)}
    return {name for name in found if name.split(".")[0] in ("yurecheck", "numpy")}


def test_感度の説明は間接にも物差しを読み込まない() -> None:
    seen: set[str] = set()
    waiting = {"yurecheck.search.sensitivity"}
    while waiting:
        name = waiting.pop()
        seen.add(name)
        path = CORE / f"{name.replace('.', '/')}.py"
        if path.is_file():
            waiting |= imported(path) - seen
    assert "yurecheck.search.optimize" in seen
    assert not [name for name in seen if name.startswith("yurecheck.ruler")]
    assert "numpy" not in imported(CORE / "yurecheck/search/sensitivity.py")
