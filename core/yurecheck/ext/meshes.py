from collections.abc import Sequence
from dataclasses import dataclass

import igl
import numpy as np

from yurecheck.ext import arrays, solids
from yurecheck.ext.arrays import Floats, Values
from yurecheck.ext.solids import Corners, Marks
from yurecheck.trace.manifest import Rejected

SLACK = 1e-12
RIM = 1e-9
BATCH = 1 << 14


@dataclass(frozen=True)
class Sheet:
    points: Floats
    faces: Corners
    walls: Floats
    areas: Floats
    solid: Corners


@dataclass(frozen=True)
class Tree:
    order: Corners
    lows: tuple[Floats, ...]
    highs: tuple[Floats, ...]


@dataclass(frozen=True)
class Crossed:
    pairs: tuple[tuple[int, int], ...]
    area_m2: float
    share: float
    deepest_m: float | None


@dataclass(frozen=True)
class Folded:
    pairs: tuple[tuple[int, int], ...]
    count: int
    area_m2: float
    share: float


def indices(faces: Values, count: int) -> Corners:
    if len(arrays.shape(faces)) != 2 or arrays.shape(faces)[1] != 3 or arrays.shape(faces)[0] == 0:
        raise Rejected(f"三角形の形が {arrays.shape(faces)} で、(1 以上, 3) と違う。直し方: 頂点の番号を 3 つずつ渡す")
    wide = faces.astype(np.float64)
    if not bool(np.all((wide <= np.floor(wide)) & (wide >= 0) & (wide < count))):
        raise Rejected(f"三角形の頂点の番号が 0 から {count - 1} の整数でない。直し方: 同じ面の頂点と三角形を渡す")
    return wide.astype(np.int64)


def sheet(points: Values, faces: Values) -> Sheet:
    if len(arrays.shape(points)) != 2 or arrays.shape(points)[1] != 3:
        raise Rejected(f"頂点の形が {arrays.shape(points)} で、(頂点の数, 3) と違う。直し方: 1 刻みの頂点を渡す")
    if arrays.nonfinite(points):
        raise Rejected("頂点に有限でない値がある。直し方: 層①の非有限で先に不合格にし、交差は測らない")
    places = points.astype(np.float64)
    corners = indices(faces, len(places))
    walls = places[corners]
    sides = np.roll(walls, -1, axis=1) - walls
    areas = arrays.lengths(np.cross(sides[:, 0], sides[:, 1])) / 2.0
    longest = np.max(np.sum(sides * sides, axis=2), axis=1)
    solid = np.flatnonzero(areas > SLACK * longest)
    if len(solid) == 0:
        raise Rejected("面積のある三角形が無い。直し方: 面積のある三角形を持つ面を渡す")
    return Sheet(places, corners, walls, areas, solid)


def ranked(middles: Floats) -> Corners:
    order = np.arange(len(middles))
    width = len(middles)
    while width > 1:
        groups = order.reshape(-1, width)
        spots = middles[groups]
        highs = np.where(np.isfinite(spots), spots, -np.inf).max(axis=1)
        axes = np.argmax(highs - spots.min(axis=1), axis=1)
        keys = middles[groups, axes[:, None]]
        order = np.take_along_axis(groups, np.argsort(keys, axis=1, kind="stable"), axis=1).ravel()
        width //= 2
    return order


def tree(walls: Floats, size: int) -> Tree:
    count = len(walls)
    lows, highs, middles = np.full((size, 3), np.inf), np.full((size, 3), -np.inf), np.full((size, 3), np.inf)
    lows[:count], highs[:count] = walls.min(axis=1), walls.max(axis=1)
    middles[:count] = lows[:count] + highs[:count]
    slack = SLACK * np.max(highs[:count] - lows[:count], axis=1, keepdims=True)
    lows[:count] -= slack
    highs[:count] += slack
    order = ranked(middles)
    low, high = [lows[order]], [highs[order]]
    while len(low[-1]) > 1:
        low.append(low[-1].reshape(-1, 2, 3).min(axis=1))
        high.append(high[-1].reshape(-1, 2, 3).max(axis=1))
    return Tree(order, tuple(reversed(low)), tuple(reversed(high)))


def candidates(first: Tree, second: Tree, alone: bool) -> tuple[Corners, Corners]:
    left, right = np.zeros(1, dtype=np.int64), np.zeros(1, dtype=np.int64)
    for level, (low, high) in enumerate(zip(first.lows, first.highs, strict=True)):
        if level:
            left = (2 * left[:, None] + np.array([0, 0, 1, 1])).ravel()
            right = (2 * right[:, None] + np.array([0, 1, 0, 1])).ravel()
        met = np.all((low[left] <= second.highs[level][right]) & (second.lows[level][right] <= high[left]), axis=1)
        if alone:
            met &= left <= right
        left, right = left[met], right[met]
    return first.order[left], second.order[right]


def apart(axes: Floats, one: Floats, two: Floats, reach: Floats) -> Marks:
    ours, theirs = axes @ one.transpose(0, 2, 1), axes @ two.transpose(0, 2, 1)
    gaps = np.maximum(ours.min(axis=2) - theirs.max(axis=2), theirs.min(axis=2) - ours.max(axis=2))
    return np.any(gaps > SLACK * arrays.lengths(axes) * reach[:, None], axis=1)


