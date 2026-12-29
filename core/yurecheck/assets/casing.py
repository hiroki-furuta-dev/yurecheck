import itertools
import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from yurecheck.assets import avatar, shell
from yurecheck.assets.avatar import Avatar
from yurecheck.assets.shell import Triangle
from yurecheck.ext import arrays
from yurecheck.ext.arrays import Floats, Groups, Values
from yurecheck.ruler.bone import Rigid
from yurecheck.trace.canonical import Vector
from yurecheck.trace.manifest import Rejected

WELD_M = 1e-5
CELL_M = 1e-3
FLAT_M3 = 1e-12
SWAYING = 0.5

type Side = tuple[int, int]


@dataclass(frozen=True)
class Cover:
    sources: tuple[tuple[int, ...], ...]
    added: tuple[tuple[int, ...], ...]
    rest: tuple[Vector, ...]
    triangles: tuple[Triangle, ...]


@dataclass(frozen=True)
class Track:
    base: Groups
    lids: Groups


@dataclass(frozen=True)
class Casing:
    cover: Cover
    holes: tuple[int, ...]
    turned: int
    flat: int


def triangle(corners: Iterable[int]) -> Triangle:
    first, second, third = corners
    return (first, second, third)


def gathered(found: Avatar, placed: Sequence[Rigid]) -> Values:
    return avatar.wrapped(avatar.fitted(found.worn), placed)


def split(found: Avatar) -> tuple[list[Triangle], list[Triangle]]:
    swaying = {index for strand in found.strands for index in strand.bones}
    body: list[Triangle] = []
    cloth: list[Triangle] = []
    start = 0
    for piece in found.worn:
        marks = arrays.of([float(index in swaying) for index in piece.bones], "<f8")
        shares = arrays.numbers(arrays.owned(marks, piece.joints, piece.weights))
        for row in arrays.triples(piece.triangles):
            corners = [int(corner) for corner in row]
            side = cloth if math.fsum(shares[corner] for corner in corners) / 3.0 > SWAYING else body
            side.append(triangle(corner + start for corner in corners))
        start += len(shares)
    return body, cloth


def welded(points: Sequence[Vector], used: Iterable[int]) -> dict[int, int]:
    cells: dict[tuple[int, ...], list[int]] = {}
    owners: dict[int, int] = {}
    for index in used:
        point = points[index]
        around = [{math.floor((value - WELD_M) / CELL_M), math.floor((value + WELD_M) / CELL_M)} for value in point]
        near = [
            other
            for cell in itertools.product(*around)
            for other in cells.get(cell, ())
            if math.dist(points[other], point) <= WELD_M
        ]
        owners[index] = min(near, default=index)
        if not near:
            cells.setdefault(tuple(math.floor(value / CELL_M) for value in point), []).append(index)
    return owners


def mates(faces: Sequence[Triangle]) -> dict[Side, Side]:
    sides: dict[tuple[int, int], list[Side]] = {}
    for number, face in enumerate(faces):
        for turn, edge in enumerate(shell.edges(face)):
            sides.setdefault(edge, []).append((number, turn))
    facing = [(ahead, sides.get((end, start), [])) for (start, end), ahead in sides.items() if start < end]
    parts: dict[int, int] = {}
    for ahead, behind in facing:
        if len(ahead) == len(behind) == 1:
            parts[shell.top(parts, ahead[0][0])] = shell.top(parts, behind[0][0])
    found: dict[Side, Side] = {}
    for ahead, behind in facing:
        left = list(behind)
        for same in (True, False):
            for one in ahead:
                other = next(
                    (side for side in left if not same or shell.top(parts, side[0]) == shell.top(parts, one[0])),
                    None,
                )
                if one not in found and other is not None:
                    left.remove(other)
                    found[one], found[other] = other, one
    return found


def umbrellas(count: int, pairs: Mapping[Side, Side]) -> list[int]:
    above: dict[int, int] = {}
    for (one, turn), (other, back) in pairs.items():
        above[shell.top(above, 3 * one + turn)] = shell.top(above, 3 * other + (back + 1) % 3)
    return [shell.top(above, corner) for corner in range(3 * count)]


