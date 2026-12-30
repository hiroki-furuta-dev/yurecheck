import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from enum import Enum

from yurecheck.ext import stats
from yurecheck.search.evaluate import Constraint, Judged
from yurecheck.search.knobs import Knob, Setting, Space
from yurecheck.search.optimize import Trial
from yurecheck.trace.manifest import Rejected

FEWEST = 8
PER_BIN = 4
MOST_BINS = 8
CLEAR = 2.0
NOTHING = "—"


class Direction(Enum):
    UP = "上げると増える"
    DOWN = "上げると減る"
    UNCLEAR = "はっきりしない"


@dataclass(frozen=True)
class Effect:
    knob: str
    part: str
    share: float | None
    by_chance: float | None
    rank: float | None
    direction: Direction | None


@dataclass(frozen=True)
class Sensitivity:
    samples: int
    left_out: int
    rankings: Mapping[str, tuple[Effect, ...]]


def constraint(found: Judged, name: str) -> Constraint:
    return next(entry for entry in found.constraints if entry.name == name)


def above(name: str) -> Callable[[Judged], float]:
    def value(found: Judged) -> float:
        entry = constraint(found, name)
        return entry.scale + entry.excess

    return value


def below(name: str) -> Callable[[Judged], float]:
    def value(found: Judged) -> float:
        entry = constraint(found, name)
        return entry.scale - entry.excess

    return value


METRICS: Mapping[str, Callable[[Judged], float]] = {
    "貫通": lambda found: found.objectives[0],
    "ばたつき": lambda found: found.objectives[1],
    "負荷": lambda found: found.objectives[2],
    "揺れ(最小)": below("c2"),
    "揺れ(最大)": above("c5"),
    "浮き": above("c3"),
}


def bins(samples: int) -> int:
    return max(2, min(MOST_BINS, samples // PER_BIN))


def leaning(rank: float, samples: int) -> Direction:
    if abs(rank) * math.sqrt(samples - 1) <= CLEAR:
        return Direction.UNCLEAR
    return Direction.UP if rank > 0.0 else Direction.DOWN


def effect(knob: Knob, values: Sequence[float], answers: Sequence[float]) -> Effect:
    share = stats.main_effect(values, answers, bins(len(values)))
    rank = stats.rank_correlation(values, answers)
    if len(values) < FEWEST or share is None or rank is None:
        return Effect(knob.name, knob.part, None, None, None, None)
    return Effect(knob.name, knob.part, share.value, share.by_chance, rank, leaning(rank, len(values)))


def order(found: Effect) -> tuple[float, float]:
    return (
        math.inf if found.share is None else -found.share,
        0.0 if found.rank is None else -abs(found.rank),
    )


def explained(
    space: Space, settings: Sequence[Setting], metrics: Mapping[str, Sequence[float]], left_out: int = 0
) -> Sensitivity:
    if not metrics:
        raise Rejected("指標が1つも無い。直し方: 説明する指標の値を1つ以上渡す")
    if any(len(setting) != len(space.knobs) for setting in settings):
        raise Rejected("つまみの値の数が、つまみの数と違う。直し方: 宣言した順に全部のつまみの値を渡す")
    columns = [[setting[index] for setting in settings] for index in range(len(space.knobs))]
    return Sensitivity(
        len(settings),
        left_out,
        {
            name: tuple(
                sorted(
                    (effect(knob, values, answers) for knob, values in zip(space.knobs, columns, strict=True)),
                    key=order,
                )
            )
            for name, answers in metrics.items()
        },
    )


def from_trials(space: Space, trials: Sequence[Trial]) -> Sensitivity:
    measured = [(trial.setting, trial.judged) for trial in trials if trial.judged is not None]
    return explained(
        space,
        [setting for setting, _ in measured],
        {name: [pick(judged) for _, judged in measured] for name, pick in METRICS.items()},
        len(trials) - len(measured),
    )


def row(cells: Sequence[str]) -> str:
    return f"| {' | '.join(cell.replace('|', '/') for cell in cells)} |"


def shown(place: int, found: Effect) -> list[str]:
    if found.share is None or found.by_chance is None or found.rank is None or found.direction is None:
        return [NOTHING, found.knob, found.part, *[NOTHING] * 3, "未定"]
    return [
        str(place),
        found.knob,
        found.part,
        f"{found.share * 100.0:.1f} %",
        f"{found.by_chance * 100.0:.1f} %",
        f"{found.rank:+.2f}",
        found.direction.value,
    ]


def report(found: Sensitivity) -> str:
    head = ("順位", "つまみ", "部位", "寄与", "偶然の目安", "順位相関", "向き")
    lines = [f"試した設定 {found.samples} 個から計算した(測れずに除いた設定 {found.left_out} 個)", ""]
    for name, effects in found.rankings.items():
        rows = [shown(place, entry) for place, entry in enumerate(effects, start=1)]
        lines.extend((f"### {name}", "", *(row(cells) for cells in (head, ["---"] * len(head), *rows)), ""))
    lines.extend(
        (
            "寄与は、つまみ1つだけで説明できる、指標のばらつきの割合(1次の主効果の近似)。"
            "偶然の目安は、関係の無いつまみでも出る寄与の平均で、これと同じくらいなら効いているとは言えない",
            f"未定は、設定が {FEWEST} 個より少ないか、つまみか指標が動かなかったもの。"
            "探索の途中で良い設定の近くに偏った標本なので、範囲の全体での効き方とは違うことがある",
        )
    )
    return "\n".join(lines) + "\n"
