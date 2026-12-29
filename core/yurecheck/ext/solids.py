import itertools
import math
from collections.abc import Sequence
from dataclasses import dataclass

import igl
import numpy as np
from numpy.typing import NDArray

from yurecheck.ext import arrays
from yurecheck.ext.arrays import Floats, Values

Marks = NDArray[np.bool_]
Corners = NDArray[np.int64]
INSIDE = 0.5
MANY = 500
FINER = 1.5
SLIP = 1e-6


@dataclass(frozen=True)
class Solid:
    corners: Corners
    faces: Corners


def reach(points: Floats, vertices: Floats, faces: Corners) -> Floats:
    squared: object = igl.point_mesh_squared_distance(points, vertices, faces)[0]
    return np.sqrt(np.asarray(squared, dtype=np.float64))


def within(points: Floats, vertices: Floats, faces: Corners) -> Marks:
    turns: object = igl.fast_winding_number(vertices, faces, points)
    return np.asarray(turns, dtype=np.float64) > INSIDE


def depths(points: Values, vertices: Values, triangles: Values) -> Floats:
    asked, corners = points.astype(np.float64), vertices.astype(np.float64)
    faces = triangles.astype(np.int64)
    far = reach(asked, corners, faces)
    return np.where(within(asked, corners, faces), far, -far)


def boxed(columns: Floats, vertices: Floats, faces: Corners) -> Corners:
    walls = vertices[faces.ravel()]
    lows, highs = walls.min(axis=0, keepdims=True).T, walls.max(axis=0, keepdims=True).T
    return np.flatnonzero(np.all((columns >= lows) & (columns <= highs), axis=0))


def innermost(points: Values, vertices: Values, parts: Sequence[Values]) -> Floats:
    asked, corners = points.astype(np.float64), vertices.astype(np.float64)
    shells = [part.astype(np.int64) for part in parts]
    columns = np.ascontiguousarray(asked.T)
    found = -reach(asked, corners, np.concatenate(shells))
    for faces in shells:
        near = boxed(columns, corners, faces)
        inner = near[within(asked[near], corners, faces)] if len(near) else near
        if len(inner):
            found[inner] = np.maximum(found[inner], reach(asked[inner], corners, faces))
    return found


def solid(part: Values) -> Solid:
    corners, places = np.unique(part.astype(np.int64), return_inverse=True)
    return Solid(corners, places.reshape(-1, 3).astype(np.int64))


def crossed(low: Floats, size: Floats, count: int, shell: Floats, faces: Corners) -> Marks:
    walls = (shell[faces] - low) / size
    firsts = np.clip(np.floor(walls.min(axis=1) - SLIP), 0, count - 1).astype(np.int64)
    lasts = np.clip(np.floor(walls.max(axis=1) + SLIP), 0, count - 1).astype(np.int64) + 1
    steps = np.zeros((count + 1,) * 3, dtype=np.int64)
    for picks in itertools.product((False, True), repeat=3):
        ends = np.where(np.array(picks, dtype=np.bool_), lasts, firsts)
        np.add.at(steps, (ends[:, 0], ends[:, 1], ends[:, 2]), -1 if sum(picks) % 2 else 1)
    return steps.cumsum(axis=0).cumsum(axis=1).cumsum(axis=2)[:-1, :-1, :-1] > 0


def held(points: Floats, shell: Floats, faces: Corners) -> Marks:
    if len(points) < MANY:
        return within(points, shell, faces)
    low, count = shell.min(axis=0), math.ceil(FINER * math.cbrt(len(points)))
    size = np.maximum(shell.max(axis=0) - low, np.finfo(np.float64).tiny) / count
    walls = crossed(low, size, count, shell, faces)
    below = walls.cumsum(axis=1)
    cells = np.clip(np.floor((points - low) / size), 0, count - 1).astype(np.int64)
    across, up, along = cells[:, 0], cells[:, 1], cells[:, 2]
    passed: Corners = below[across, up, along]
    whole: Corners = below[across, np.full_like(up, count - 1), along]
    near = walls[across, up, along]
    alone = np.where(
        near, np.arange(len(points)) + count**2 * (count + 1), (across * count + along) * (count + 1) + passed
    )
    asked = np.flatnonzero(near | ((passed > 0) & (passed < whole)))
    _, firsts, places = np.unique(alone[asked], return_index=True, return_inverse=True)
    found = np.zeros(len(points), dtype=np.bool_)
    found[asked] = within(points[asked[firsts]], shell, faces)[places]
    return found


def sunk(points: Values, vertices: Values, parts: Sequence[Solid]) -> Floats:
    asked, corners = points.astype(np.float64), vertices.astype(np.float64)
    order = np.argsort(asked[:, 1])
    ranked = asked[order]
    across, up, along = ranked[:, 0].copy(), ranked[:, 1].copy(), ranked[:, 2].copy()
    found = np.zeros(len(asked))
    for part in parts:
        shell = corners[part.corners]
        low, high = arrays.numbers(shell.min(axis=0)), arrays.numbers(shell.max(axis=0))
        first, last = (int(np.searchsorted(up, low[1], "left")), int(np.searchsorted(up, high[1], "right")))
        side, front = across[first:last], along[first:last]
        near = first + np.flatnonzero((side >= low[0]) & (side <= high[0]) & (front >= low[2]) & (front <= high[2]))
        inner = near[held(ranked[near], shell, part.faces)] if len(near) else near
        if len(inner):
            places = order[inner]
            found[places] = np.maximum(found[places], reach(ranked[inner], shell, part.faces))
    return found


def blended(vertices: Values, corners: Values, shares: Values) -> Floats:
    picked = vertices.astype(np.float64)[corners.astype(np.int64)]
    return np.sum(picked * shares.astype(np.float64)[:, :, None], axis=1)


def beyond(depth: Floats, rest: Floats) -> Floats:
    return np.maximum(depth - rest, 0.0)


def share(found: Floats, weights: Values, line: float) -> float:
    areas = weights.astype(np.float64)
    kept: Floats = np.where(found > line, areas, 0.0)
    return float(np.sum(kept)) / float(np.sum(areas))
