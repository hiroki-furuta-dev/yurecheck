import itertools
import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import TypeGuard

import numpy as np
from numpy.typing import NDArray

from yurecheck.trace.npy import Block

Values = NDArray[np.generic]
Floats = NDArray[np.float64]
Counts = NDArray[np.int64]


@dataclass(frozen=True)
class Groups:
    picked: Counts
    owners: Counts
    sizes: Floats


@dataclass(frozen=True)
class Skin:
    across: Floats
    up: Floats
    along: Floats
    weights: Floats
    bones: Counts
    owners: Counts
    count: int


def is_tuple(value: object) -> TypeGuard[tuple[object, ...]]:
    return isinstance(value, tuple)


def shape(values: Values) -> tuple[int, ...]:
    sizes: object = values.shape
    return tuple(size for size in sizes if isinstance(size, int)) if is_tuple(sizes) else ()


def view(block: Block) -> Values:
    return np.frombuffer(block.data, dtype=np.dtype(block.descr)).reshape(block.shape)


def block(values: Values, descr: str) -> Block:
    return Block(descr, shape(values), values.astype(np.dtype(descr)).tobytes())


def floats(values: Values) -> Floats:
    return values.astype(np.float64)


def join(parts: list[Values]) -> Values:
    return np.concatenate(parts, axis=0)


def stacked(rows: list[Floats]) -> Floats:
    return np.stack(rows)


def of(
    nested: list[float] | list[list[float]] | list[list[list[float]]] | list[list[list[list[float]]]], descr: str
) -> Values:
    return np.array(nested, dtype=np.dtype(descr))


def numbers(values: Values) -> tuple[float, ...]:
    return tuple(values.astype(np.float64).ravel().tolist())


def nonfinite(values: Values) -> int:
    return int(np.count_nonzero(~np.isfinite(values.astype(np.float64))))


def bounds(points: Values) -> tuple[list[float], list[float]] | None:
    rows = points.astype(np.float64).reshape(-1, 3)
    kept = rows[np.isfinite(rows).all(axis=1)]
    if kept.shape[0] == 0:
        return None
    return kept.min(axis=0).tolist(), kept.max(axis=0).tolist()


def columns(values: Values, picked: tuple[int, ...]) -> Values:
    return np.take(values, list(picked), axis=1)


def worst(per_element: Floats) -> tuple[float, int]:
    counted = np.where(np.isfinite(per_element), per_element, np.inf)
    per_row = counted.reshape(len(counted), -1).max(axis=1)
    row = int(np.argmax(per_row))
    return numbers(per_row)[row], row


def worst_cell(per_cell: Floats) -> tuple[float, int, int]:
    counted = np.where(np.isfinite(per_cell), per_cell, np.inf)
    place = int(np.argmax(counted))
    width = shape(per_cell)[1]
    return numbers(counted)[place], place // width, place % width


def highest(per_cell: Floats) -> tuple[float, ...]:
    return numbers(np.max(per_cell, axis=1))


def quantile(values: Values, weights: Values, share: float) -> float:
    order = np.argsort(values, kind="stable")
    climbed = np.cumsum(weights.astype(np.float64)[order])
    place = int(np.searchsorted(climbed, share * numbers(climbed)[-1]))
    return numbers(values[order])[place]


def gap(first: Values, second: Values) -> tuple[float, int]:
    return worst(np.abs(first.astype(np.float64) - second.astype(np.float64)))


