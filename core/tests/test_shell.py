import itertools
import random
from collections.abc import Sequence

import pytest
from yurecheck.assets import shell
from yurecheck.assets.shell import Triangle


def spread(triangles: Sequence[Triangle]) -> list[list[Triangle]]:
    labels = {corner: corner for triangle in triangles for corner in triangle}
    changed = True
    while changed:
        changed = False
        for triangle in triangles:
            least = min(labels[corner] for corner in triangle)
            changed = changed or any(labels[corner] != least for corner in triangle)
            labels.update(dict.fromkeys(triangle, least))
    found: dict[int, list[Triangle]] = {}
    for triangle in triangles:
        found.setdefault(labels[triangle[0]], []).append(triangle)
    return list(found.values())


@pytest.mark.parametrize("seed", range(20))
def test_殻の分け方と並びは_番号を総当たりで広げたものと同じ(seed: int) -> None:
    drawn = random.Random(seed)
    triangles: list[Triangle] = [
        (first, second, third) for first, second, third in (drawn.sample(range(90), 3) for _ in range(14))
    ]
    wanted = spread(triangles)
    assert len(wanted) > 1
    assert shell.groups(triangles) == wanted


def test_長くつながる面でも根までの道を縮める_面の数の2乗の手間にしない() -> None:
    above = dict(itertools.pairwise(range(1025)))
    assert shell.top(above, 0) == 1024
    steps, corner = 0, 0
    while above[corner] != corner:
        steps, corner = steps + 1, above[corner]
    assert steps <= 512
