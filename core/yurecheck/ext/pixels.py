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
    first, second, third = corners[:, 0], corners[:, 1], corners[:, 2]
    least, most = np.minimum(np.minimum(first, second), third), np.maximum(np.maximum(first, second), third)
    firsts, lasts = -((half - least) // GRID), (most - half) // GRID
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


def runs(sizes: Counts) -> Counts:
    return np.arange(int(sizes.sum())) - np.repeat(np.cumsum(sizes) - sizes, sizes)


def covered(found: Boxes, picked: Counts, width: int) -> tuple[Counts, Counts]:
    tall = found.sizes[:, 1][picked]
    rows = np.repeat(picked, tall)
    down = found.lows[:, 1][rows] + runs(tall)
    first = found.lows[:, 0][rows]
    last = first + found.sizes[:, 0][rows] - 1
    for slope in found.slopes:
        tilt = slope[0][rows]
        level = slope[1][rows] * down + slope[2][rows]
        flat = np.abs(tilt) < 1
        steps = np.where(flat, 1, np.abs(tilt))
        first = np.where(tilt > 0, np.maximum(first, -(level // steps)), first)
        last = np.where(tilt < 0, np.minimum(last, level // steps), last)
        last = np.where(flat & (level < 0), first - 1, last)
    wide = np.maximum(last - first + 1, 0)
    return np.repeat(down * width + first, wide) + runs(wide), np.repeat(rows, wide)


def parts_of(found: Boxes, places: Counts, owners: Counts, width: int) -> tuple[Floats, Floats, Floats]:
    across, down, areas = places % width, places // width, found.areas[owners]
    one, two, three = (opposite(slope, owners, across, down) / areas for slope in found.slopes)
    return one, two, three


def painted(points: Values, triangles: Values, width: int, height: int) -> Seen:
    found = boxes(points, triangles, width, height)
    nearest = np.full(width * height, np.inf)
    owner = np.full(width * height, -1, dtype=np.int64)
    for picked in batches(found):
        places, owners = covered(found, picked, width)
        one, two, three = parts_of(found, places, owners, width)
        corners = found.depths[owners]
        depths = one * corners[:, 0] + two * corners[:, 1] + three * corners[:, 2]
        closer = np.flatnonzero(depths < nearest[places])
        places, owners, depths = places[closer], owners[closer], depths[closer]
        np.minimum.at(nearest, places, depths)
        best = np.flatnonzero(depths <= nearest[places])[::-1]
        owner[places[best]] = owners[best]
    filled = np.flatnonzero(owner >= 0)
    owners = owner[filled]
    return Seen(filled, owners, np.stack(parts_of(found, filled, owners, width), axis=1))


def turned(points: Values, axes: Values, center: Values) -> Floats:
    apart = points.astype(np.float64) - center.astype(np.float64)
    return arrays.floats(np.sum(apart[:, None, :] * axes.astype(np.float64)[None, :, :], axis=2))


def lifted(points: Values, toward: tuple[float, float, float], amount: float) -> Floats:
    return arrays.floats(points.astype(np.float64) + np.array(toward) * amount)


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
    normals_, shares = facing.astype(np.float64), seen.shares
    found = normals_[corners[:, 0]] * shares[:, 0, None]
    found = found + normals_[corners[:, 1]] * shares[:, 1, None] + normals_[corners[:, 2]] * shares[:, 2, None]
    found = found / np.maximum(arrays.lengths(found), np.finfo(np.float64).tiny)[:, None]
    found = np.where(found[:, 2:] < 0.0, -found, found)
    bright = np.clip(np.sum(found * light.astype(np.float64), axis=1), 0.0, 1.0)
    return arrays.floats(paints.astype(np.float64)[seen.owners] * (dark + (1.0 - dark) * bright)[:, None])


def packed(seen: Seen, colors: Floats, empty: float, width: int, height: int, fine: int) -> bytes:
    whole = np.full((width * height, 3), empty)
    whole[seen.places] = colors
    blocks = whole.reshape(height // fine, fine, width // fine, fine, 3)
    summed = np.zeros((height // fine, width // fine, 3))
    for down in range(fine):
        for across in range(fine):
            summed += blocks[:, down, :, across]
    return np.rint(summed / (fine * fine) * 255.0).astype(np.uint8).tobytes()
