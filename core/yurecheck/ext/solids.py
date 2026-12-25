import igl
import numpy as np

from yurecheck.ext.arrays import Floats, Values

INSIDE = 0.5


def depths(points: Values, vertices: Values, triangles: Values) -> Floats:
    asked, corners = points.astype(np.float64), vertices.astype(np.float64)
    faces = triangles.astype(np.int64)
    squared: object = igl.point_mesh_squared_distance(asked, corners, faces)[0]
    turns: object = igl.fast_winding_number(corners, faces, asked)
    reach = np.sqrt(np.asarray(squared, dtype=np.float64))
    return np.where(np.asarray(turns, dtype=np.float64) > INSIDE, reach, -reach)


def deepest(found: list[Floats]) -> Floats:
    return np.max(np.stack(found), axis=0)


def blended(vertices: Values, corners: Values, shares: Values) -> Floats:
    picked = vertices.astype(np.float64)[corners.astype(np.int64)]
    return np.sum(picked * shares.astype(np.float64)[:, :, None], axis=1)


def beyond(depth: Floats, rest: Floats) -> Floats:
    return np.maximum(np.maximum(depth, 0.0) - np.maximum(rest, 0.0), 0.0)


def weighted(found: Floats, weights: Values, line: float) -> float:
    kept: Floats = np.where(found > line, weights.astype(np.float64), 0.0)
    return float(np.sum(kept)) / (float(np.sum(weights.astype(np.float64))) * len(found))
