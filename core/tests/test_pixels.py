import math
import random

import numpy as np
import pytest
from yurecheck.ext import arrays, pixels
from yurecheck.ext.arrays import Floats
from yurecheck.ext.pixels import Counts

WIDTH, HEIGHT = 40, 30


def scene(seed: int, count: int) -> tuple[Floats, Counts]:
    drawn = random.Random(seed)
    points = [[drawn.uniform(-9.0, 49.0), drawn.uniform(-9.0, 39.0), drawn.uniform(-1.0, 1.0)] for _ in range(24)]
    level = [[float(4 * drawn.randrange(10)), float(4 * drawn.randrange(8)), 0.0] for _ in range(16)]
    faces = [drawn.sample(range(40), 3) for _ in range(count)]
    return np.array([*points, *level]), np.array([*faces, *faces[:4]], dtype=np.int64)


def slowly(points: Floats, triangles: Counts) -> tuple[list[int], list[int], list[list[float]]]:
    found = pixels.boxes(points, triangles, WIDTH, HEIGHT)
    areas = arrays.numbers(found.areas)
    slopes = [[arrays.numbers(row) for row in slope] for slope in found.slopes]
    corners = arrays.triples(found.depths)
    places: list[int] = []
    owners: list[int] = []
    shares: list[list[float]] = []
    for place in range(WIDTH * HEIGHT):
        best: tuple[float, int, list[float]] | None = None
        for owner, area in enumerate(areas):
            sides = [
                across[owner] * (place % WIDTH) + down[owner] * (place // WIDTH) + level[owner]
                for across, down, level in slopes
            ]
            if area == 0 or min(sides) < 0:
                continue
            share = [side / area for side in sides]
            first, second, third = (one * depth for one, depth in zip(share, corners[owner], strict=True))
            depth = first + second + third
            if best is None or depth < best[0]:
                best = (depth, owner, share)
        if best is not None:
            places.append(place)
            owners.append(best[1])
            shares.append(best[2])
    return places, owners, shares


@pytest.mark.parametrize("batch", [1, 500, 1 << 16])
@pytest.mark.parametrize("seed", range(4))
def test_塗る画素と持ち主と割合は_全画素と全部の面の総当たりと同じ(
    seed: int, batch: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(pixels, "BATCH", batch)
    points, triangles = scene(seed, 30)
    places, owners, shares = slowly(points, triangles)
    seen = pixels.painted(points, triangles, WIDTH, HEIGHT)
    assert seen.places.tolist() == places
    assert seen.owners.tolist() == owners
    assert seen.shares.tolist() == shares


def test_覆う画素だけを作る_面を囲む画素を全部作ると遅い() -> None:
    points, triangles = scene(0, 30)
    found = pixels.boxes(points, triangles, WIDTH, HEIGHT)
    places, owners = pixels.covered(found, found.kept, WIDTH)
    sides = [pixels.opposite(slope, owners, places % WIDTH, places // WIDTH) for slope in found.slopes]
    assert min(int(side.min()) for side in sides) >= 0
    assert len(places) < int(np.prod(found.sizes[found.kept], axis=1).sum()) / 2


def test_縮めた画素は_細かい画素の平均を丸めたものと同じ() -> None:
    made = np.random.default_rng(5)
    places = np.sort(made.choice(WIDTH * HEIGHT, 500, replace=False))
    colors = made.random((500, 3))
    seen = pixels.Seen(places, places, colors)
    whole = np.full((WIDTH * HEIGHT, 3), 0.93)
    whole[places] = colors
    small = np.mean(whole.reshape(HEIGHT // 2, 2, WIDTH // 2, 2, 3), axis=(1, 3))
    wanted = np.rint(small * 255.0).astype(np.uint8).tobytes()
    assert pixels.packed(seen, colors, 0.93, WIDTH, HEIGHT, 2) == wanted


def test_明るさの向きは_頂点の向きを割合で混ぜたもの() -> None:
    facing = [[1.0, 2.0, 3.0], [0.0, -4.0, 1.0], [-2.0, 1.0, 5.0], [3.0, 3.0, -9.0]]
    faces, paints = [[0, 1, 2], [2, 1, 3]], [[0.2, 0.4, 0.6], [0.9, 0.7, 0.5]]
    owners = [0, 1, 1, 0]
    shares = [[0.5, 0.3, 0.2], [0.1, 0.2, 0.7], [0.6, 0.3, 0.1], [0.0, 0.9, 0.1]]
    seen = pixels.Seen(np.array(owners), np.array(owners), np.array(shares))
    light = np.array([0.0, 0.6, 0.8])
    found = pixels.lit(seen, np.array(faces), np.array(facing), np.array(paints), light, 0.5)
    for row, owner, share in zip(arrays.triples(found), owners, shares, strict=True):
        near = [facing[corner] for corner in faces[owner]]
        mixed = [math.fsum(one * vector[axis] for one, vector in zip(share, near, strict=True)) for axis in range(3)]
        turned = math.copysign(1.0, mixed[2]) * (0.6 * mixed[1] + 0.8 * mixed[2]) / math.hypot(*mixed)
        bright = 0.5 + 0.5 * min(max(turned, 0.0), 1.0)
        assert row == pytest.approx([paint * bright for paint in paints[owner]])
