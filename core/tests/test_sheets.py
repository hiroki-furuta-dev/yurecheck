import math
import os
from collections.abc import Iterator

import pytest
from yurecheck.ext import arrays
from yurecheck.ext.arrays import Values
from yurecheck.render import drawing, sheets
from yurecheck.render.drawing import Camera, Image, Model, Part
from yurecheck.trace.canonical import FRONT, LEFT
from yurecheck.trace.manifest import Rejected

CAMERAS = tuple(Camera(toward, (0.0, 0.0, 0.0), 4.0, 16, 16) for toward in (FRONT, LEFT))
MODEL = drawing.gathered([Part(((0, 1, 2),), (1.0, 0.0, 0.0)), Part(((3, 4, 5),), (0.0, 1.0, 0.0))])
FLAT = ((-1.0, -1.0, 0.0), (1.0, -1.0, 0.5), (0.0, 1.0, 0.0))


def moved(count: int, side: float) -> Values:
    rows = [[[x + side + 0.1 * frame, y, z + side] for x, y, z in FLAT] for frame in range(count)]
    return arrays.of(rows, "<f8")


def frames(bodies: Values, cloths: Values) -> Iterator[Values]:
    for index in range(arrays.shape(bodies)[0]):
        yield arrays.join([arrays.frame(bodies, index), arrays.frame(cloths, index)])


def serial(bodies: Values, cloths: Values) -> list[Image]:
    return [drawing.sheet(points, MODEL, CAMERAS) for points in frames(bodies, cloths)]


def test_分けて描いても_1枚ずつ描いた絵と同じ物が同じ順で出る(monkeypatch: pytest.MonkeyPatch) -> None:
    bodies, cloths = moved(9, 0.0), moved(9, 0.5)
    wanted = serial(bodies, cloths)
    assert len({image.pixels for image in wanted}) == 9
    parts = [Part(((0, 1, 2),), (1.0, 0.0, 0.0)), Part(((3, 4, 5),), (0.0, 1.0, 0.0))]
    first = next(frames(bodies, cloths))
    assert wanted[0] == drawing.beside([drawing.draw(first, parts, camera) for camera in CAMERAS])
    assert list(sheets.film(bodies, cloths, MODEL, CAMERAS)) == wanted
    told: list[int] = []
    whole = sheets.spread

    def counted(points: Iterator[Values], model: Model, cameras: tuple[Camera, ...], count: int) -> Iterator[Image]:
        told.append(count)
        return whole(points, model, cameras, count)

    monkeypatch.setattr(sheets, "spread", counted)
    monkeypatch.setattr(sheets, "SHARE", 9 * 2 * 16 * 16 // 2)
    monkeypatch.setattr(os, "cpu_count", lambda: 4)
    assert list(sheets.film(bodies, cloths, MODEL, CAMERAS)) == wanted
    assert told == [2]


def test_先に渡す刻みの数は決まった数まで_全部の絵をためない_途中でやめても止まる() -> None:
    taken: list[int] = []

    def fed() -> Iterator[Values]:
        for number, points in enumerate(frames(moved(9, 0.0), moved(9, 0.5))):
            taken.append(number)
            yield points

    images = sheets.spread(fed(), MODEL, CAMERAS, 1)
    next(images)
    assert taken == [0, 1]
    next(images)
    assert taken == [0, 1, 2]
    images.close()
    assert list(images) == []


def test_分けた先で拒んだ理由も_そのまま届く() -> None:
    broken = arrays.of([[[math.nan, 0.0, 0.0]] * 6], "<f8")
    with pytest.raises(Rejected, match="有限でない値がある。直し方: "):
        list(sheets.spread(iter([arrays.frame(broken, 0)]), MODEL, CAMERAS, 1))


def test_描く画素が少なければ分けない_多ければ芯の数と上限まで() -> None:
    wide = (Camera(FRONT, (0.0, 0.0, 0.0), 1.0, 1000, 500), Camera(LEFT, (0.0, 0.0, 0.0), 1.0, 1000, 500))
    assert [sheets.workers(count, wide, 64) for count in (0, 1, 39, 40, 60, 100, 9999)] == [1, 1, 1, 2, 3, 5, 8]
    assert sheets.workers(9999, wide, 3) == 3
