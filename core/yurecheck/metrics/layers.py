import math
from collections.abc import Sequence
from dataclasses import dataclass

from yurecheck.assets import shell
from yurecheck.assets.shell import Triangle
from yurecheck.ext import arrays, meshes, solids
from yurecheck.ext.arrays import Values
from yurecheck.ext.meshes import Crossed, Sheet
from yurecheck.metrics import penetration
from yurecheck.trace.canonical import Vector
from yurecheck.trace.manifest import Rejected


@dataclass(frozen=True)
class Layer:
    name: str
    order: int
    vertices: Values
    triangles: tuple[Triangle, ...]


@dataclass(frozen=True)
class Contact:
    inner: str
    outer: str
    counts: tuple[int, ...]
    shares: tuple[float, ...]
    share: float
    frame: int
    deepest_m: float | None
    deepest_frame: int | None


@dataclass(frozen=True)
class Folding:
    counts: tuple[int, ...]
    shares: tuple[float, ...]
    worst: float
    mean: float
    frame: int


def checked(layer: Layer) -> None:
    found = arrays.shape(layer.vertices)
    if len(found) != 3 or found[0] == 0 or found[2] != 3:
        raise Rejected(f"層 {layer.name} の頂点の形が {found} で、(刻み, 頂点, 3) と違う。直し方: 毎刻みの頂点を渡す")
    if arrays.nonfinite(layer.vertices):
        raise Rejected(
            f"層 {layer.name} の頂点に有限でない値がある。直し方: 層①の非有限で先に不合格にし、交差は測らない"
        )


def faces(layer: Layer) -> Values:
    return arrays.of(penetration.corners(layer.triangles), "<f8")


def sheets(layer: Layer, corners: Values) -> list[Sheet]:
    found: list[Sheet] = []
    for index in range(arrays.shape(layer.vertices)[0]):
        try:
            found.append(meshes.sheet(arrays.frame(layer.vertices, index), corners))
        except Rejected as error:
            raise Rejected(f"層 {layer.name} の刻み {index}: {error}") from error
    return found


def rest(layer: Layer) -> tuple[Vector, ...]:
    return arrays.path(arrays.frame(layer.vertices, 0).reshape(-1, 1, 3), 0)


def triples(corners: Values) -> tuple[Triangle, ...]:
    whole = [(int(first), int(second), int(third)) for first, second, third in arrays.triples(corners)]
    return tuple(found for found in whole if len(set(found)) == 3)


def shells(layer: Layer, corners: Values) -> list[Values]:
    for candidate in (layer.triangles, triples(corners)):
        if candidate and all(shell.closed(group) for group in shell.groups(candidate)):
            try:
                found = shell.shells(rest(layer), candidate)
            except Rejected as error:
                raise Rejected(f"層 {layer.name}: {error}") from error
            return [arrays.of(penetration.corners(part.triangles), "<f8") for part in found]
    return []


def ordered(layers: Sequence[Layer], pairs: Sequence[tuple[str, str]]) -> list[tuple[Layer, Layer]]:
    known = {layer.name: layer for layer in layers}
    if len(known) != len(layers):
        raise Rejected("同じ名前の層がある。直し方: 層ごとに違う名前を付ける")
    if not pairs:
        found = [(inner, outer) for inner in layers for outer in layers if inner.order < outer.order]
        if not found:
            raise Rejected("順の違う層の組が無い。直し方: 内側ほど小さい順を付けるか、比べる層の組を名前で指定する")
        return found
    for first, second in pairs:
        if first not in known or second not in known or first == second:
            raise Rejected(f"層の組 {first} と {second} を比べられない。直し方: 渡した層のうち、違う 2 つの名前を書く")
        if known[first].order > known[second].order:
            raise Rejected(f"層の組 {first} と {second} の順が逆。直し方: 内側(順の小さい層)を先に書く")
    if len({frozenset(pair) for pair in pairs}) != len(pairs):
        raise Rejected("同じ層の組が 2 回ある。直し方: 1 つの組は 1 回だけ書く")
    return [(known[first], known[second]) for first, second in pairs]


def peak(values: Sequence[float]) -> int:
    return max(range(len(values)), key=lambda index: values[index])


def contact(inner: Layer, outer: Layer, spacing: float) -> Contact:
    around, over = meshes.welded(inner.vertices, faces(inner)), faces(outer)
    inside, outside = sheets(inner, around), sheets(outer, over)
    parts = shells(inner, around)
    directed = bool(parts) or inner.order < outer.order
    found = shell.samples(rest(outer), outer.triangles, spacing)
    places, shares = penetration.corners(found.corners), [list(row) for row in found.shares]
    places += [[float(corner)] * 3 for corner in sorted({corner for face in outer.triangles for corner in face})]
    shares += [[1.0, 0.0, 0.0]] * (len(places) - len(shares))
    spots, weights = arrays.of(places, "<f8"), arrays.of(shares, "<f8")

    def crossed(index: int) -> Crossed:
        asked = solids.blended(outside[index].points, spots, weights) if directed else None
        return meshes.crossed(inside[index], outside[index], asked, parts)

    ticks = [crossed(index) for index in range(len(inside))]
    portions = tuple(tick.share for tick in ticks)
    whole = math.fsum(math.fsum(arrays.numbers(one.areas)) for one in outside)
    depths = [tick.deepest_m for tick in ticks if tick.deepest_m is not None]
    deepest = peak(depths) if depths else None
    return Contact(
        inner.name,
        outer.name,
        tuple(len(tick.pairs) for tick in ticks),
        portions,
        math.fsum(tick.area_m2 for tick in ticks) / whole,
        peak(portions),
        None if deepest is None else depths[deepest],
        deepest,
    )


def interlayer(layers: Sequence[Layer], spacing: float, pairs: Sequence[tuple[str, str]] = ()) -> tuple[Contact, ...]:
    if not 0.0 < spacing < math.inf:
        raise Rejected(f"面の点の間隔が {spacing} で、正の有限の値でない。直し方: 間隔を m で渡す")
    chosen = ordered(layers, pairs)
    for layer in layers:
        checked(layer)
    if len({arrays.shape(layer.vertices)[0] for layer in layers}) != 1:
        raise Rejected("層ごとに刻みの数が違う。直し方: 同じ実行の、同じ刻みの頂点を渡す")
    return tuple(contact(inner, outer, spacing) for inner, outer in chosen)


def self_intersection(layer: Layer) -> Folding:
    checked(layer)
    ticks = [meshes.folded(found) for found in sheets(layer, meshes.welded(layer.vertices, faces(layer)))]
    shares = tuple(tick.share for tick in ticks)
    frame = peak(shares)
    return Folding(
        tuple(len(tick.pairs) for tick in ticks), shares, shares[frame], math.fsum(shares) / len(shares), frame
    )
