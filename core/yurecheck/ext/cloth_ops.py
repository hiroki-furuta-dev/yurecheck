import math

import numpy as np

from yurecheck.ext import arrays
from yurecheck.ext.arrays import Floats, Values

PAIRS = 1 << 20


def extents(frames: Values) -> Floats:
    found = frames.astype(np.float64)
    return arrays.lengths(np.max(found, axis=1) - np.min(found, axis=1))


def grown(actual: Floats, rest: Floats) -> Floats:
    return arrays.floats(actual / rest - 1.0)


def distances(first: Values, second: Values) -> Floats:
    return arrays.lengths(first.astype(np.float64) - second.astype(np.float64))


def high(values: Floats, share: float) -> float:
    ordered = np.sort(values, axis=None)
    return arrays.numbers(ordered)[math.ceil(share * ordered.size) - 1]


def nearest(first: Floats, second: Floats, straight: bool) -> tuple[float, float]:
    size = max(1, PAIRS // len(second))
    there: list[float] = []
    back = np.full(len(second), np.inf)
    for start in range(0, len(first), size):
        apart = first[start : start + size, None, :] - second[None, :, :]
        gaps = arrays.lengths(apart) if straight else arrays.floats(np.sum(np.abs(apart), axis=-1))
        there.extend(arrays.numbers(np.min(gaps, axis=1)))
        back = np.minimum(back, np.min(gaps, axis=0))
    return math.fsum(there) / len(first), math.fsum(arrays.numbers(back)) / len(second)


def chamfers(first: Values, second: Values, straight: bool) -> tuple[float, ...]:
    pairs = [
        nearest(arrays.floats(arrays.frame(first, index)), arrays.floats(arrays.frame(second, index)), straight)
        for index in range(len(first))
    ]
    return tuple((there + back) / 2.0 for there, back in pairs)
