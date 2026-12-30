import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass

import numpy as np

from yurecheck.ext import arrays
from yurecheck.ext.arrays import Floats
from yurecheck.trace.manifest import Rejected

SPREAD = 0.25
SETTLED = 1e-10
THINNEST = 1e-14

Point = tuple[float, ...]


@dataclass(frozen=True)
class Rates:
    weights: Floats
    mass: float
    sigma: float
    damping: float
    path: float
    single: float
    group: float
    usual: float


@dataclass(frozen=True)
class Found:
    point: Point
    score: float
    evaluations: int
    settled: bool


def population(size: int) -> int:
    return 4 + math.floor(3.0 * math.log(size))


def rates(size: int, count: int) -> Rates:
    kept = count // 2
    raw = math.log((count + 1) / 2.0) - np.log(np.arange(1, kept + 1, dtype=np.float64))
    weights = arrays.floats(raw / np.sum(raw))
    mass = 1.0 / float(np.sum(weights * weights))
    sigma = (mass + 2.0) / (size + mass + 5.0)
    single = 2.0 / ((size + 1.3) ** 2 + mass)
    return Rates(
        weights,
        mass,
        sigma,
        1.0 + sigma + 2.0 * max(0.0, math.sqrt((mass - 1.0) / (size + 1.0)) - 1.0),
        (4.0 + mass / size) / (size + 4.0 + 2.0 * mass / size),
        single,
        min(1.0 - single, 2.0 * (mass - 2.0 + 1.0 / mass) / ((size + 2.0) ** 2 + mass)),
        math.sqrt(size) * (1.0 - 1.0 / (4.0 * size) + 1.0 / (21.0 * size * size)),
    )


def folded(places: Floats) -> Floats:
    return 1.0 - np.abs(1.0 - np.mod(places, 2.0))


def rooted(covariance: Floats) -> tuple[Floats, Floats, float]:
    values, axes = np.linalg.eigh(covariance)
    spread = np.sqrt(np.maximum(values, THINNEST))
    return (
        arrays.floats((axes * spread) @ axes.T),
        arrays.floats((axes / spread) @ axes.T),
        max(arrays.numbers(spread)),
    )


def minimize(score: Callable[[Point], float], start: Sequence[float], budget: int, seed: int) -> Found:
    size, count = len(start), population(max(1, len(start)))
    if not start or not all(0.0 <= value <= 1.0 for value in start):
        raise Rejected("探し始める点が、0〜1 に直した1つ以上の数でない。直し方: つまみの範囲を 0〜1 に直して渡す")
    if budget < count:
        raise Rejected(f"予算 {budget} が1世代の {count} 点に足りない。直し方: 予算を {count} 以上にする")
    rate, chance = rates(size, count), np.random.default_rng(seed)
    mean, sigma = np.array(start, dtype=np.float64), SPREAD
    covariance = arrays.floats(np.eye(size))
    drift, walk = np.zeros(size), np.zeros(size)
    best, best_score, used = tuple(float(value) for value in start), math.inf, 0
    while used + count <= budget:
        root, inverse, widest = rooted(covariance)
        if sigma * widest < SETTLED:
            return Found(best, best_score, used, True)
        steps = arrays.floats(chance.standard_normal((count, size)) @ root)
        places = folded(arrays.floats(mean + sigma * steps))
        points = [arrays.numbers(arrays.frame(places, index)) for index in range(count)]
        scores = [score(point) for point in points]
        used += count
        order = sorted(range(count), key=lambda index: (scores[index], index))
        if scores[order[0]] < best_score:
            best, best_score = points[order[0]], scores[order[0]]
        chosen = steps[order[: count // 2]]
        shift = rate.weights @ chosen
        mean = mean + sigma * shift
        drift = (1.0 - rate.sigma) * drift + math.sqrt(rate.sigma * (2.0 - rate.sigma) * rate.mass) * (inverse @ shift)
        length = math.hypot(*arrays.numbers(drift))
        fresh = math.sqrt(1.0 - math.pow(1.0 - rate.sigma, 2.0 * used / count))
        steady = float(length / fresh < (1.4 + 2.0 / (size + 1.0)) * rate.usual)
        walk = (1.0 - rate.path) * walk + steady * math.sqrt(rate.path * (2.0 - rate.path) * rate.mass) * shift
        lost = (1.0 - steady) * rate.path * (2.0 - rate.path)
        covariance = arrays.floats(
            (1.0 - rate.single - rate.group + rate.single * lost) * covariance
            + rate.single * np.outer(walk, walk)
            + rate.group * (chosen.T * rate.weights) @ chosen
        )
        sigma *= math.exp(min(1.0, rate.sigma / rate.damping * (length / rate.usual - 1.0)))
    return Found(best, best_score, used, False)
