import math
from collections.abc import Sequence

import pytest
from yurecheck.ext import arrays, pixels
from yurecheck.ext.arrays import Values
from yurecheck.render import drawing
from yurecheck.render.drawing import Camera, Color, Image, Part
from yurecheck.trace.canonical import FRONT, LEFT, UP, Vector
from yurecheck.trace.manifest import Rejected

RED: Color = (1.0, 0.0, 0.0)
GREEN: Color = (0.0, 1.0, 0.0)
SQUARE = ((0, 1, 2), (0, 2, 3))
SIZE = 8
CAMERA = Camera(FRONT, (0.0, 0.0, 0.0), 8.0, SIZE, SIZE)
EMPTY = (237, 237, 237)
FACING = 0.5 + 0.5 * math.sqrt(0.48)


def square(left: float, low: float, right: float, high: float, depth: float) -> list[Vector]:
    return [(left, low, depth), (right, low, depth), (right, high, depth), (left, high, depth)]


def placed(points: Sequence[Vector]) -> Values:
    return arrays.of([list(point) for point in points], "<f8")


def pixel(image: Image, across: int, down: int) -> tuple[int, ...]:
    start = 3 * (down * image.width + across)
    return tuple(image.pixels[start : start + 3])


def shown(value: float) -> int:
    return round(255.0 * value)


def test_正方形は決まった画素だけを塗る_1m_が1画素のカメラ() -> None:
    image = drawing.draw(placed(square(-2.0, 1.0, 1.0, 3.0, 0.0)), [Part(SQUARE, RED)], CAMERA)
    red = (shown(FACING), 0, 0)
    for down in range(SIZE):
        for across in range(SIZE):
            wanted = red if 2 <= across < 5 and 1 <= down < 3 else EMPTY
            assert pixel(image, across, down) == wanted, (across, down)


def test_画素の半分を覆う面は背景と半々に混ざる_縦横2倍で描いて縮める() -> None:
    image = drawing.draw(placed(square(0.0, 0.0, 0.5, 1.0, 0.0)), [Part(SQUARE, RED)], CAMERA)
    assert pixel(image, 4, 3) == (shown((FACING + 0.93) / 2.0), shown(0.93 / 2.0), shown(0.93 / 2.0))


def test_手前の面が奥の面を隠す_面の並び順に依らない() -> None:
    near, far = square(-2.0, -2.0, 2.0, 2.0, 1.0), square(-3.0, -3.0, 3.0, 3.0, -1.0)
    behind = tuple((first + 4, second + 4, third + 4) for first, second, third in SQUARE)
    points = placed([*near, *far])
    parts = [Part(SQUARE, RED), Part(behind, GREEN)]
    image = drawing.draw(points, parts, CAMERA)
    assert pixel(image, 4, 4) == (shown(FACING), 0, 0)
    assert pixel(image, 1, 4) == (0, shown(FACING), 0)
    assert drawing.draw(points, parts[::-1], CAMERA) == image


def test_斜めに交わる面は深さの順が入れ替わる所で切り替わる_頂点の深さだけで決めない() -> None:
    slanted: list[Vector] = [(-4.0, -4.0, -4.0), (4.0, -4.0, 4.0), (4.0, 4.0, 4.0), (-4.0, 4.0, -4.0)]
    behind = tuple((first + 4, second + 4, third + 4) for first, second, third in SQUARE)
    points = placed([*square(-4.0, -4.0, 4.0, 4.0, 0.0), *slanted])
    image = drawing.draw(points, [Part(SQUARE, RED), Part(behind, GREEN)], CAMERA)
    assert [pixel(image, across, 4)[1] == 0 for across in range(SIZE)] == [True] * 4 + [False] * 4


def test_辺を共有する面の間に隙間が出ない_扇を細かく回しても() -> None:
    count, width = 97, 64
    rim = [
        (30.0 * math.cos(2.0 * math.pi * step / count), 30.0 * math.sin(2.0 * math.pi * step / count), 0.0)
        for step in range(count)
    ]
    points = placed([(0.137, -0.211, 0.0), *rim])
    fan = arrays.of([[0.0, 1.0 + step, 1.0 + (step + 1) % count] for step in range(count)], "<f8")
    seen = pixels.painted(pixels.spread(points, 1.0, width, width), fan, width, width)
    covered = set(arrays.numbers(seen.places))
    inside = {
        down * width + across
        for down in range(width)
        for across in range(width)
        if math.hypot(across + 0.5 - 32.0, down + 0.5 - 32.0) < 29.9
    }
    assert inside <= covered


