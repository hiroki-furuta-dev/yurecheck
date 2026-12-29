import ast
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from pathlib import Path

import pytest
from yurecheck.assets import avatar, swinging
from yurecheck.assets.avatar import Avatar
from yurecheck.assets.swinging import Tick
from yurecheck.ruler.bone import Chain, Rigid
from yurecheck.ruler.rot import IDENTITY
from yurecheck.search import evaluate, knobs, optimize
from yurecheck.search.evaluate import Limits, Reading
from yurecheck.search.knobs import Knob, Space, Timing
from yurecheck.search.optimize import Outcome, Plan, Problem, Trial
from yurecheck.synthetic import dress
from yurecheck.trace.canonical import Vector
from yurecheck.trace.manifest import Rejected

CORE = Path(__file__).resolve().parents[1]
SEARCHES = [optimize.nsga2, optimize.scattered]
LIMITS = Limits(min_swing=0.04, max_swing=0.2, max_lift=0.03, max_change=0.6, max_load=2.0, min_coverage=0.9)
OTHERS = ("drag", "spring", "damping", "friction")
SEEDS = range(10)
BUDGET = 100
DT = 1.0 / 60.0


def knob(name: str, low: float = 0.0, high: float = 1.0, default: float = 0.4, step: float | None = None) -> Knob:
    return Knob(name, low, high, "1", default, "スカート", Timing.NEXT_TICK, step, name)


def traded(values: Mapping[str, float]) -> list[Reading]:
    stiff, off = values["stiffness"], math.fsum((values[name] - 0.7) ** 2 for name in OTHERS)
    return [
        Reading(
            failures=0,
            penetration=0.05 * ((1.0 - stiff) ** 2 + off),
            flutter=0.02 * (stiff * stiff + off),
            load=1.0,
            swing=0.1 * (1.0 - 0.8 * stiff),
            lift=0.01 + 0.05 * off,
            coverage=1.0,
        )
    ]


SPACE = Space(tuple(knob(name) for name in ("stiffness", *OTHERS)))
TRADED = Problem(SPACE, traded, LIMITS)


def objectives(trial: Trial) -> tuple[float, float, float]:
    assert trial.judged is not None
    return trial.judged.objectives


def covered(front: Sequence[Trial]) -> float:
    area, top = 0.0, 0.02
    for deep, shaky in sorted(objectives(one)[:2] for one in front):
        if deep < 0.05 and shaky < top:
            area += (0.05 - deep) * (top - shaky)
            top = shaky
    return area / (0.05 * 0.02)


@pytest.fixture(scope="module")
def pairs() -> list[tuple[Outcome, Outcome]]:
    return [
        (optimize.nsga2(TRADED, Plan(BUDGET, seed)), optimize.scattered(TRADED, Plan(BUDGET, seed))) for seed in SEEDS
    ]


def test_同じ予算でNSGA2は乱択より広い前線と高い実行可能率を出す(pairs: list[tuple[Outcome, Outcome]]) -> None:
    assert {len(one.trials) for pair in pairs for one in pair} == {BUDGET}
    wins = [covered(bred.front) > covered(drawn.front) for bred, drawn in pairs]
    assert sum(wins) >= 8
    assert math.fsum(covered(bred.front) - covered(drawn.front) for bred, drawn in pairs) / len(pairs) > 0.05
    assert all(bred.feasible_rate > drawn.feasible_rate + 0.2 for bred, drawn in pairs)


def test_乱択とNSGA2は元の設定と同じ初めの集団から始める(pairs: list[tuple[Outcome, Outcome]]) -> None:
    for bred, drawn in pairs:
        assert bred.trials[:20] == drawn.trials[:20]
        assert bred.trials[20:] != drawn.trials[20:]
        assert bred.trials[0].setting == knobs.original(SPACE)


def test_前線は互いに優越しない実行可能な候補の全部で_代表はその中の貫通最小(
    pairs: list[tuple[Outcome, Outcome]],
) -> None:
    for found in (one for pair in pairs for one in pair):
        allowed = [one for one in found.trials if one.feasible]
        wanted = [one for one in allowed if not any(optimize.beats(other, one) for other in allowed)]
        assert list(found.front) == wanted
        assert found.best in found.front
        assert found.best is not None
        assert objectives(found.best)[0] == min(objectives(one)[0] for one in allowed)
        assert found.feasible_rate == len(allowed) / BUDGET
        assert [one.number for one in found.trials] == list(range(BUDGET))


