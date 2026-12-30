import math
from collections.abc import Sequence
from dataclasses import dataclass

from yurecheck.assets.shell import Triangle
from yurecheck.ext import arrays, pixels
from yurecheck.ext.arrays import Values
from yurecheck.trace import canonical
from yurecheck.trace.canonical import FRONT, LEFT, UP, Vector
from yurecheck.trace.manifest import Rejected

FINE = 2
DARK = 0.5
EMPTY = 0.93
CLOSE = 3.0
LEVEL = 1e-6
LIGHT = (0.4, 0.6, math.sqrt(0.48))
BACK: Vector = (-FRONT[0], -FRONT[1], -FRONT[2])

type Color = tuple[float, float, float]


@dataclass(frozen=True)
class Part:
    triangles: tuple[Triangle, ...]
    color: Color


@dataclass(frozen=True)
class Model:
    corners: Values
    colors: Values


@dataclass(frozen=True)
class Camera:
    toward: Vector
    center: Vector
    tall_m: float
    width: int
    height: int


@dataclass(frozen=True)
class Image:
    width: int
    height: int
    pixels: bytes


def axes(toward: Vector) -> Values:
    return arrays.of([list(canonical.cross(UP, toward)), list(UP), list(toward)], "<f8")


def framed(body: Values, margin_m: float, toward: Vector, width: int, height: int) -> Camera:
    if arrays.nonfinite(body):
        raise Rejected("体の頂点に有限でない値がある。直し方: 層①の非有限で先に不合格にし、動画は描かない")
    turned = pixels.turned(body.reshape(-1, 3), axes(toward), arrays.of([0.0, 0.0, 0.0], "<f8"))
    found = arrays.bounds(turned)
    if found is None:
        raise Rejected("体の頂点が無い。直し方: 体のメッシュを渡す")
    low, high = found
    middle = [(first + last) / 2.0 for first, last in zip(low, high, strict=True)]
    rows = [canonical.cross(UP, toward), UP, toward]
    center = [math.fsum(middle[row] * rows[row][axis] for row in range(3)) for axis in range(3)]
    wide, tall = high[0] - low[0] + 2.0 * margin_m, high[1] - low[1] + 2.0 * margin_m
    return Camera(toward, (center[0], center[1], center[2]), max(tall, wide * height / width), width, height)


def gathered(parts: Sequence[Part]) -> Model:
    corners = [[float(corner) for corner in triangle] for part in parts for triangle in part.triangles]
    colors = [list(part.color) for part in parts for _ in part.triangles]
    return Model(arrays.of(corners, "<i8"), arrays.of(colors, "<f8"))


def draw(vertices: Values, parts: Sequence[Part], camera: Camera) -> Image:
    return drawn(vertices, gathered(parts), camera)


def drawn(vertices: Values, model: Model, camera: Camera) -> Image:
    if arrays.nonfinite(vertices):
        raise Rejected("描く頂点に有限でない値がある。直し方: 層①の非有限で先に不合格にし、動画は描かない")
    width, height = camera.width * FINE, camera.height * FINE
    placed = pixels.turned(vertices, axes(camera.toward), arrays.of(list(camera.center), "<f8"))
    seen = pixels.painted(pixels.spread(placed, height / camera.tall_m, width, height), model.corners, width, height)
    facing = pixels.normals(placed, model.corners)
    lit = pixels.lit(seen, model.corners, facing, model.colors, arrays.of(list(LIGHT), "<f8"), DARK)
    return Image(camera.width, camera.height, pixels.packed(seen, lit, EMPTY, width, height, FINE))


def beside(images: Sequence[Image]) -> Image:
    heights = {image.height for image in images}
    if len(heights) != 1:
        raise Rejected(f"並べる画像の高さがそろっていない: {sorted(heights)}。直し方: 同じ高さのカメラで描く")
    height = heights.pop()
    joined = b"".join(
        image.pixels[3 * image.width * row : 3 * image.width * (row + 1)] for row in range(height) for image in images
    )
    return Image(sum(image.width for image in images), height, joined)


def middle(points: Values) -> Vector:
    found = arrays.bounds(points)
    if found is None:
        raise Rejected("頂点が無い。直し方: 素材のメッシュを渡す")
    low, high = found
    return ((low[0] + high[0]) / 2.0, (low[1] + high[1]) / 2.0, (low[2] + high[2]) / 2.0)


def outward(start: Vector, end: Vector) -> Vector:
    across, along = end[0] - start[0], end[2] - start[2]
    reach = math.hypot(across, along)
    return FRONT if reach < LEVEL else (across / reach, 0.0, along / reach)


def close(around: Vector, center: Vector, length: float, width: int, height: int) -> Camera:
    return Camera(outward(around, center), center, CLOSE * length, width, height)


def views(body: Values, margin_m: float, width: int, height: int) -> tuple[Camera, ...]:
    return tuple(framed(body, margin_m, toward, width, height) for toward in (FRONT, LEFT, BACK))


def sheet(vertices: Values, model: Model, cameras: Sequence[Camera]) -> Image:
    return beside([drawn(vertices, model, camera) for camera in cameras])