def test_束の境で絵が変わらない_1度に塗る点を減らす(monkeypatch: pytest.MonkeyPatch) -> None:
    near, far = square(-2.0, -2.0, 2.0, 2.0, 1.0), square(-3.0, -3.0, 3.0, 3.0, -1.0)
    behind = tuple((first + 4, second + 4, third + 4) for first, second, third in SQUARE)
    parts = [Part(SQUARE, RED), Part(behind, GREEN)]
    whole = drawing.draw(placed([*near, *far]), parts, CAMERA)
    monkeypatch.setattr(pixels, "BATCH", 1)
    assert drawing.draw(placed([*near, *far]), parts, CAMERA) == whole


def test_画面の外にはみ出す面は見える所だけを塗る() -> None:
    image = drawing.draw(placed(square(-20.0, -20.0, 0.0, 20.0, 0.0)), [Part(SQUARE, RED)], CAMERA)
    assert [pixel(image, across, 0) != EMPTY for across in range(SIZE)] == [True] * 4 + [False] * 4


def test_画面の右と下にはみ出す面が反対の端に回り込まない() -> None:
    image = drawing.draw(placed(square(2.0, -20.0, 20.0, -2.0, 0.0)), [Part(SQUARE, RED)], CAMERA)
    painted = {(across, down) for down in range(SIZE) for across in range(SIZE) if pixel(image, across, down) != EMPTY}
    assert painted == {(6, 6), (7, 6), (6, 7), (7, 7)}


def test_カメラの中心に置いた点が画面の真ん中に写る_中心を引き忘れない() -> None:
    camera = Camera(FRONT, (10.0, 20.0, 30.0), 8.0, SIZE, SIZE)
    moved = drawing.draw(placed(square(8.0, 21.0, 11.0, 23.0, 30.0)), [Part(SQUARE, RED)], camera)
    assert moved == drawing.draw(placed(square(-2.0, 1.0, 1.0, 3.0, 0.0)), [Part(SQUARE, RED)], CAMERA)


def test_調べる範囲は面を囲む画素だけ_広いと遅くなる() -> None:
    points = placed([(2.0, 3.0, 0.0), (4.0, 3.0, 0.0), (2.0, 6.0, 0.0)])
    found = pixels.boxes(points, arrays.of([[0.0, 1.0, 2.0]], "<f8"), SIZE, SIZE)
    assert arrays.numbers(found.lows) == (2.0, 3.0)
    assert arrays.numbers(found.sizes) == (2.0, 3.0)


def test_1度に塗る点は上限までまとめる_上限を超える面は1枚ずつ(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pixels, "BATCH", 8)
    points = placed([(0.0, 0.0, 0.0), (2.0, 0.0, 0.0), (0.0, 2.0, 0.0), (4.0, 0.0, 0.0), (0.0, 4.0, 0.0)])
    small, large = [0.0, 1.0, 2.0], [0.0, 3.0, 4.0]
    found = pixels.boxes(points, arrays.of([small, small, small, large, small], "<f8"), SIZE, SIZE)
    assert [arrays.numbers(picked) for picked in pixels.batches(found)] == [(0.0, 1.0), (2.0,), (3.0,), (4.0,)]


def test_つぶれた面と画面の外の面は何も塗らない() -> None:
    line: list[Vector] = [(-1.0, 0.0, 0.0), (0.0, 0.0, 0.0), (1.0, 0.0, 0.0)]
    outside: list[Vector] = [(50.0, 0.0, 0.0), (51.0, 0.0, 0.0), (50.0, 1.0, 0.0)]
    image = drawing.draw(placed([*line, *outside]), [Part(((0, 1, 2), (3, 4, 5)), RED)], CAMERA)
    assert image.pixels == bytes(EMPTY) * SIZE * SIZE


def test_光に向いた面は背いた面より明るい_裏返しの面も同じ明るさ() -> None:
    up: list[Vector] = [(-4.0, 0.0, 4.0), (4.0, 0.0, 4.0), (4.0, 4.0, 0.0), (-4.0, 4.0, 0.0)]
    down: list[Vector] = [(-4.0, -4.0, 0.0), (4.0, -4.0, 0.0), (4.0, 0.0, 4.0), (-4.0, 0.0, 4.0)]
    turned = tuple((first, third, second) for first, second, third in SQUARE)
    bright, dim = (drawing.draw(placed(points), [Part(SQUARE, RED)], CAMERA) for points in (up, down))
    assert pixel(bright, 4, 2)[0] == shown(0.5 + 0.5 * (0.6 + math.sqrt(0.48)) / math.sqrt(2.0))
    assert pixel(dim, 4, 5)[0] == shown(0.5 + 0.5 * (math.sqrt(0.48) - 0.6) / math.sqrt(2.0))
    assert drawing.draw(placed(up), [Part(turned, RED)], CAMERA) == bright