@pytest.mark.parametrize("search", SEARCHES)
def test_同じ種なら全部同じ結果_種が違えば違う結果(search: optimize.Search) -> None:
    first = search(TRADED, Plan(60, 7))
    assert search(TRADED, Plan(60, 7)) == first
    assert search(TRADED, Plan(60, 8)).trials != first.trials


@pytest.mark.parametrize("search", SEARCHES)
def test_失敗した評価も予算を使い_理由つきで残り_やり直さない(search: optimize.Search) -> None:
    calls: list[float] = []

    def broken(values: Mapping[str, float]) -> list[Reading]:
        calls.append(values["stiffness"])
        if values["stiffness"] > 0.5:
            raise Rejected("爆発した。直し方: 剛性を下げる")
        return traded(values)

    found = search(replace(TRADED, measure=broken), Plan(50, 3))
    failed = [one for one in found.trials if one.judged is None]
    assert len(calls) == len(found.trials) == 50
    assert [one.setting[0] for one in found.trials] == calls
    assert [one.number for one in failed] == [index for index, value in enumerate(calls) if value > 0.5]
    assert len(failed) > 0
    assert {one.failure for one in failed} == {"爆発した。直し方: 剛性を下げる"}
    assert {one.failure for one in found.trials if one.judged is not None} == {""}
    assert found.feasible_rate == sum(one.feasible for one in found.trials) / 50


@pytest.mark.parametrize("search", SEARCHES)
def test_全部失敗しても予算で止まり_前線も代表も作らない(search: optimize.Search) -> None:
    def broken(_values: Mapping[str, float]) -> list[Reading]:
        raise Rejected("測れない")

    found = search(replace(TRADED, measure=broken), Plan(30, 0, population=4))
    assert (len(found.trials), found.feasible_rate, found.front, found.best) == (30, 0.0, (), None)


def test_想定外の例外は失敗の候補にせず_そのまま上げる() -> None:
    def wrong(_values: Mapping[str, float]) -> list[Reading]:
        raise ZeroDivisionError("bug")

    with pytest.raises(ZeroDivisionError, match="bug"):
        optimize.nsga2(replace(TRADED, measure=wrong), Plan(5, 0))


def test_一部の条件だけの評価は失敗にする_悪い条件を隠させない() -> None:
    def hiding(values: Mapping[str, float]) -> list[Reading]:
        return traded(values) * (1 if values["stiffness"] > 0.5 else 2)

    found = optimize.scattered(replace(TRADED, measure=hiding, conditions=2), Plan(40, 1))
    for one in found.trials:
        assert (one.judged is None) is (one.setting[0] > 0.5)
        assert ("評価した条件が 1 個で、決めた 2 個と違う" in one.failure) is (one.setting[0] > 0.5)


def test_集約の仕方は問題ごとに選べる() -> None:
    def two(values: Mapping[str, float]) -> list[Reading]:
        return [replace(traded(values)[0], load=load) for load in (1.0, 1.5)]

    problem = Problem(SPACE, two, LIMITS, conditions=2, gather=min)
    assert objectives(optimize.scattered(problem, Plan(1, 0)).trials[0])[2] == 1.0
    assert objectives(optimize.scattered(replace(problem, gather=evaluate.worst), Plan(1, 0)).trials[0])[2] == 1.5


@pytest.mark.parametrize("search", SEARCHES)
def test_丸めて同じになる候補は評価し直さず数え_全部試したら止まる(search: optimize.Search) -> None:
    calls: list[tuple[float, ...]] = []

    def counted(values: Mapping[str, float]) -> list[Reading]:
        calls.append(tuple(values.values()))
        return traded({**dict.fromkeys(OTHERS, 0.7), **values})

    small = Space((knob("stiffness", default=0.5, step=0.25), knob("drag", default=0.5, step=0.5)))
    found = search(Problem(small, counted, LIMITS), Plan(100, 0, population=4))
    assert len(calls) == len(set(calls)) == len(found.trials) == 15
    assert found.duplicates > 0
    assert set(calls) == {(first / 4, second / 2) for first in range(5) for second in range(3)}


def test_重複を飛ばしても予算の数だけ評価する() -> None:
    space = Space((knob("stiffness", default=0.5, step=0.05), knob("drag", default=0.5, step=0.05)))

    def measure(values: Mapping[str, float]) -> list[Reading]:
        return traded({**dict.fromkeys(OTHERS, 0.7), **values})

    for search in SEARCHES:
        found = search(Problem(space, measure, LIMITS), Plan(60, 0, population=10))
        assert len(found.trials) == 60
        assert found.duplicates > 0
        assert len({one.setting for one in found.trials}) == 60


