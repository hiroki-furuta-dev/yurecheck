import itertools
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


@pytest.mark.parametrize("seed", range(6))
def test_食い込んだ深さは_全部の殻と全部の点の総当たりを0で切った値と同じ(seed: int) -> None:
    vertices, parts = body(seed, 12)
    points = scattered(seed, 6000)
    wanted = np.maximum(slowly(points, vertices, parts), 0.0)
    assert np.count_nonzero(wanted > 0.0) > 100
    assert solids.sunk(points, vertices, [solids.solid(part) for part in parts]).tobytes() == wanted.tobytes()


def bent(rings: int, around: int) -> tuple[Floats, Values]:
    rows = [
        [
            math.cos(turn) * wide * (1.0 + 0.4 * math.sin(3.0 * turn)),
            2.0 * ring / (rings - 1) - 1.0,
            math.sin(turn) * wide + 0.5 * math.cos(4.0 * ring / rings),
        ]
        for ring in range(rings)
        for wide in [0.3 + 0.2 * math.sin(5.0 * ring / rings)]
        for turn in (math.tau * step / around for step in range(around))
    ]
    faces: list[Triangle] = []
    for ring, step in itertools.product(range(rings - 1), range(around)):
        first, second = ring * around + step, ring * around + (step + 1) % around
        faces += [(first, first + around, second), (second, first + around, second + around)]
    bottom, top = len(rows), len(rows) + 1
    rows += [[0.0, -1.0, 0.5], [0.0, 1.0, 0.5 * math.cos(4.0 * (rings - 1) / rings)]]
    for step in range(around):
        after = (step + 1) % around
        faces += [(bottom, step, after), (top, (rings - 1) * around + after, (rings - 1) * around + step)]
    return np.array(rows), np.array(faces)


def test_格子でまとめて決めた内外は_1点ずつ尋ねた内外と同じで_尋ねる点は半分より少ない(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    vertices, faces = bent(40, 32)
    part = solids.solid(faces)
    drawn = np.random.default_rng(5)
    low, high = vertices.min(axis=0), vertices.max(axis=0)
    points = floats(low + (high - low) * drawn.random((20000, 3)))
    wanted = solids.within(points, vertices[part.corners], part.faces)
    assert 2000 < np.count_nonzero(wanted) < 18000
    asked: list[int] = []
    whole = solids.within

    def counted(near: Floats, corners: Floats, corners_of: solids.Corners) -> solids.Marks:
        asked.append(len(near))
        return whole(near, corners, corners_of)

    monkeypatch.setattr(solids, "within", counted)
    assert solids.held(points, vertices[part.corners], part.faces).tolist() == wanted.tolist()
    assert len(asked) == 1
    assert asked[0] < len(points) / 2


def test_面の通る升目は_面の上の点の升目を全部含む() -> None:
    vertices, faces = bent(12, 9)
    part = solids.solid(faces)
    low, count = vertices.min(axis=0), 11
    size = floats((vertices.max(axis=0) - low) / count)
    marks = solids.crossed(low, size, count, vertices[part.corners], part.faces)
    shares = np.random.default_rng(2).dirichlet((1.0, 1.0, 1.0), (len(faces), 200))
    corners = vertices[faces.astype(np.int64)]
    spots = floats(np.sum(shares[:, :, :, None] * corners[:, None, :, :], axis=2)).reshape(-1, 3)
    cells = np.clip(np.floor((spots - low) / size), 0, count - 1).astype(np.int64)
    assert marks[cells[:, 0], cells[:, 1], cells[:, 2]].all()
    assert 0 < np.count_nonzero(~marks) < marks.size


def test_殻の頂点だけを抜き出しても_面は同じ頂点を指す() -> None:
    part = np.array([[7, 3, 9], [9, 3, 12]])
    found = solids.solid(part)
    assert found.corners.tolist() == [3, 7, 9, 12]
    assert found.corners[found.faces].tolist() == part.tolist()
