import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, fields

from yurecheck.trace.manifest import Rejected

Gather = Callable[[Sequence[float]], float]
Objectives = tuple[float, float, float]


def checked(values: Sequence[float]) -> list[float]:
    if not values:
        raise Rejected("集約する値が1つも無い。直し方: 1つ以上の条件で評価した値を渡す")
    if not all(math.isfinite(value) for value in values):
        raise Rejected("集約する値に有限でない数がある。直し方: 測れなかった条件を除かず、候補の評価を失敗として扱う")
    return sorted(values)


def p95(values: Sequence[float]) -> float:
    found = checked(values)
    return found[(95 * len(found) + 99) // 100 - 1]


def cvar(values: Sequence[float]) -> float:
    found = checked(values)
    tail = found[-((len(found) + 4) // 5) :]
    return math.fsum(tail) / len(tail)


def worst(values: Sequence[float]) -> float:
    return checked(values)[-1]


@dataclass(frozen=True)
class Reading:
    failures: int
    penetration: float
    flutter: float
    load: float
    swing: float
    lift: float
    coverage: float

    def __post_init__(self) -> None:
        measured = (self.failures, self.penetration, self.flutter, self.load, self.swing, self.lift, self.coverage)
        if not all(0.0 <= value < math.inf for value in measured) or self.coverage > 1.0:
            raise Rejected(
                f"測った値に、負か有限でない数か、1 を超える面の範囲がある: {self}。"
                "直し方: 測れなかった条件は 0 で埋めず、候補の評価を Rejected で失敗にする"
            )


@dataclass(frozen=True)
class Score:
    failures: int
    objectives: Objectives
    smallest_swing: float
    largest_swing: float
    lift: float
    coverage: float


def gathered(readings: Sequence[Reading], gather: Gather) -> Score:
    swings = [reading.swing for reading in readings]
    return Score(
        sum(reading.failures for reading in readings),
        (
            gather([reading.penetration for reading in readings]),
            gather([reading.flutter for reading in readings]),
            gather([reading.load for reading in readings]),
        ),
        -gather([-swing for swing in swings]),
        gather(swings),
        gather([reading.lift for reading in readings]),
        -gather([-reading.coverage for reading in readings]),
    )


@dataclass(frozen=True)
class Limits:
    min_swing: float
    max_swing: float
    max_lift: float
    max_change: float
    max_load: float
    min_coverage: float

    def __post_init__(self) -> None:
        values = (
            self.min_swing,
            self.max_swing,
            self.max_lift,
            self.max_change,
            self.max_load,
            self.min_coverage,
        )
        for field, value in zip(fields(self), values, strict=True):
            if not 0.0 < value < math.inf:
                raise Rejected(
                    f"制約の {field.name} が {value} で、正の有限の数でない。"
                    "直し方: 正の数を書く(0 や無限は制約を外すのと同じなので使わない)"
                )
        if self.min_swing > self.max_swing:
            raise Rejected("揺れの下限が上限より大きい。直し方: min_swing を max_swing 以下にする")
        if self.max_change > 1.0 or self.min_coverage > 1.0:
            raise Rejected(
                "変更量の上限か面の範囲の下限が 1 を超える。直し方: どちらも全体を 1 とした割合なので 1 以下にする"
            )


@dataclass(frozen=True)
class Constraint:
    name: str
    excess: float
    scale: float


@dataclass(frozen=True)
class Judged:
    objectives: Objectives
    change: float
    constraints: tuple[Constraint, ...]

    @property
    def violated(self) -> tuple[str, ...]:
        return tuple(found.name for found in self.constraints if found.excess > 0.0)

    @property
    def feasible(self) -> bool:
        return not self.violated

    @property
    def violation(self) -> float:
        return math.fsum(max(0.0, found.excess) / found.scale for found in self.constraints)


def judged(score: Score, change: float, limits: Limits) -> Judged:
    if not 0.0 <= change < math.inf:
        raise Rejected(f"変更量 {change} が 0 以上の有限の数でない。直し方: knobs.change_ratio の値を渡す")
    return Judged(
        score.objectives,
        change,
        (
            Constraint("c1", float(score.failures), 1.0),
            Constraint("c2", limits.min_swing - score.smallest_swing, limits.min_swing),
            Constraint("c3", score.lift - limits.max_lift, limits.max_lift),
            Constraint("c4", change - limits.max_change, limits.max_change),
            Constraint("c5", score.largest_swing - limits.max_swing, limits.max_swing),
            Constraint("c6", score.objectives[2] - limits.max_load, limits.max_load),
            Constraint("c7", limits.min_coverage - score.coverage, limits.min_coverage),
        ),
    )


def dominates(first: Judged, second: Judged) -> bool:
    if not first.feasible or not second.feasible:
        return first.feasible or (not second.feasible and first.violation < second.violation)
    pairs = list(zip(first.objectives, second.objectives, strict=True))
    return all(own <= other for own, other in pairs) and any(own < other for own, other in pairs)


def chosen(found: Sequence[Judged]) -> int | None:
    allowed = [index for index, one in enumerate(found) if one.feasible]
    return min(allowed, key=lambda index: (*found[index].objectives, found[index].change), default=None)