def test_予算が集団より小さくても予算を超えない() -> None:
    for search in SEARCHES:
        assert [len(search(TRADED, Plan(budget, 0)).trials) for budget in (1, 7, 20, 21)] == [1, 7, 20, 21]


def test_順位は優越の段_次に前線のまばらさ_失敗は最後() -> None:
    def trial(number: int, deep: float, shaky: float, lift: float = 0.01) -> Trial:
        reading = Reading(0, deep, shaky, 1.0, 0.1, lift, 1.0)
        return Trial(number, (), evaluate.judged(evaluate.gathered([reading], evaluate.worst), 0.0, LIMITS), "")

    failed = Trial(0, (), None, "測れない")
    heavy, slight = trial(1, 0.0, 0.0, lift=0.3), trial(2, 0.0, 0.0, lift=0.04)
    left, near, middle, right = (trial(3 + index, x, 10.0 - x) for index, x in enumerate((0.0, 1.0, 4.0, 10.0)))
    behind = trial(7, 5.0, 9.0)
    given = [failed, heavy, slight, behind, near, middle, right, left]
    assert [[one.number for one in front] for front in optimize.ranked(given)] == [[4, 5, 6, 3], [7], [2], [1], [0]]
    room = optimize.crowding([left, near, middle, right])
    assert room == {3: math.inf, 4: pytest.approx(0.8), 5: pytest.approx(1.8), 6: math.inf}
    assert [one.number for one in optimize.ordered(given)] == [3, 6, 5, 4, 7, 2, 1, 0]
    assert optimize.crowding([failed]) == {0: 0.0}


@pytest.mark.parametrize(
    "make",
    [
        lambda: Plan(0, 0),
        lambda: Plan(10, 0, population=1),
        lambda: replace(TRADED, conditions=0),
    ],
)
def test_成り立たない計画は拒む(make: Callable[[], object]) -> None:
    with pytest.raises(Rejected, match="直し方: "):
        make()
    assert (Plan(1, 0, population=2).budget, replace(TRADED, conditions=1).conditions) == (1, 1)


def cheated(values: Mapping[str, float]) -> list[Reading]:
    stiff, radius, area, damping = (values[name] for name in ("stiffness", "radius", "area", "damping"))
    return [
        Reading(
            failures=1 if damping > 0.9 else 0,
            penetration=0.05 * (1.0 - stiff) * (1.0 - radius) * area * (1.0 - damping),
            flutter=0.001,
            load=1.0,
            swing=0.1 * (1.0 - stiff),
            lift=0.05 * radius,
            coverage=area,
        )
    ]


CHEATED = Problem(
    Space(
        (
            knob("stiffness"),
            knob("radius"),
            knob("area", default=1.0),
            knob("damping"),
        )
    ),
    cheated,
    Limits(min_swing=0.02, max_swing=0.2, max_lift=0.04, max_change=0.4, max_load=2.0, min_coverage=0.9),
)


@pytest.mark.parametrize(
    ("setting", "name"),
    [
        ((1.0, 0.4, 1.0, 0.4), "c2"),
        ((0.4, 1.0, 1.0, 0.4), "c3"),
        ((0.79, 0.79, 0.91, 0.89), "c4"),
        ((0.4, 0.4, 0.4, 0.4), "c7"),
        ((0.4, 0.4, 1.0, 1.0), "c1"),
    ],
    ids=["剛性最大", "コライダー過大", "過度な変更", "対象面削減", "層1破綻"],
)
def test_抜け道は貫通が減っても_それぞれの制約だけで弾かれる(setting: tuple[float, ...], name: str) -> None:
    problem = CHEATED if name != "c4" else replace(CHEATED, limits=replace(CHEATED.limits, max_change=0.3))
    base = optimize.scored(problem, knobs.original(problem.space))
    found = optimize.scored(problem, setting)
    assert base.feasible is True
    assert found.objectives[0] < base.objectives[0]
    assert found.violated == (name,)
    assert evaluate.dominates(base, found) is True
    assert evaluate.chosen([found, base]) == 1


