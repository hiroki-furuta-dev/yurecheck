from collections.abc import Sequence


def crowding(values: Sequence[tuple[float, ...]], order: Sequence[int]) -> list[float]:
    found = [0.0] * len(values)
    for axis in range(len(values[0])):
        ranked = sorted(order, key=lambda index: values[index][axis])
        for before, middle, after in zip(
            ranked, ranked[1:], ranked[2:], strict=False
        ):
            found[middle] += values[after][axis] - values[before][axis]
    return found
