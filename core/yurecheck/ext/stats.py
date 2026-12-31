import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum

import numpy as np

from yurecheck.ext import arrays
from yurecheck.ext.arrays import Floats
from yurecheck.trace.manifest import Rejected

TAILS = (0.025, 0.975)
DEFINED_SHARE = 0.95
FEWEST_GROUPS = 2
ROUNDS = 100_000
SETTLED = 1e-12


class Measure(StrEnum):
    KAPPA = "kappa"
    MCC = "mcc"
    BALANCED = "balanced_accuracy"
    MISSED = "miss_rate"
    DECIDED = "decided_share"


@dataclass(frozen=True)
class Confusion:
    tp: int
    fp: int
    fn: int
    tn: int
    undecided: int = 0


@dataclass(frozen=True)
class Estimate:
    value: float | None
    low: float | None
    high: float | None


@dataclass(frozen=True)
class Evaluation:
    confusion: Confusion
    measures: Mapping[Measure, Estimate]


@dataclass(frozen=True)
class Resampling:
    count: int
    seed: int


@dataclass(frozen=True)
class Line:
    value: float
    score: float


@dataclass(frozen=True)
class Logistic:
    center: tuple[float, ...]
    scale: tuple[float, ...]
    weights: tuple[float, ...]
    bias: float


def ratio(top: Floats, bottom: Floats) -> Floats:
    return np.divide(top, bottom, out=np.full_like(top, np.nan), where=np.not_equal(bottom, 0.0))


def separate(counts: Floats) -> list[Floats]:
    return [
        arrays.floats(arrays.columns(counts, (place,)).reshape(len(counts))) for place in range(arrays.shape(counts)[1])
    ]


def known(value: float) -> float | None:
    return None if math.isnan(value) else value


def kappas(counts: Floats, miss_weight: float = 1.0) -> Floats:
    tp, fp, fn, tn, *_ = separate(counts)
    seen = miss_weight * fn + fp
    by_chance = miss_weight * (tp + fn) * (fn + tn) + (fp + tn) * (tp + fp)
    return 1.0 - ratio((tp + fp + fn + tn) * seen, by_chance)


def measured(counts: Floats) -> dict[Measure, Floats]:
    tp, fp, fn, tn, undecided = separate(counts)
    decided = tp + fp + fn + tn
    spread = np.sqrt((tp + fp) * (tp + fn) * (tn + fp) * (tn + fn))
    return {
        Measure.KAPPA: kappas(counts),
        Measure.MCC: ratio(tp * tn - fp * fn, spread),
        Measure.BALANCED: (ratio(tp, tp + fn) + ratio(tn, tn + fp)) / 2.0,
        Measure.MISSED: ratio(fn, tp + fn),
        Measure.DECIDED: ratio(decided, decided + undecided),
    }


def cells(truth: Sequence[int], predicted: Sequence[int | None]) -> Floats:
    kinds = [(1, 1), (0, 1), (1, 0), (0, 0)]
    marks = [
        [*(float((actual, guess) == kind) for kind in kinds), float(guess is None)]
        for actual, guess in zip(truth, predicted, strict=True)
    ]
    return np.array(marks, dtype=np.float64).reshape(len(marks), len(kinds) + 1)


def confusion(truth: Sequence[int], predicted: Sequence[int | None]) -> Confusion:
    return Confusion(*(round(total) for total in arrays.numbers(np.sum(cells(truth, predicted), axis=0))))


def kappa(truth: Sequence[int], predicted: Sequence[int | None]) -> float | None:
    return known(arrays.numbers(kappas(np.sum(cells(truth, predicted), axis=0, keepdims=True)))[0])


