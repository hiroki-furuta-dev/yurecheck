import math
import struct
import zlib
from dataclasses import replace
from pathlib import Path

import pytest
from yurecheck.assets.shell import Triangle
from yurecheck.ext import arrays
from yurecheck.metrics import penetration
from yurecheck.metrics.penetration import Surface
from yurecheck.render import drawing, heatmap
from yurecheck.render.drawing import Camera, Image, Part
from yurecheck.render.heatmap import Scene
from yurecheck.trace.canonical import FRONT, LEFT, Vector
from yurecheck.trace.manifest import Rejected

SIZE = (24, 24)
WIDE = 4 * SIZE[0]
SKIN = (0.9, 0.75, 0.65)
HAIR = (0.45, 0.33, 0.28)
CORNERS: tuple[Vector, ...] = (
    (-1.0, 0.0, -1.0),
    (1.0, 0.0, -1.0),
    (1.0, 2.0, -1.0),
    (-1.0, 2.0, -1.0),
    (-1.0, 0.0, 1.0),
    (1.0, 0.0, 1.0),
    (1.0, 2.0, 1.0),
    (-1.0, 2.0, 1.0),
)
BOX: tuple[Triangle, ...] = (
    (0, 2, 1),
    (0, 3, 2),
    (4, 5, 6),
    (4, 6, 7),
    (0, 1, 5),
    (0, 5, 4),
    (3, 7, 6),
    (3, 6, 2),
    (0, 4, 7),
    (0, 7, 3),
    (1, 2, 6),
    (1, 6, 5),
)
FLAPS: tuple[Triangle, ...] = ((0, 1, 2), (3, 4, 5))


def flaps(near: float) -> tuple[Vector, ...]:
    return (
        (-0.9, 0.2, near),
        (-0.1, 0.2, near),
        (-0.5, 1.8, near),
        (0.1, 0.2, 1.25),
        (0.9, 0.2, 1.25),
        (0.5, 1.8, 1.25),
    )


def scene(near: float = 0.75) -> Scene:
    body, cloth = (arrays.of([list(point) for point in points], "<f8") for points in (CORNERS, flaps(near)))
    return Scene(body, cloth, Part(BOX, SKIN), Part(FLAPS, HAIR))


def plain(found: Scene, cameras: tuple[Camera, ...]) -> Image:
    behind = tuple((first + 8, second + 8, third + 8) for first, second, third in FLAPS)
    model = drawing.gathered([found.skin, Part(behind, HAIR)])
    return drawing.sheet(arrays.join([found.body, found.cloth]), model, cameras)


def pixel(image: Image, across: int, down: int) -> tuple[int, ...]:
    start = 3 * (down * image.width + across)
    return tuple(image.pixels[start : start + 3])


def test_食い込みの無い場面は_通常の色で描いた絵と画素まで一致する() -> None:
    found = scene(1.25)
    close = heatmap.closeup(found, (0.0, 0.0), 0.25, *SIZE)
    assert (close.center, close.toward, close.tall_m) == ((0.0, 1.0, 1.25), FRONT, 0.75)
    wanted = plain(found, (*drawing.views(found.body, 0.25, *SIZE), close))
    assert (wanted.width, wanted.height) == (WIDE, SIZE[1])
    assert heatmap.sheet(found, (0.0, 0.0), 0.25, SIZE) == wanted
    assert heatmap.sheet(found, (0.002, -0.5), 0.25, SIZE, slack_m=0.002) == wanted
    assert heatmap.sheet(found, (0.0021, 0.0), 0.25, SIZE, slack_m=0.002) != wanted


def test_体の中に隠れた食い込みも赤く透けて見え_ほかの画素は変わらない() -> None:
    found = scene()
    camera = Camera(FRONT, (0.0, 1.0, 0.0), 2.0, 40, 40)
    before, after = plain(found, (camera,)), heatmap.drawn(found, (0.01, 0.0), (camera,))
    assert pixel(before, 10, 25)[1] > 100
    red, green, blue = pixel(after, 10, 25)
    assert red > 150
    assert (green, blue) == (0, 0)
    changed = {
        (across, down)
        for down in range(40)
        for across in range(40)
        if pixel(before, across, down) != pixel(after, across, down)
    }
    assert len(changed) > 100
    assert {across for across, _ in changed} <= set(range(20))
    assert pixel(after, 30, 25) == pixel(before, 30, 25)


def test_4つの向きのどれにも_食い込みの赤が写る() -> None:
    found = scene()
    turned = replace(found, cloth=arrays.of([[x + z / 2.0, y, z + x / 2.0] for x, y, z in flaps(0.75)], "<f8"))
    image = heatmap.sheet(turned, (0.02, 0.0), 0.25, SIZE)
    for view in range(4):
        dots = [pixel(image, view * SIZE[0] + across, down) for across in range(SIZE[0]) for down in range(SIZE[1])]
        assert sum(red > 90 and green == blue == 0 for red, green, blue in dots) > 5, view


def test_寄りは最も深い三角形の重心を_体の外側から見る() -> None:
    found = scene()
    side = replace(
        found, cloth=arrays.of([[0.5, 1.0 + step, 0.0] for step in (-0.5, 0.0, 0.5, -0.25, 0.0, 0.25)], "<f8")
    )
    camera = heatmap.closeup(side, (0.001, 0.003), 0.25, *SIZE)
    assert camera.center == pytest.approx((0.5, 1.0, 0.0))
    assert camera.toward == LEFT
    front = heatmap.closeup(found, (0.003, 0.001), 0.25, *SIZE)
    assert front.center == pytest.approx((-0.5, 2.2 / 3.0, 0.75))