def test_正面と側面と背面で左右と前後が正しく入れ替わる_人の左は正面の画面の右() -> None:
    marks: list[Vector] = [(3.0, 0.0, 0.0), (0.0, 3.0, 0.0), (0.0, 0.0, 3.0)]
    points = placed([corner for x, y, z in marks for corner in around(x, y, z)])
    faces = [tuple((4 * n + first, 4 * n + second, 4 * n + third) for first, second, third in FLAT) for n in range(3)]
    parts = [Part(faces[0], RED), Part(faces[1], GREEN), Part(faces[2], (0.0, 0.0, 1.0))]
    front, side, back = (
        drawing.draw(points, parts, Camera(toward, (0.0, 0.0, 0.0), 8.0, SIZE, SIZE))
        for toward in (FRONT, LEFT, drawing.BACK)
    )
    assert strongest(front, 6, 3) == 0
    assert strongest(back, 1, 3) == 0
    assert strongest(side, 1, 3) == 2
    assert strongest(front, 4, 0) == strongest(side, 4, 0) == strongest(back, 4, 0) == 1


FLAT = ((0, 1, 2), (0, 1, 3), (0, 2, 3), (1, 2, 3))


def around(x: float, y: float, z: float) -> list[Vector]:
    return [
        (x + 1.0, y + 1.0, z + 1.0),
        (x - 1.0, y - 1.0, z + 1.0),
        (x - 1.0, y + 1.0, z - 1.0),
        (x + 1.0, y - 1.0, z - 1.0),
    ]


def strongest(image: Image, across: int, down: int) -> int:
    found = pixel(image, across, down)
    assert found != EMPTY
    return found.index(max(found))


def test_画角は体の通る範囲に余白を足して決まる_縦長の画面では横幅に合わせる() -> None:
    body = arrays.of([[[-1.0, 0.0, 0.0], [1.0, 2.0, 0.5]], [[0.0, 0.0, 0.0], [3.0, 1.0, 0.5]]], "<f8")
    square_view = drawing.framed(body, 0.5, FRONT, 100, 100)
    assert square_view == Camera(FRONT, (1.0, 1.0, 0.25), 5.0, 100, 100)
    assert drawing.framed(body, 0.5, FRONT, 50, 100).tall_m == pytest.approx(10.0)
    assert drawing.framed(body, 0.5, LEFT, 100, 100) == Camera(LEFT, (1.0, 1.0, 0.25), 3.0, 100, 100)


def test_3つの向きの画角はどれも体を全部入れる_正面と側面と背面の順() -> None:
    body = arrays.of([[[-1.0, 0.0, -0.25], [1.0, 2.0, 0.5]]], "<f8")
    found = drawing.views(body, 0.25, 50, 100)
    assert [camera.toward for camera in found] == [FRONT, LEFT, drawing.BACK]
    assert {camera.center for camera in found} == {(0.0, 1.0, 0.125)}
    assert [camera.tall_m for camera in found] == [5.0, 2.5, 5.0]


def test_画像を横に並べると行ごとにつながる() -> None:
    one, other = Image(1, 2, bytes(range(6))), Image(2, 2, bytes(range(10, 22)))
    joined = drawing.beside([one, other])
    assert (joined.width, joined.height) == (3, 2)
    assert joined.pixels == bytes([0, 1, 2, *range(10, 16), 3, 4, 5, *range(16, 22)])


def test_高さの違う画像は並べない() -> None:
    with pytest.raises(Rejected, match="高さがそろっていない"):
        drawing.beside([Image(1, 1, bytes(3)), Image(1, 2, bytes(6))])


@pytest.mark.parametrize("broken", [math.nan, math.inf])
def test_有限でない頂点は描かずに拒む_壊れた軌跡を良く見せない(broken: float) -> None:
    points = placed([(broken, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)])
    with pytest.raises(Rejected, match="有限でない"):
        drawing.draw(points, [Part(((0, 1, 2),), RED)], CAMERA)
    with pytest.raises(Rejected, match="有限でない"):
        drawing.framed(points, 0.0, FRONT, SIZE, SIZE)


def test_頂点の無い体からは画角を決めない() -> None:
    with pytest.raises(Rejected, match="体の頂点が無い"):
        drawing.framed(arrays.of([[[0.0, 0.0, 0.0]]], "<f8")[:0], 0.0, FRONT, SIZE, SIZE)


def test_光の向きは長さ1で上と手前から当たる() -> None:
    assert math.hypot(*drawing.LIGHT) == pytest.approx(1.0)
    assert drawing.LIGHT[1] > 0.0
    assert drawing.LIGHT[2] > 0.0
    assert UP == (0.0, 1.0, 0.0)