def rims(faces: Sequence[Triangle], pairs: Mapping[Side, Side]) -> list[list[int]]:
    after = {
        end: start
        for number, face in enumerate(faces)
        for turn, (start, end) in enumerate(shell.edges(face))
        if (number, turn) not in pairs
    }
    found: list[list[int]] = []
    while after:
        first, corner = after.popitem()
        loop = [first]
        while corner != first:
            loop.append(corner)
            corner = after.pop(corner)
        found.append(loop)
    return found


def vectors(points: Values) -> tuple[Vector, ...]:
    return tuple((x, y, z) for x, y, z in arrays.triples(points))


def tracked(sources: Sequence[Sequence[int]], added: Sequence[Sequence[int]]) -> Track:
    return Track(arrays.grouped(sources), arrays.grouped(added))


def posed(track: Track, points: Values) -> Floats:
    base = arrays.averages(points, track.base)
    return arrays.floats(arrays.join([base, arrays.averages(base, track.lids)]))


def enclosed(points: Values, given: Sequence[Triangle]) -> Casing:
    owners = welded(vectors(points), sorted({corner for face in given for corner in face}))
    kept = [face for face in given if len({owners[corner] for corner in face}) == 3]
    pairs = mates([triangle(owners[corner] for corner in face) for face in kept])
    tops = umbrellas(len(kept), pairs)
    numbers = {corner: number for number, corner in enumerate(dict.fromkeys(tops))}
    sources: list[list[int]] = [[] for _ in numbers]
    for corner, source in enumerate(itertools.chain.from_iterable(kept)):
        sources[numbers[tops[corner]]].append(source)
    faces = [triangle(numbers[corner] for corner in found) for found in itertools.batched(tops, 3)]
    added = [tuple(loop) for loop in rims(faces, pairs)]
    for number, loop in enumerate(added):
        faces.extend((start, end, len(sources) + number) for start, end in itertools.pairwise((*loop, loop[0])))
    whole = tuple(tuple(sorted(set(found))) for found in sources)
    spots = vectors(posed(tracked(whole, added), points))
    sizes = [(shell.volume(spots, part), part) for part in shell.groups(faces)]
    solid = [
        face if size > 0.0 else (face[0], face[2], face[1])
        for size, part in sizes
        if abs(size) > FLAT_M3
        for face in part
    ]
    used = {corner for face in solid for corner in face}
    holes = tuple(len(loop) for number, loop in enumerate(added) if len(sources) + number in used)
    return Casing(
        Cover(whole, tuple(added), spots, tuple(solid)),
        holes,
        sum(size < -FLAT_M3 for size, _ in sizes),
        sum(abs(size) <= FLAT_M3 for size, _ in sizes),
    )


def draped(points: Values, given: Sequence[Triangle]) -> Cover:
    used = sorted({corner for face in given for corner in face})
    numbers = {corner: number for number, corner in enumerate(used)}
    sources = tuple((corner,) for corner in used)
    faces = tuple(triangle(numbers[corner] for corner in face) for face in given)
    return Cover(sources, (), vectors(posed(tracked(sources, ()), points)), faces)


def followed(cover: Cover, points: Values) -> Floats:
    return posed(tracked(cover.sources, cover.added), points)


def built(found: Avatar) -> tuple[Casing, Cover]:
    points = gathered(found, avatar.world(found, [node.rest for node in found.nodes]))
    if arrays.nonfinite(points):
        raise Rejected("rest の頂点に有限でない値がある。直し方: 頂点と行列を有限の数にして、書き出し直す")
    body, cloth = split(found)
    if not cloth:
        raise Rejected("揺れの面が無い。直し方: 揺れの鎖の骨に、重みの合計が 0.5 を超える面を付ける")
    casing = enclosed(points, body)
    if not casing.cover.triangles:
        raise Rejected("体の側に、体積のある面が無い。直し方: 揺れない骨に付いた、厚みのある体のメッシュを入れる")
    return casing, draped(points, cloth)