def touching(first: Floats, second: Floats) -> Marks:
    origin = first[:, :1]
    one, two = first - origin, second - origin
    reach = np.maximum(np.abs(one).max(axis=(1, 2)), np.abs(two).max(axis=(1, 2)))
    ours, theirs = np.roll(one, -1, axis=1) - one, np.roll(two, -1, axis=1) - two
    up, over = np.cross(ours[:, 0], ours[:, 1])[:, None], np.cross(theirs[:, 0], theirs[:, 1])[:, None]
    found = ~apart(np.concatenate([up, over], axis=1), one, two, reach)
    left = np.flatnonzero(found)
    ours, theirs, up, over = ours[left], theirs[left], up[left], over[left]
    across = np.cross(ours[:, :, None], theirs[:, None, :]).reshape(-1, 9, 3)
    axes = np.concatenate([across, np.cross(up, ours), np.cross(over, theirs)], axis=1)
    found[left] = ~apart(axes, one[left], two[left], reach[left])
    return found


def met(first: Sheet, second: Sheet, alone: bool) -> tuple[Corners, Corners]:
    size = 1 << (max(len(first.solid), len(second.solid)) - 1).bit_length()
    ours = tree(first.walls[first.solid], size)
    theirs = ours if alone else tree(second.walls[second.solid], size)
    left, right = candidates(ours, theirs, alone)
    left, right = first.solid[left], second.solid[right]
    if alone:
        gaps = np.abs(first.faces[left][:, :, None] - first.faces[right][:, None, :])
        shared = np.any(gaps < 1, axis=(1, 2))
        left, right = np.minimum(left, right)[~shared], np.maximum(left, right)[~shared]
    marks = [
        touching(first.walls[left[start : start + BATCH]], second.walls[right[start : start + BATCH]])
        for start in range(0, len(left), BATCH)
    ]
    kept = np.concatenate([np.zeros(0, dtype=np.bool_), *marks])
    left, right = left[kept], right[kept]
    order = np.lexsort((right, left))
    return left[order], right[order]


def paired(left: Corners, right: Corners) -> tuple[tuple[int, int], ...]:
    return tuple((int(one), int(two)) for one, two in zip(arrays.numbers(left), arrays.numbers(right), strict=True))


def covered(areas: Floats, picked: Corners) -> tuple[float, float]:
    area = float(np.sum(areas[picked]))
    return area, area / float(np.sum(areas))


def rimmed(inner: Sheet, owners: Corners, places: Floats) -> Marks:
    count = len(inner.points)
    ends = np.sort(np.stack([np.roll(inner.faces, -1, axis=1), np.roll(inner.faces, -2, axis=1)], axis=2), axis=2)
    _, sides, uses = np.unique(ends[:, :, 0] * count + ends[:, :, 1], return_inverse=True, return_counts=True)
    lonely = uses[sides].reshape(-1, 3) < 2
    edge = np.zeros(count, dtype=np.bool_)
    edge[ends[lonely].ravel()] = True
    walls = inner.walls[owners]
    starts, stops = np.roll(walls, -1, axis=1), np.roll(walls, -2, axis=1)
    fans = np.cross(starts - places[:, None], stops - places[:, None])
    normals = np.cross(walls[:, 1] - walls[:, 0], walls[:, 2] - walls[:, 0])
    shares = np.sum(fans * normals[:, None], axis=2) / np.sum(normals * normals, axis=1)[:, None]
    absent = shares <= RIM
    at_side = np.any(absent & lonely[owners], axis=1)
    at_corner = (np.sum(absent, axis=1) > 1) & np.any(~absent & edge[inner.faces[owners]], axis=1)
    return at_side | at_corner


def behind(inner: Sheet, spots: Floats) -> Floats:
    kind = igl.SignedDistanceType.SIGNED_DISTANCE_TYPE_PSEUDONORMAL
    found = igl.signed_distance(spots, inner.points, inner.faces[inner.solid], kind)
    signed: object = found[0]
    nearest: object = found[1]
    places: object = found[2]
    owners = inner.solid[np.asarray(nearest, dtype=np.int64)]
    hidden = rimmed(inner, owners, np.asarray(places, dtype=np.float64))
    return np.where(hidden, 0.0, np.maximum(-np.asarray(signed, dtype=np.float64), 0.0))


def sunken(inner: Sheet, spots: Values, parts: Sequence[Values]) -> Floats:
    if parts:
        return solids.sunk(spots, inner.points, [solids.solid(part) for part in parts])
    return behind(inner, spots.astype(np.float64))


def crossed(inner: Sheet, outer: Sheet, spots: Values | None, parts: Sequence[Values]) -> Crossed:
    left, right = met(inner, outer, False)
    area, share = covered(outer.areas, np.unique(right))
    deepest = None if spots is None else float(np.max(sunken(inner, spots, parts)))
    return Crossed(paired(left, right), area, share, deepest)


def folded(found: Sheet) -> Folded:
    left, right = met(found, found, True)
    picked = np.unique(np.concatenate([left, right]))
    area, share = covered(found.areas, picked)
    return Folded(paired(left, right), len(picked), area, share)


def welded(frames: Values, faces: Values) -> Corners:
    corners = indices(faces, arrays.shape(frames)[1])
    first = arrays.frame(frames, 0).astype(np.float64)
    _, places, counts = np.unique(first, axis=0, return_inverse=True, return_counts=True)
    twins = np.flatnonzero(counts[places.ravel()] > 1)
    owners = np.arange(len(first))
    if len(twins):
        tracks = frames[:, twins].astype(np.float64).transpose(1, 0, 2).reshape(len(twins), -1)
        _, firsts, groups = np.unique(tracks, axis=0, return_index=True, return_inverse=True)
        owners[twins] = twins[firsts][groups.ravel()]
    return owners[corners]
