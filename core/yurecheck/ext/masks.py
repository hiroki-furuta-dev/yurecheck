import numpy as np
from numpy.typing import NDArray

Mask = NDArray[np.bool_]


def foreground(pixels: bytes, background: tuple[int, int, int], slack: int) -> Mask:
    found = np.frombuffer(pixels, dtype=np.uint8).reshape(-1, 3).astype(np.int64)
    return np.max(np.abs(found - np.array(background, dtype=np.int64)), axis=1) > slack


def overlap(first: Mask, second: Mask) -> float | None:
    union = int(np.count_nonzero(first | second))
    return int(np.count_nonzero(first & second)) / union if union else None
