from typing import TypeGuard

import numpy as np
from numpy.typing import NDArray

from yurecheck.trace.npy import Block

Values = NDArray[np.generic]
Floats = NDArray[np.float64]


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
