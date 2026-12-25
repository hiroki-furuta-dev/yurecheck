import bisect
from collections.abc import Iterator
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from yurecheck.ext import arrays
from yurecheck.ext.arrays import Floats, Values

Counts = NDArray[np.int64]
GRID = 256
BATCH = 1 << 16

type Edge = tuple[Counts, Counts, Counts]


@dataclass(frozen=True)
class Boxes:
    depths: Floats
    lows: Counts
    sizes: Counts
    areas: Counts
    kept: Counts
    slopes: tuple[Edge, Edge, Edge]


@dataclass(frozen=True)
class Seen:
    places: Counts
    owners: Counts
    shares: Floats


def edge(corners: Counts, areas: Counts, number: int) -> Edge:
    start, end = corners[:, (number + 1) % 3], corners[:, (number + 2) % 3]
    side = np.sign(areas)
    across, down = start[:, 1] - end[:, 1], end[:, 0] - start[:, 0]
    level = start[:, 0] * end[:, 1] - start[:, 1] * end[:, 0] + (across + down) * (GRID // 2)
    return side * across * GRID, side * down * GRID, side * level


def boxes(points: Values, triangles: Values, width: int, height: int) -> Boxes:
    found = points.astype(np.float64)[triangles.astype(np.int64)]
    corners = np.rint(found[:, :, :2] * GRID).astype(np.int64)
    half = GRID // 2
    firsts, lasts = -((half - corners.min(axis=1)) // GRID), (corners.max(axis=1) - half) // GRID
    ends = np.array([width - 1, height - 1])
    lows, highs = np.where(firsts > 0, firsts, 0), np.where(lasts < ends, lasts, ends)
    sizes = highs - lows + 1
    one, other = corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0]
    areas = one[:, 0] * other[:, 1] - one[:, 1] * other[:, 0]
    kept = np.flatnonzero((sizes[:, 0] > 0) & (sizes[:, 1] > 0) & (np.abs(areas) > 0))
    slopes = (edge(corners, areas, 0), edge(corners, areas, 1), edge(corners, areas, 2))
    return Boxes(found[:, :, 2], lows, sizes, np.abs(areas), kept, slopes)


def batches(found: Boxes) -> Iterator[Counts]:
    ends = arrays.numbers(np.cumsum(np.prod(found.sizes[found.kept], axis=1)))
    first = 0
    while first < len(ends):
        done = ends[first - 1] if first else 0.0
        last = max(first + 1, bisect.bisect_right(ends, done + BATCH))
        yield found.kept[first:last]
        first = last


def opposite(slope: Edge, owners: Counts, across: Counts, down: Counts) -> Counts:
    return slope[0][owners] * across + slope[1][owners] * down + slope[2][owners]


def covered(found: Boxes, picked: Counts, width: int) -> tuple[Counts, Counts]:
    counts = np.prod(found.sizes[picked], axis=1)
    owners = np.repeat(picked, counts)
    order = np.arange(len(owners)) - np.repeat(np.cumsum(counts) - counts, counts)
    wide, lows = found.sizes[:, 0][owners], found.lows[owners]
    across, down = order % wide + lows[:, 0], order // wide + lows[:, 1]
    for slope in found.slopes:
        inside = np.flatnonzero(opposite(slope, owners, across, down) >= 0)
        owners, across, down = owners[inside], across[inside], down[inside]
    return down * width + across, owners


def shares_of(found: Boxes, places: Counts, owners: Counts, width: int) -> Floats:
    across, down = places % width, places // width
    turned = np.stack([opposite(slope, owners, across, down) for slope in found.slopes], axis=1)
    return arrays.floats(turned / found.areas[owners][:, None])


def painted(points: Values, triangles: Values, width: int, height: int) -> Seen:
    found = boxes(points, triangles, width, height)
    nearest = np.full(width * height, np.inf)
    owner = np.full(width * height, -1, dtype=np.int64)
    for picked in batches(found):
        places, owners = covered(found, picked, width)
        depths = np.sum(shares_of(found, places, owners, width) * found.depths[owners], axis=1)
        closer = np.flatnonzero(depths < nearest[places])
        places, owners, depths = places[closer], owners[closer], depths[closer]
        ranked = np.lexsort((owners, depths, places))
        best = ranked[np.unique(places[ranked], return_index=True)[1]]
        nearest[places[best]], owner[places[best]] = depths[best], owners[best]
    filled = np.flatnonzero(owner >= 0)
    owners = owner[filled]
    return Seen(filled, owners, shares_of(found, filled, owners, width))


def turned(points: Values, axes: Values, center: Values) -> Floats:
    apart = points.astype(np.float64) - center.astype(np.float64)
    return arrays.floats(np.sum(apart[:, None, :] * axes.astype(np.float64)[None, :, :], axis=2))


def spread(points: Values, scale: float, width: int, height: int) -> Floats:
    found = points.astype(np.float64)
    across, down = found[:, 0] * scale + width / 2.0, height / 2.0 - found[:, 1] * scale
    return np.stack([across, down, -found[:, 2]], axis=1)


def normals(points: Values, triangles: Values) -> Floats:
    faces = triangles.astype(np.int64)
    corners = points.astype(np.float64)[faces]
    facing = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    summed = np.zeros((len(points), 3))
    np.add.at(summed, faces.ravel(), np.repeat(facing, 3, axis=0))
    return summed


def lit(seen: Seen, triangles: Values, facing: Values, paints: Values, light: Values, dark: float) -> Floats:
    corners = triangles.astype(np.int64)[seen.owners]
    found = np.sum(facing.astype(np.float64)[corners] * seen.shares[:, :, None], axis=1)
    found = found / np.maximum(arrays.lengths(found), np.finfo(np.float64).tiny)[:, None]
    found = np.where(found[:, 2:] < 0.0, -found, found)
    bright = np.clip(np.sum(found * light.astype(np.float64), axis=1), 0.0, 1.0)
    return arrays.floats(paints.astype(np.float64)[seen.owners] * (dark + (1.0 - dark) * bright)[:, None])


def packed(seen: Seen, colors: Floats, empty: float, width: int, height: int, fine: int) -> bytes:
    whole = np.full((width * height, 3), empty)
    whole[seen.places] = colors
    blocks = whole.reshape(height // fine, fine, width // fine, fine, 3)
    return np.rint(np.mean(blocks, axis=(1, 3)) * 255.0).astype(np.uint8).tobytes()
