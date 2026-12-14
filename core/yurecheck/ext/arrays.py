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
