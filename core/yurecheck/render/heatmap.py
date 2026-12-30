import math
import struct
import zlib
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from yurecheck.assets.shell import Triangle
from yurecheck.ext import arrays, pixels
from yurecheck.ext.arrays import Values
from yurecheck.render import drawing, silhouette
from yurecheck.render.drawing import Camera, Color, Image, Part
from yurecheck.trace.manifest import Rejected

CEILING_M = 0.01
SLACK_M = 0.0
YELLOW: Color = (1.0, 0.9, 0.1)
ORANGE: Color = (1.0, 0.5, 0.0)
RED: Color = (0.85, 0.0, 0.0)
SIGNATURE = b"\x89PNG\r\n\x1a\n"
RGB = (8, 2, 0, 0, 0)
UNFILTERED = b"\0"


@dataclass(frozen=True)
class Scene:
    body: Values
    cloth: Values
    skin: Part
    hair: Part


def blend(start: Color, end: Color, share: float) -> Color:
    red, green, blue = (first + (last - first) * share for first, last in zip(start, end, strict=True))
    return (red, green, blue)


def tint(depth_m: float, ceiling_m: float) -> Color:
    place = 2.0 * min(depth_m / ceiling_m, 1.0)
    return blend(YELLOW, ORANGE, place) if place < 1.0 else blend(ORANGE, RED, place - 1.0)


def inside(name: str, points: Values, triangles: Sequence[Triangle]) -> None:
    count = arrays.shape(points)[0]
    if any(not 0 <= corner < count for triangle in triangles for corner in triangle):
        raise Rejected(
            f"{name}の三角形が、{count} 個の頂点に無い番号を指している。直し方: 頂点と三角形を同じメッシュから渡す"
        )


def confirm(scene: Scene, depths: Sequence[float], ceiling_m: float, slack_m: float) -> None:
    inside("体", scene.body, scene.skin.triangles)
    inside("揺れの面", scene.cloth, scene.hair.triangles)
    if len(depths) != len(scene.hair.triangles):
        raise Rejected(
            f"深さが {len(depths)} 個で、揺れの面の三角形 {len(scene.hair.triangles)} 枚と違う。"
            "直し方: 三角形と同じ順で、1枚に1つの深さを渡す"
        )
    if not all(map(math.isfinite, depths)):
        raise Rejected("深さに有限でない値がある。直し方: 層①の非有限で先に不合格にし、貫通の深さは描かない")
    if not (math.isfinite(ceiling_m) and ceiling_m > 0.0):
        raise Rejected(f"色の上限 {ceiling_m} m が正の有限の数でない。直し方: 赤にする深さをメートルで渡す")
    if not (math.isfinite(slack_m) and slack_m >= 0.0):
        raise Rejected(f"色を付け始める深さ {slack_m} m が 0 以上の有限の数でない。直し方: 0 以上をメートルで渡す")


def moved(triangles: Sequence[Triangle], start: int) -> tuple[Triangle, ...]:
    return tuple((first + start, second + start, third + start) for first, second, third in triangles)


def painted(scene: Scene, depths: Sequence[float], ceiling_m: float, slack_m: float) -> list[Part]:
    behind = arrays.shape(scene.body)[0]
    above = behind + arrays.shape(scene.cloth)[0]
    hair = scene.hair.triangles
    return [
        scene.skin,
        Part(moved(hair, behind), scene.hair.color),
        *(
            Part((triangle,), tint(depth, ceiling_m))
            for triangle, depth in zip(moved(hair, above), depths, strict=True)
            if depth > slack_m
        ),
    ]


def closeup(
    scene: Scene, depths: Sequence[float], margin_m: float, width: int, height: int, slack_m: float = SLACK_M
) -> Camera:
    deepest = max(range(len(depths)), key=lambda index: depths[index], default=None)
    around = drawing.middle(scene.body)
    if deepest is None or not depths[deepest] > slack_m:
        return drawing.close(around, drawing.middle(scene.cloth), margin_m, width, height)
    corners = [arrays.numbers(arrays.frame(scene.cloth, corner)) for corner in scene.hair.triangles[deepest]]
    across, up, along = (math.fsum(axis) / len(corners) for axis in zip(*corners, strict=True))
    return drawing.close(around, (across, up, along), margin_m, width, height)


def drawn(
    scene: Scene,
    depths: Sequence[float],
    cameras: Sequence[Camera],
    ceiling_m: float = CEILING_M,
    slack_m: float = SLACK_M,
) -> Image:
    confirm(scene, depths, ceiling_m, slack_m)
    model = drawing.gathered(painted(scene, depths, ceiling_m, slack_m))
    whole = arrays.join([scene.body, scene.cloth])
    found = arrays.bounds(whole)
    reach = 0.0 if found is None else 2.0 * math.dist(*found)
    return drawing.beside(
        [
            drawing.drawn(arrays.join([whole, pixels.lifted(scene.cloth, camera.toward, reach)]), model, camera)
            for camera in cameras
        ]
    )


def sheet(
    scene: Scene,
    depths: Sequence[float],
    margin_m: float,
    size: tuple[int, int],
    ceiling_m: float = CEILING_M,
    slack_m: float = SLACK_M,
) -> Image:
    confirm(scene, depths, ceiling_m, slack_m)
    around = drawing.views(scene.body, margin_m, *size)
    return drawn(scene, depths, (*around, closeup(scene, depths, margin_m, *size, slack_m)), ceiling_m, slack_m)


def chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def png(image: Image) -> bytes:
    found = silhouette.sized("書き出す画像", image)
    wide = 3 * found.width
    rows = b"".join(UNFILTERED + found.pixels[start : start + wide] for start in range(0, len(found.pixels), wide))
    return b"".join(
        (
            SIGNATURE,
            chunk(b"IHDR", struct.pack(">IIBBBBB", found.width, found.height, *RGB)),
            chunk(b"IDAT", zlib.compress(rows)),
            chunk(b"IEND", b""),
        )
    )


def write(image: Image, path: Path) -> None:
    path.write_bytes(png(image))