def test_色は黄から橙を通って赤へ深さで変わり_上限の先は赤のまま() -> None:
    assert heatmap.tint(0.0, 0.01) == heatmap.YELLOW
    assert heatmap.tint(0.0025, 0.01) == pytest.approx((1.0, 0.7, 0.05))
    assert heatmap.tint(0.005, 0.01) == heatmap.ORANGE
    assert heatmap.tint(0.0075, 0.01) == pytest.approx((0.925, 0.25, 0.0))
    assert heatmap.tint(0.01, 0.01) == heatmap.tint(5.0, 0.01) == pytest.approx(heatmap.RED)
    assert heatmap.tint(0.01, 0.02) == heatmap.ORANGE


def unpacked(data: bytes) -> list[tuple[bytes, bytes]]:
    found: list[tuple[bytes, bytes]] = []
    place = 8
    while place < len(data):
        (size,) = struct.unpack(">I", data[place : place + 4])
        kind, body = data[place + 4 : place + 8], data[place + 8 : place + 8 + size]
        assert struct.unpack(">I", data[place + 8 + size : place + 12 + size]) == (zlib.crc32(kind + body),)
        found.append((kind, body))
        place += 12 + size
    return found


def test_PNGは標準の並びで_ほどくと元の画素に戻る(tmp_path: Path) -> None:
    image = Image(2, 3, bytes(range(18)))
    heatmap.write(image, tmp_path / "found.png")
    data = (tmp_path / "found.png").read_bytes()
    assert data[:8] == bytes((137, 80, 78, 71, 13, 10, 26, 10))
    chunks = unpacked(data)
    assert [kind for kind, _ in chunks] == [b"IHDR", b"IDAT", b"IEND"]
    assert struct.unpack(">IIBBBBB", chunks[0][1]) == (2, 3, 8, 2, 0, 0, 0)
    rows = zlib.decompress(chunks[1][1])
    assert [rows[start] for start in range(0, 21, 7)] == [0, 0, 0]
    assert b"".join(rows[start + 1 : start + 7] for start in range(0, 21, 7)) == image.pixels
    with pytest.raises(Rejected, match="書き出す画像が 5 バイト"):
        heatmap.png(Image(2, 1, bytes(5)))


@pytest.mark.parametrize(
    ("depths", "ceiling", "slack", "reason"),
    [
        ((0.0,), 0.01, 0.0, "深さが 1 個で、揺れの面の三角形 2 枚と違う"),
        ((0.0, 0.0, 0.5), 0.01, 0.0, "深さが 3 個で、揺れの面の三角形 2 枚と違う"),
        ((0.0, math.nan), 0.01, 0.0, "深さに有限でない値がある"),
        ((math.inf, 0.0), 0.01, 0.0, "深さに有限でない値がある"),
        ((0.0, 0.0), 0.0, 0.0, "色の上限 0.0 m"),
        ((0.0, 0.0), -0.01, 0.0, "色の上限 -0.01 m"),
        ((0.0, 0.0), math.inf, 0.0, "色の上限 inf m"),
        ((0.0, 0.0), 0.01, -0.001, "色を付け始める深さ -0.001 m"),
        ((0.0, 0.0), 0.01, math.nan, "色を付け始める深さ nan m"),
    ],
)
def test_合わない入力は描かずに断る(depths: tuple[float, ...], ceiling: float, slack: float, reason: str) -> None:
    with pytest.raises(Rejected, match=reason):
        heatmap.sheet(scene(), depths, 0.25, SIZE, ceiling, slack)
    with pytest.raises(Rejected, match=reason):
        heatmap.drawn(scene(), depths, (Camera(FRONT, (0.0, 1.0, 0.0), 2.0, 8, 8),), ceiling, slack)


@pytest.mark.parametrize("corner", [-1, 6])
def test_頂点に無い番号と有限でない頂点は断る_体の頂点を揺れの面と取り違えない(corner: int) -> None:
    found = scene()
    with pytest.raises(Rejected, match="揺れの面の三角形が、6 個の頂点に無い番号"):
        heatmap.sheet(replace(found, hair=Part(((0, 1, corner),), HAIR)), (0.0,), 0.25, SIZE)
    with pytest.raises(Rejected, match="体の三角形が、8 個の頂点に無い番号"):
        heatmap.sheet(replace(found, skin=Part(((0, 1, 8),), SKIN)), (0.0, 0.0), 0.25, SIZE)
    with pytest.raises(Rejected, match="有限でない値"):
        heatmap.sheet(scene(math.nan), (0.0, 0.0), 0.25, SIZE)


def test_三角形ごとの深さは_殻の中へ入った分だけで最大は貫通の測定と一致する() -> None:
    body, cloth = Surface(CORNERS, BOX), Surface(flaps(1.25), FLAPS)
    bodies = arrays.stacked([arrays.floats(scene().body)] * 2)
    cloths = arrays.stacked([arrays.floats(scene(near).cloth) for near in (1.25, 0.75)])
    assert penetration.by_triangle(body, cloth, bodies, cloths, 0, 0.1) == (0.0, 0.0)
    depths = penetration.by_triangle(body, cloth, bodies, cloths, 1, 0.1)
    assert depths == pytest.approx((0.25, 0.0))
    found = penetration.dent(body, cloth, bodies, cloths, 0.1, 0.0)
    assert (found.frame, found.deepest_m) == (1, max(depths))
    sunk = replace(cloth, rest=flaps(0.875))
    assert penetration.by_triangle(body, sunk, bodies, cloths, 1, 0.1) == pytest.approx((0.125, 0.0))
    for frame in (-1, 2):
        with pytest.raises(Rejected, match=f"刻み {frame} が無い。直し方: 0〜1 の"):
            penetration.by_triangle(body, cloth, bodies, cloths, frame, 0.1)