@pytest.mark.parametrize("search", SEARCHES)
def test_探索は抜け道を候補に出しても代表と前線に入れない(search: optimize.Search) -> None:
    found = search(CHEATED, Plan(150, 0))
    broken = {name for one in found.trials if one.judged is not None for name in one.judged.violated}
    assert broken == {"c1", "c2", "c3", "c4", "c7"}
    assert found.best is not None
    lowest = min(objectives(one)[0] for one in found.trials)
    assert lowest < objectives(found.best)[0] < objectives(found.trials[0])[0]
    for one in found.front:
        stiff, radius, area, damping = one.setting
        assert stiff <= 0.8 and radius <= 0.8 and area >= 0.9 and damping <= 0.9


def imported(path: Path) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found |= {entry.name for entry in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            found |= {node.module, *(f"{node.module}.{entry.name}" for entry in node.names)}
    return {name for name in found if name.startswith("yurecheck.")}


def test_探索の核は間接にも物差しを読み込まない() -> None:
    seen: set[str] = set()
    waiting = {"yurecheck.search.optimize"}
    while waiting:
        name = waiting.pop()
        seen.add(name)
        path = CORE / f"{name.replace('.', '/')}.py"
        if path.is_file():
            waiting |= imported(path) - seen
    assert {"yurecheck.search.knobs", "yurecheck.search.evaluate", "yurecheck.trace.manifest"} <= seen
    assert not [name for name in seen if name.startswith(("yurecheck.ruler", "yurecheck.assets"))]


HAIR = avatar.load(dress.glb(1.0, 0.3, 0.4))
HAIR_SPACE = Space((knob("stiffness", 0.0, 12.0, 1.0), knob("dragForce", 0.0, 1.0, 0.4)))
HAIR_LIMITS = Limits(min_swing=0.03, max_swing=0.2, max_lift=0.3, max_change=0.6, max_load=10.0, min_coverage=0.9)


def tuned(found: Avatar, stiffness: float, drag: float) -> Avatar:
    (strand,) = found.strands
    joints = tuple(replace(joint, stiffness=stiffness, drag_force=drag) for joint in strand.chain.joints)
    return replace(found, strands=(replace(strand, chain=Chain(joints)),))


def moved(second: float) -> float:
    return 0.05 * math.sin(4.0 * math.pi * second)


def swung(values: Mapping[str, float]) -> list[Reading]:
    found = tuned(HAIR, values["stiffness"], values["dragForce"])
    rests = [node.rest for node in found.nodes]
    root = rests[0].position
    ticks = [
        Tick([Rigid((root[0], root[1], root[2] + moved(index * DT)), IDENTITY), *rests[1:]]) for index in range(60)
    ]
    tip = found.strands[0].bones[-1]
    held = avatar.world(found, rests)[tip].position
    paths: list[Vector] = []
    for index, frame in enumerate(swinging.run(found, ticks, DT)):
        x, y, z = frame.placed[tip].position
        paths.append((x - held[0], y - held[1], z - held[2] - moved(index * DT)))
    drops = [math.hypot(*path) for path in paths]
    jerks = [
        math.dist(after, middle) - math.dist(middle, before)
        for before, middle, after in zip(paths, paths[1:], paths[2:], strict=False)
    ]
    return [
        Reading(
            failures=0,
            penetration=max(0.0, max(-path[1] for path in paths) - 0.02),
            flutter=math.sqrt(math.fsum(jerk * jerk for jerk in jerks) / len(jerks)),
            load=float(len(found.strands[0].bones)),
            swing=math.sqrt(math.fsum(drop * drop for drop in drops) / len(drops)),
            lift=max(0.0, *(path[1] for path in paths)),
            coverage=1.0,
        )
    ]


def test_合成アバターの髪の剛性と抗力を探し_揺れを残したまま貫通を減らす() -> None:
    problem = Problem(HAIR_SPACE, swung, HAIR_LIMITS)
    found = optimize.nsga2(problem, Plan(40, 0, population=10))
    assert len(found.trials) == 40
    assert found.best is not None and found.best.judged is not None
    first = objectives(found.trials[0])
    assert objectives(found.best)[0] < first[0] * 0.25
    assert found.best.judged.violated == ()
    (reading,) = swung(knobs.named(HAIR_SPACE, found.best.setting))
    assert HAIR_LIMITS.min_swing <= reading.swing <= HAIR_LIMITS.max_swing


def test_合成アバターの髪を固めると貫通は消えるが揺れの下限で弾かれる() -> None:
    stiff = optimize.scored(Problem(HAIR_SPACE, swung, replace(HAIR_LIMITS, max_change=1.0)), (12.0, 1.0))
    assert stiff.objectives[0] == 0.0
    assert stiff.violated == ("c2",)
