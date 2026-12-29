from collections.abc import Sequence

import igl
import numpy as np
from numpy.typing import NDArray

from yurecheck.ext.arrays import Floats, Values

Marks = NDArray[np.bool_]
Corners = NDArray[np.int64]
INSIDE = 0.5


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


def touched(vertices: Values, triangles: Values, around: Values, part: Values) -> Marks:
    corners = vertices.astype(np.float64)[triangles.astype(np.int64)]
    centers = np.mean(corners, axis=1)
    apart = corners - centers[:, None, :]
    radii = np.sqrt(np.max(np.sum(apart * apart, axis=2), axis=1))
    walls = around.astype(np.float64)[part.astype(np.int64)].reshape(-1, 3)
    outside = np.maximum(walls.min(axis=0) - centers, centers - walls.max(axis=0)).max(axis=1)
    found: Marks = outside <= radii
    if found.any():
        found[found] = depths(centers[found], around, part) + radii[found] >= 0.0
    return found


def deepest(points: Values, owners: Values, reached: Marks, around: Values, part: Values, so_far: Floats) -> Floats:
    asked = reached[owners.astype(np.int64)]
    found = so_far.copy()
    if asked.any():
        found[asked] = np.maximum(found[asked], depths(points[asked], around, part))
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
