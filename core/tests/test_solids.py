import math
import random

import igl
import numpy as np
import pytest
from yurecheck.assets.shell import Triangle
from yurecheck.ext import solids
from yurecheck.ext.arrays import Floats, Values, floats

QUADS = ((0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3))
FACES: tuple[Triangle, ...] = tuple(
    triangle for first, second, third, fourth in QUADS for triangle in ((first, second, third), (first, third, fourth))
)


def body(seed: int, count: int) -> tuple[Floats, list[Values]]:
    drawn = random.Random(seed)
    corners = np.array([[x, y, z] for x in (-1.0, 1.0) for y in (-1.0, 1.0) for z in (-1.0, 1.0)])
    boxes: list[Floats] = []
    for _ in range(count):
        half = np.array([drawn.uniform(0.1, 0.5) for _ in range(3)])
        first, second = drawn.uniform(-3.0, 3.0), drawn.uniform(-3.0, 3.0)
        level = [[math.cos(first), math.sin(first), 0.0], [-math.sin(first), math.cos(first), 0.0], [0.0, 0.0, 1.0]]
        tilt = [[1.0, 0.0, 0.0], [0.0, math.cos(second), math.sin(second)], [0.0, -math.sin(second), math.cos(second)]]
        moved = np.array([drawn.uniform(-0.6, 0.6) for _ in range(3)])
        boxes.append(floats(corners * half @ np.array(level) @ np.array(tilt) + moved))
    parts: list[Values] = [np.array(FACES, dtype=np.float64) + 8 * number for number in range(count)]
    return np.concatenate(boxes), parts


def scattered(seed: int, count: int) -> Floats:
    drawn = random.Random(seed)
    return np.array([[drawn.uniform(-1.0, 1.0) for _ in range(3)] for _ in range(count)])


def slowly(points: Floats, vertices: Floats, parts: list[Values]) -> Floats:
    return np.max(np.stack([solids.depths(points, vertices, part) for part in parts]), axis=0)


@pytest.mark.parametrize("seed", range(10))
def test_最も深い値は_全部の殻と全部の点の総当たりと同じ_重なる殻の中の点も(seed: int) -> None:
    vertices, parts = body(seed, 12)
    points = scattered(seed, 3000)
    wanted = slowly(points, vertices, parts)
    inside = sum((solids.depths(points, vertices, part) > 0.0).astype(np.int64) for part in parts)
    assert np.count_nonzero(inside == 0) > 100
    assert np.count_nonzero(inside == 1) > 100
    assert np.count_nonzero(inside > 1) > 10
    assert solids.innermost(points, vertices, parts).tobytes() == wanted.tobytes()


def test_殻の中の点は正_外の点は最も近い殻までの負の距離() -> None:
    corners = np.array([[x, y, z] for x in (-1.0, 1.0) for y in (-1.0, 1.0) for z in (-1.0, 1.0)])
    vertices = np.concatenate([corners, corners + np.array([5.0, 0.0, 0.0])])
    parts: list[Values] = [np.array(FACES) + 8 * number for number in range(2)]
    points = np.array([[0.25, 0.0, 0.0], [5.0, 0.0, 0.5], [3.5, 0.0, 0.0], [0.0, -3.0, 0.0]])
    assert solids.innermost(points, vertices, parts).tolist() == pytest.approx([0.75, 0.5, -0.5, -2.0])


def test_箱の外の点には内外を尋ねない_殻の数だけ全部の点を調べると遅い(monkeypatch: pytest.MonkeyPatch) -> None:
    vertices, parts = body(3, 12)
    points = scattered(3, 3000)
    asked: list[int] = []
    whole = solids.within

    def counted(near: Floats, corners: Floats, faces: solids.Corners) -> solids.Marks:
        asked.append(len(near))
        return whole(near, corners, faces)

    monkeypatch.setattr(solids, "within", counted)
    solids.innermost(points, vertices, parts)
    boxes = [vertices[part.astype(np.int64).ravel()] for part in parts]
    wanted = [
        np.count_nonzero(((points >= box.min(axis=0)) & (points <= box.max(axis=0))).all(axis=1)) for box in boxes
    ]
    assert asked == [count for count in wanted if count]
    assert sum(asked) < len(points) * len(parts) / 5


def test_どの殻の箱にも入らない点は_遠い距離のまま() -> None:
    vertices, parts = body(1, 4)
    far = np.array([[9.0, 9.0, 9.0], [-7.0, 0.0, 0.0]])
    found = solids.innermost(far, vertices, parts)
    squared = igl.point_mesh_squared_distance(far, vertices, np.concatenate(parts).astype(np.int64))[0]
    assert found.tolist() == (-np.sqrt(squared)).tolist()