def alpha(units: Sequence[Sequence[int | None]]) -> float | None:
    rated = [[value for value in unit if value is not None] for unit in units]
    paired = [unit for unit in rated if len(unit) > 1]
    kinds = sorted({value for unit in paired for value in unit})
    if len(kinds) < 2:
        return None
    counts = np.array([[unit.count(kind) for kind in kinds] for unit in paired], dtype=np.float64)
    sizes = np.sum(counts, axis=1)
    whole = np.sum(sizes)
    seen = np.sum((sizes**2 - np.sum(counts**2, axis=1)) / (sizes - 1.0))
    by_chance = (whole**2 - np.sum(np.sum(counts, axis=0) ** 2)) / (whole - 1.0)
    return float(1.0 - seen / by_chance)


def drawn(groups: Sequence[str], chance: np.random.Generator, count: int) -> Floats:
    names = sorted(set(groups))
    places = np.array([names.index(name) for name in groups], dtype=np.int64)
    times = chance.multinomial(len(names), np.full(len(names), 1.0 / len(names)), size=count)
    return arrays.floats(times[:, places])


def interval(values: Floats) -> tuple[float | None, float | None]:
    kept = values[np.isfinite(values)]
    if len(kept) < DEFINED_SHARE * len(values):
        return None, None
    low, high = arrays.numbers(np.quantile(kept, TAILS))
    return low, high


def evaluate(
    truth: Sequence[int],
    predicted: Sequence[int | None],
    crossed: tuple[Sequence[str], Sequence[str]],
    resampling: Resampling,
) -> Evaluation:
    each = cells(truth, predicted)
    values = {
        name: known(arrays.numbers(found)[0]) for name, found in measured(np.sum(each, axis=0, keepdims=True)).items()
    }
    ranges: dict[Measure, tuple[float | None, float | None]] = {}
    if all(len(set(groups)) >= FEWEST_GROUPS for groups in crossed):
        chance = np.random.default_rng(resampling.seed)
        first, second = (drawn(groups, chance, resampling.count) for groups in crossed)
        ranges = {name: interval(found) for name, found in measured(arrays.floats((first * second) @ each)).items()}
    return Evaluation(
        confusion(truth, predicted),
        {name: Estimate(value, *ranges.get(name, (None, None))) for name, value in values.items()},
    )


def best_line(values: Sequence[float], truth: Sequence[int], miss_weight: float) -> Line | None:
    if not miss_weight > 0.0:
        raise Rejected(f"見逃しの重みが正でない: {miss_weight}。直し方: 0 より大きい数にする")
    levels = np.array(sorted(set(values)), dtype=np.float64)
    if len(levels) < 2 or len(set(truth)) < 2:
        return None
    middles = levels[:-1] + (levels[1:] - levels[:-1]) / 2.0
    lines = np.where(middles > levels[:-1], middles, levels[1:])
    called = arrays.floats(np.array(values, dtype=np.float64) >= lines[:, None])
    bad = np.array(truth, dtype=np.float64)
    sides = [called @ bad, called @ (1.0 - bad), (1.0 - called) @ bad, (1.0 - called) @ (1.0 - bad)]
    scores = kappas(arrays.floats(np.stack(sides, axis=1)), miss_weight)
    place = int(np.argmax(scores))
    return Line(arrays.numbers(lines)[place], arrays.numbers(scores)[place])


def chances(leaning: Floats) -> Floats:
    return 0.5 + 0.5 * np.tanh(leaning / 2.0)