def steps(values: Values) -> tuple[float, ...]:
    moved = values.astype(np.float64)
    flat = moved.reshape(len(moved), moved.size // max(len(moved), 1))
    return (0.0, *numbers(np.abs(flat[1:] - flat[:-1]).max(axis=1)))


def slides_m(affines: Values) -> tuple[float, ...]:
    places = floats(translations(affines)).reshape(*shape(affines)[:2], 3)
    return (0.0, *highest(lengths(places[1:] - places[:-1])))


def turns_rad(affines: Values) -> tuple[float, ...]:
    return (0.0, *highest(turned(affines[1:], affines[:-1])))


def translations(affines: Values) -> Values:
    return np.take(affines, [3], axis=-1)


def turned(first: Values, second: Values) -> Floats:
    apart = np.take(first.astype(np.float64) - second.astype(np.float64), [0, 1, 2], axis=-1)
    chord = np.sqrt(np.sum(apart * apart, axis=(-2, -1)))
    return floats(2.0 * np.arcsin(np.clip(chord / math.sqrt(8.0), 0.0, 1.0)))


def turn_deg(first: Values, second: Values) -> tuple[float, int]:
    return worst(floats(np.degrees(turned(first, second))))


def twist_deg(first: Values, second: Values) -> tuple[float, int]:
    one = first.astype(np.float64)
    other = second.astype(np.float64)
    minus = np.sqrt(np.sum((one - other) ** 2, axis=-1))
    plus = np.sqrt(np.sum((one + other) ** 2, axis=-1))
    return worst(np.degrees(4.0 * np.arctan2(np.minimum(minus, plus), np.maximum(minus, plus))))


def skinned(points: Values, joints: Values, weights: Values, matrices: Values) -> Values:
    chosen = matrices.astype(np.float64)[joints.astype(np.int64)]
    ones = np.ones((*shape(points)[:1], 1))
    whole = np.concatenate([points.astype(np.float64), ones], axis=1)
    moved = np.sum(chosen * whole[:, None, None, :], axis=-1)
    return np.sum(weights.astype(np.float64)[:, :, None] * moved, axis=1)


def totals(values: Values) -> Floats:
    return floats(np.sum(values.astype(np.float64), axis=1))


def owned(marks: Values, joints: Values, weights: Values) -> Floats:
    return totals(weights.astype(np.float64) * marks.astype(np.float64)[joints.astype(np.int64)])


def gathered(columns_: Sequence[Floats], owners: Counts, count: int) -> Floats:
    return np.stack([floats(np.bincount(owners, column, count)) for column in columns_], axis=1)


def skin(points: Values, joints: Values, weights: Values) -> Skin:
    shares = weights.astype(np.float64)
    owners, slots = np.nonzero(shares)
    chosen = points.astype(np.float64)[owners]
    return Skin(
        chosen[:, 0].copy(),
        chosen[:, 1].copy(),
        chosen[:, 2].copy(),
        shares[owners, slots],
        joints.astype(np.int64)[owners, slots],
        owners.astype(np.int64),
        len(shares),
    )


def wrapped(found: Skin, matrices: Values) -> Floats:
    cells = matrices.astype(np.float64)

    def moved(row: int) -> Floats:
        first, second, third, shift = (cells[:, row, column][found.bones] for column in range(4))
        return floats(found.weights * (first * found.across + second * found.up + third * found.along + shift))

    return gathered([moved(row) for row in range(3)], found.owners, found.count)


def grouped(groups: Sequence[Sequence[int]]) -> Groups:
    sizes = [len(group) for group in groups]
    picked = np.array(list(itertools.chain.from_iterable(groups)), dtype=np.int64)
    return Groups(picked, np.repeat(np.arange(len(groups)), sizes), np.array(sizes, dtype=np.float64)[:, None])


def averages(points: Values, groups: Groups) -> Floats:
    chosen = points.astype(np.float64)[groups.picked]
    return gathered([chosen[:, axis] for axis in range(3)], groups.owners, len(groups.sizes)) / groups.sizes


def composed(outer: Values, inner: Values) -> Floats:
    first, second = outer.astype(np.float64), inner.astype(np.float64)
    found = np.sum(first[:, :, :3, None] * second[:, None, :, :], axis=2)
    found[..., 3] += first[..., 3]
    return floats(found)


def apart(first: Values, second: Values) -> tuple[float, ...]:
    gaps = first.astype(np.float64) - second.astype(np.float64)
    lengths = np.sqrt(np.sum(gaps * gaps, axis=-1))
    return numbers(np.where(np.isfinite(lengths), lengths, np.inf))


def off_unit(rotations: Values, line: float) -> tuple[int, ...]:
    parts = rotations.astype(np.float64)
    lengths = np.sqrt(np.sum(parts * parts, axis=-1))
    bad = np.isfinite(lengths) & (np.abs(lengths - 1.0) > line)
    return tuple(np.flatnonzero(bad.any(axis=1)).tolist())


def path(points: Values, column: int) -> tuple[tuple[float, float, float], ...]:
    flat = numbers(columns(points, (column,)))
    return tuple((flat[index], flat[index + 1], flat[index + 2]) for index in range(0, len(flat), 3))


def triples(values: Values) -> list[list[float]]:
    return [list(found) for found in itertools.batched(numbers(values), 3)]


def beside(first: Values, second: Values) -> Values:
    return np.concatenate([first, second], axis=-1)


def shifted(numbers_: Values, start: int) -> Values:
    return numbers_.astype(np.int64) + start


def picked(values: Values, places: Values) -> Values:
    return values[places.astype(np.int64)]


def rows(values: Values, first: int, count: int) -> Values:
    return values[first : first + count]


def frame(values: Values, index: int) -> Values:
    return rows(values, index, 1).reshape(shape(values)[1:])


def same_bits(first: Values, second: Values) -> bool:
    return first.dtype == second.dtype and shape(first) == shape(second) and first.tobytes() == second.tobytes()


def chained(locals_: Values, parents: tuple[int, ...]) -> Floats:
    whole = np.zeros((*shape(locals_)[:2], 4, 4))
    whole[..., :3, :] = locals_.astype(np.float64)
    whole[..., 3, 3] = 1.0
    for index, parent in enumerate(parents):
        if parent >= 0:
            whole[:, index] = whole[:, parent] @ whole[:, index]
    return whole[..., :3, :]


def spans(points: Values, starts: tuple[int, ...], ends: tuple[int, ...]) -> Floats:
    return lengths(columns(points, ends).astype(np.float64) - columns(points, starts).astype(np.float64))


def lengths(vectors: Values) -> Floats:
    found = vectors.astype(np.float64)
    return floats(np.sqrt(np.sum(found * found, axis=-1)))


def stretched(actual: Floats, wanted: Floats, floor: float) -> Floats:
    return np.abs(actual - wanted) / np.maximum(wanted, floor)


def seen_from(axes: Values, points: Values, origins: Values) -> Floats:
    apart = points.astype(np.float64) - origins.astype(np.float64)
    return apart @ axes.astype(np.float64)[..., :3]


def moved(vectors: Floats, skipped: tuple[int, ...]) -> Floats:
    changes = np.concatenate([np.zeros_like(vectors[:1]), vectors[1:] - vectors[:-1]], axis=0)
    changes[list(skipped)] = 0.0
    return lengths(changes)


def mean_square(vectors: Values) -> Floats:
    found = vectors.astype(np.float64)
    return floats(np.mean(np.sum(found * found, axis=-1), axis=0))


def centered(vectors: Values) -> Floats:
    found = vectors.astype(np.float64)
    return floats(found - np.mean(found, axis=0))


def averaged(rows_: Values, weights: Values) -> Floats:
    parts = weights.astype(np.float64)
    return floats(parts @ rows_.astype(np.float64) / np.sum(parts))


def above(vectors: Values, rate: float, cut: float) -> Floats:
    found = vectors.astype(np.float64)
    count = len(found)
    line = np.linspace(-1.0, 1.0, count)[:, None, None]
    level = found - np.mean(found, axis=0)
    level = level - line * np.sum(line * level, axis=0) / np.sum(line * line)
    window = np.hanning(count)[:, None, None]
    spectrum = np.abs(np.fft.rfft(level * window, axis=0)) ** 2
    picked = np.fft.rfftfreq(count, 1.0 / rate) >= cut
    return floats(np.sum(spectrum[picked], axis=(0, 2)) * 2.0 / (count * np.sum(window * window)))