def logistic(
    rows: Sequence[Sequence[float]], truth: Sequence[int], ridge: float, rounds: int = ROUNDS
) -> Logistic | None:
    if not ridge > 0.0:
        raise Rejected(f"L2 の重みが正でない: {ridge}。直し方: 0 より大きい数にする")
    if len(set(truth)) < 2:
        return None
    raw = np.array(rows, dtype=np.float64)
    center, spread = np.mean(raw, axis=0), np.std(raw, axis=0)
    scale = np.where(spread > 0.0, spread, 1.0)
    inputs = np.concatenate([np.ones((len(raw), 1)), (raw - center) / scale], axis=1)
    penalty = np.array([0.0, *(ridge for _ in arrays.numbers(center))])
    steepest = inputs.T @ inputs / 4.0 + np.diag(penalty)
    wanted, found = np.array(truth, dtype=np.float64), np.zeros_like(penalty)
    for _ in range(rounds):
        slope = inputs.T @ (chances(arrays.floats(inputs @ found)) - wanted) + penalty * found
        step = np.linalg.solve(steepest, slope)
        found = found - step
        if np.max(np.abs(step)) < SETTLED:
            bias, *weights = arrays.numbers(found)
            return Logistic(arrays.numbers(center), arrays.numbers(scale), tuple(weights), bias)
    raise Rejected(f"ロジスティック回帰が {rounds} 回で収まらない。直し方: L2 の重みを大きくする")


def probabilities(model: Logistic, rows: Sequence[Sequence[float]]) -> tuple[float, ...]:
    raw = np.array(rows, dtype=np.float64).reshape(len(rows), len(model.weights))
    inputs = (raw - np.array(model.center)) / np.array(model.scale)
    return arrays.numbers(chances(arrays.floats(inputs @ np.array(model.weights) + model.bias)))


@dataclass(frozen=True)
class Share:
    value: float
    by_chance: float


def spread_out(values: Sequence[float]) -> Floats | None:
    if not all(math.isfinite(value) for value in values):
        raise Rejected("寄与を調べる値に有限でない数がある。直し方: 測れなかった候補を、つまみの値ごと除いて渡す")
    top = max(map(abs, values), default=0.0)
    if not top > 0.0:
        return None
    scaled = [value / top for value in values]
    low, high = min(scaled), max(scaled)
    return np.array([(value - low) / (high - low) for value in scaled], dtype=np.float64) if high > low else None


def paired(values: Sequence[float], answers: Sequence[float]) -> tuple[Floats, Floats] | None:
    if len(values) != len(answers):
        raise Rejected(
            f"つまみの値が {len(values)} 個で、指標の値が {len(answers)} 個。直し方: 同じ候補の値を、同じ順で渡す"
        )
    first, second = spread_out(values), spread_out(answers)
    return None if first is None or second is None else (first, second)


def main_effect(values: Sequence[float], answers: Sequence[float], bins: int) -> Share | None:
    if bins < 2:
        raise Rejected(f"分ける数 {bins} が 2 より小さい。直し方: 2 以上の整数にする")
    pair = paired(values, answers)
    if pair is None:
        return None
    first, second = pair
    lines = np.quantile(first, np.linspace(0.0, 1.0, bins + 1)[1:-1])
    _, owners = np.unique(np.searchsorted(lines, first, side="right"), return_inverse=True)
    sizes = np.bincount(owners)
    if len(sizes) < 2:
        _, owners = np.unique(first > np.min(first), return_inverse=True)
        sizes = np.bincount(owners)
    means = np.bincount(owners, second) / sizes
    middle = np.mean(second)
    between, whole = np.sum(sizes * (means - middle) ** 2), np.sum((second - middle) ** 2)
    return Share(min(1.0, float(between / whole)), (len(sizes) - 1) / (len(first) - 1))


def ranks(values: Floats) -> Floats:
    _, places, counts = np.unique(values, return_inverse=True, return_counts=True)
    ends = np.cumsum(counts)
    return arrays.floats((ends - (counts - 1) / 2.0)[places])


def rank_correlation(values: Sequence[float], answers: Sequence[float]) -> float | None:
    pair = paired(values, answers)
    if pair is None:
        return None
    first, second = (arrays.floats(found - np.mean(found)) for found in map(ranks, pair))
    return max(-1.0, min(1.0, float(first @ second / np.sqrt((first @ first) * (second @ second)))))


def quantiles(values: Sequence[float], shares: Sequence[float]) -> tuple[float, ...]:
    return arrays.numbers(np.quantile(np.array(values, dtype=np.float64), list(shares)))
