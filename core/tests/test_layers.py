import ast
import math
import random
from collections.abc import Sequence
from dataclasses import replace
from fractions import Fraction
from itertools import combinations, permutations, product
from pathlib import Path

import pytest
from yurecheck.assets.shell import Triangle
from yurecheck.ext import arrays, meshes
from yurecheck.ext.arrays import Values
from yurecheck.metrics import layers
from yurecheck.metrics.layers import Contact, Layer
from yurecheck.trace.canonical import Vector
from yurecheck.trace.manifest import Rejected

type Exact = tuple[Fraction, Fraction, Fraction]
type Corner3 = tuple[Exact, Exact, Exact]

QUADS = ((0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3))
FACES: tuple[Triangle, ...] = tuple(
    triangle for first, second, third, fourth in QUADS for triangle in ((first, second, third), (first, third, fourth))
)
SQUARE: tuple[Triangle, ...] = ((0, 2, 1), (0, 3, 2))
SPACING = 0.05


def moving(*frames: Sequence[Vector]) -> Values:
    return arrays.of([[list(point) for point in frame] for frame in frames], "<f8")


def flat(points: Sequence[Vector]) -> Values:
    return arrays.of([list(point) for point in points], "<f8")


def numbered(triangles: Sequence[Triangle]) -> Values:
    return arrays.of([[float(corner) for corner in triangle] for triangle in triangles], "<f8")


def plate(height: float, reach: float = 1.0, shift: float = 0.0) -> tuple[Vector, ...]:
    return (
        (shift - reach, height, -reach),
        (shift + reach, height, -reach),
        (shift + reach, height, reach),
        (shift - reach, height, reach),
    )


def wall(low: float, high: float, reach: float = 0.5) -> tuple[Vector, ...]:
    return ((0.1, low, -reach), (0.1, low, reach), (0.1, high, reach), (0.1, high, -reach))


def box(half: float, center: Vector = (0.0, 0.0, 0.0)) -> tuple[Vector, ...]:
    return tuple(
        (center[0] + x * half, center[1] + y * half, center[2] + z * half) for x, y, z in product((-1.0, 1.0), repeat=3)
    )


def layer(name: str, order: int, triangles: tuple[Triangle, ...], *frames: Sequence[Vector]) -> Layer:
    return Layer(name, order, moving(*frames), triangles)


def only(found: tuple[Contact, ...]) -> Contact:
    (single,) = found
    return single


def test_離れた平行な板は交差0_近さを貫通に数えない() -> None:
    lower, upper = layer("下", 0, SQUARE, plate(0.0)), layer("上", 1, SQUARE, plate(0.001))
    assert layers.interlayer((lower, upper), SPACING) == (Contact("下", "上", (0,), (0.0,), 0.0, 0, 0.0, 0),)


def test_貫通する2層は_交差の組と面積の割合と最悪の刻みを出し_時間の割合は全刻みの面積で割る() -> None:
    body = layer("体", 0, SQUARE, *[plate(0.0)] * 3)
    cloth = layer("布", 1, ((0, 1, 2),), wall(0.1, 1.1), wall(-0.25, 0.75), wall(-0.5, 1.5))
    found = only(layers.interlayer((cloth, body), SPACING))
    assert (found.inner, found.outer) == ("体", "布")
    assert found.counts == (0, 2, 2)
    assert found.shares == (0.0, 1.0, 1.0)
    assert found.share == pytest.approx((0.5 + 1.0) / (0.5 + 0.5 + 1.0))
    assert found.frame == 1
    assert found.deepest_m == pytest.approx(0.5)
    assert found.deepest_frame == 2


def test_交差に関わる面積は交差した外側の三角形だけを数える() -> None:
    body = layer("体", 0, SQUARE, plate(0.0))
    points = (*wall(-0.1, 0.1), *plate(0.5, 0.5), *plate(0.6, 0.5))
    faces = tuple((a + shift, b + shift, c + shift) for shift in (0, 4, 8) for a, b, c in SQUARE)
    found = only(layers.interlayer((body, layer("布", 1, faces, points)), SPACING))
    assert found.counts == (3,)
    assert found.share == pytest.approx(0.2 / 2.2)


def test_閉じた内側の層は殻の中の深さを測り_面と交わらず丸ごと沈んだ布も見つける() -> None:
    body = layer("体", 0, FACES, box(0.5), box(0.5))
    cloth = layer("布", 1, SQUARE, plate(0.8, 0.1), plate(0.2, 0.1))
    found = only(layers.interlayer((body, cloth), SPACING))
    assert found.counts == (0, 0)
    assert found.deepest_m == pytest.approx(0.3)
    assert found.deepest_frame == 1


def test_開いた内側の層は面の向きで裏へ抜けた深さを測り_縁の外へ張り出した点は数えない() -> None:
    body = layer("体", 0, SQUARE, plate(0.0))
    for shift, wanted in ((0.0, 0.2), (3.0, 0.0), (1.25, 0.0)):
        cloth = layer("布", 1, SQUARE, plate(-0.2, 0.2, shift))
        assert only(layers.interlayer((body, cloth), SPACING)).deepest_m == pytest.approx(wanted)
    corner = layer("布", 1, SQUARE, tuple((x + 1.5, y, z + 1.5) for x, y, z in plate(-0.2, 0.2)))
    assert only(layers.interlayer((body, corner), SPACING)).deepest_m == 0.0
    turned = layer("体", 0, tuple((a, c, b) for a, b, c in SQUARE), plate(0.0))
    above = layer("布", 1, SQUARE, plate(0.2, 0.2))
    assert only(layers.interlayer((turned, above), SPACING)).deepest_m == pytest.approx(0.2)


def grid(count: int, corner: Vector) -> tuple[tuple[Vector, ...], tuple[Triangle, ...]]:
    points = tuple((corner[0] + x, corner[1], corner[2] + z) for x in range(count + 1) for z in range(count + 1))
    faces = tuple(
        face
        for x, z in product(range(count), repeat=2)
        for here in (x * (count + 1) + z,)
        for face in ((here, here + 1, here + count + 1), (here + 1, here + count + 2, here + count + 1))
    )
    return points, faces


def test_原点から離れた開いた面でも_面の内側の点は全部の深さを出し_縁の外の点だけを除く() -> None:
    points, faces = grid(4, (5.0, 2.0, -3.0))
    loose_end = len(points)
    inner = meshes.sheet(
        flat((*points, (50.0, 0.0, 0.0), (51.0, 0.0, 0.0), (52.0, 0.0, 0.0))),
        numbered((*faces, (loose_end, loose_end + 1, loose_end + 2))),
    )
    within = [(5.0 + x / 4, 1.8, -3.0 + z / 4) for x, z in product(range(1, 16), repeat=2)]
    ends = (-1.0, 0.3, 1.0, 2.0, 3.7, 5.0)
    beyond = [(5.0 + x, 1.8, -3.0 + z) for x, z in product(ends, repeat=2) if not (0 < x < 4 and 0 < z < 4)]
    assert arrays.numbers(meshes.sunken(inner, flat(within), ())) == pytest.approx((0.2,) * len(within))
    assert arrays.numbers(meshes.sunken(inner, flat(beyond), ())) == (0.0,) * len(beyond)


def test_縁の頂点が内側の辺だけを持つ三角形で見つかっても_縁の外と数える() -> None:
    points = ((0.0, 0.0, 0.0), (-0.4, 0.0, -1.0), (-0.1, 0.0, -1.0), (0.1, 0.0, -1.0), (0.4, 0.0, -1.0))
    for faces in permutations(((0, 3, 2), (0, 2, 1), (0, 4, 3))):
        inner = meshes.sheet(flat(points), numbered(faces))
        found = arrays.numbers(meshes.sunken(inner, flat([(0.0, -0.2, 0.5), (0.0, -0.2, -0.5)]), ()))
        assert found == pytest.approx((0.0, 0.2))


def test_候補の組は近い三角形だけに絞る_大きな面を総当たりにしない() -> None:
    points, ranked = grid(24, (0.0, 0.0, 0.0))
    faces = random.Random(7).sample(ranked, len(ranked))
    found = meshes.sheet(flat(points), numbered(faces))
    size = 1 << len(faces).bit_length()
    whole = meshes.tree(found.walls, size)
    left, _ = meshes.candidates(whole, whole, False)
    assert len(left) < 20 * len(faces)
    wide = [
        max(high[0] - low[0], high[2] - low[2])
        for low, high in zip(arrays.triples(whole.lows[6]), arrays.triples(whole.highs[6]), strict=True)
        if math.isfinite(low[0])
    ]
    assert len(wide) > 30
    assert max(wide) < 8.0


def test_大きな布の面の途中だけが沈む深さも測る_頂点だけを見ない() -> None:
    body = layer("体", 0, FACES, box(0.1))
    found = only(layers.interlayer((body, layer("布", 1, SQUARE, plate(0.04))), 0.02))
    assert found.counts[0] > 0
    assert found.deepest_m == pytest.approx(0.06)


def test_縫い目で頂点が分かれた閉じた殻も_毎刻み同じ位置なら閉じた殻として測る() -> None:
    corners = tuple(corner for face in FACES for corner in face)
    split = tuple((3 * index, 3 * index + 1, 3 * index + 2) for index in range(len(FACES)))
    body = layer("体", 0, split, tuple(box(0.5)[corner] for corner in corners))
    cloth = layer("布", 0, SQUARE, plate(0.1, 0.1))
    pairs = [("体", "布")]
    assert only(layers.interlayer((body, cloth), SPACING, pairs)).deepest_m == pytest.approx(0.4)
    pinched = replace(body, triangles=(*split, (0, 0, 1)))
    assert only(layers.interlayer((pinched, cloth), SPACING, pairs)).deepest_m == pytest.approx(0.4)
    opened = replace(body, triangles=split[1:])
    assert only(layers.interlayer((opened, cloth), SPACING, pairs)).deepest_m is None


def test_順の違う組だけを内側から外側へ並べ_同じ順の層は指定したときだけ比べる() -> None:
    skin, left, right, coat = (
        layer(name, order, SQUARE, plate(height))
        for name, order, height in (("肌", 0, 0.0), ("髪1", 1, 0.3), ("髪2", 1, 0.2), ("上着", 2, 0.5))
    )
    every = layers.interlayer((coat, left, skin, right), SPACING)
    assert {(found.inner, found.outer) for found in every} == {
        ("肌", "髪1"),
        ("肌", "髪2"),
        ("肌", "上着"),
        ("髪1", "上着"),
        ("髪2", "上着"),
    }
    chosen = only(layers.interlayer((skin, left, right), SPACING, [("髪1", "髪2")]))
    assert (chosen.inner, chosen.outer, chosen.deepest_m, chosen.deepest_frame) == ("髪1", "髪2", None, None)
    solid = layer("髪3", 1, FACES, box(0.5))
    assert only(layers.interlayer((solid, left), SPACING, [("髪3", "髪1")])).deepest_m == pytest.approx(0.2)


def test_層の組と形の誤りは測らずに直し方を出す() -> None:
    low, high, same = (layer(name, order, SQUARE, plate(0.0)) for name, order in (("a", 0), ("b", 1), ("c", 1)))
    longer = layer("b", 1, SQUARE, plate(0.0), plate(0.0))
    broken = layer("b", 1, SQUARE, ((math.nan, 0.0, 0.0), *plate(0.0)[1:]))
    inward = layer("b", 1, tuple((a, c, b) for a, b, c in FACES), box(0.5))
    outside = layer("b", 1, ((0, 1, 4),), plate(0.0))
    collapsed = layer("b", 1, SQUARE, [(0.0, 0.0, 0.0)] * 4)
    empty = layer("b", 1, (), plate(0.0))
    thin = Layer("b", 1, flat(plate(0.0)), SQUARE)
    over = layer("d", 2, SQUARE, plate(0.0))
    pairs: list[tuple[str, str]] = []
    for given, spacing, chosen, wanted in (
        ((low, low), SPACING, pairs, "同じ名前の層がある。直し方: "),
        ((high, same), SPACING, pairs, "順の違う層の組が無い。直し方: "),
        ((low, high), 0.0, pairs, r"面の点の間隔が 0\.0 で、正の有限の値でない。直し方: "),
        ((low, high), math.inf, pairs, "面の点の間隔が inf で、正の有限の値でない。直し方: "),
        ((low, high), math.nan, pairs, "面の点の間隔が nan で、正の有限の値でない。直し方: "),
        ((low, high), SPACING, [("a", "x")], "層の組 a と x を比べられない。直し方: "),
        ((low, high), SPACING, [("a", "a")], "層の組 a と a を比べられない。直し方: "),
        ((low, high), SPACING, [("b", "a")], "層の組 b と a の順が逆。直し方: "),
        ((high, same), SPACING, [("b", "c"), ("c", "b")], "同じ層の組が 2 回ある。直し方: "),
        ((low, longer), SPACING, pairs, "層ごとに刻みの数が違う。直し方: "),
        ((low, broken), SPACING, pairs, "層 b の頂点に有限でない値がある。直し方: "),
        ((inward, over), SPACING, pairs, "層 b: 評価殻 0 の面が内側を向いている。直し方: "),
        ((low, outside), SPACING, pairs, "三角形の頂点の番号が 0 から 3 の整数でない。直し方: "),
        ((low, collapsed), SPACING, pairs, "層 b の刻み 0: 面積のある三角形が無い。直し方: "),
        ((low, empty), SPACING, pairs, r"三角形の形が \(0,\) で、.*直し方: "),
        ((low, thin), SPACING, pairs, r"層 b の頂点の形が \(4, 3\) で、\(刻み, 頂点, 3\) と違う。直し方: "),
    ):
        with pytest.raises(Rejected, match=wanted):
            layers.interlayer(given, spacing, chosen)


def ribbon(angles: Sequence[float], length: float = 1.0) -> tuple[Vector, ...]:
    x, y, heading = 0.0, 0.0, 0.0
    points: list[Vector] = [(x, y, 0.0), (x, y, 1.0)]
    for angle in angles:
        heading += math.radians(angle)
        x, y = x + length * math.cos(heading), y + length * math.sin(heading)
        points += [(x, y, 0.0), (x, y, 1.0)]
    return tuple(points)


def strip(count: int) -> tuple[Triangle, ...]:
    return tuple(
        face
        for index in range(count)
        for face in ((2 * index, 2 * index + 2, 2 * index + 1), (2 * index + 1, 2 * index + 2, 2 * index + 3))
    )


STRAIGHT = ribbon((0.0, 0.0, 0.0, 0.0))
CROSSED = ribbon((0.0, 135.0, 135.0, 0.0))


def test_帯が折れて自分を突き抜けた刻みだけ自己交差を数え_つながった隣の三角形は数えない() -> None:
    bent = ribbon((0.0, 60.0, -90.0, 60.0))
    found = layers.self_intersection(layer("帯", 0, strip(4), STRAIGHT, CROSSED, bent, STRAIGHT))
    assert found.counts[0] == found.counts[2] == found.counts[3] == 0
    assert found.counts[1] == 3
    assert found.shares == pytest.approx((0.0, 0.5, 0.0, 0.0))
    assert (found.worst, found.mean, found.frame) == (pytest.approx(0.5), pytest.approx(0.125), 1)


def test_自己交差の割合は関わった三角形の面積の割合_関わらない面で薄まる() -> None:
    points = (*CROSSED, *plate(5.0, 1.0))
    faces = (*strip(4), *((a + 10, b + 10, c + 10) for a, b, c in SQUARE))
    found = meshes.folded(meshes.sheet(flat(points), numbered(faces)))
    assert found.pairs == ((0, 4), (0, 5), (1, 5))
    assert found.count == 4
    assert found.area_m2 == pytest.approx(2.0)
    assert found.share == pytest.approx(2.0 / 8.0)


def test_縫い目で分かれた頂点は毎刻み同じ位置なら隣とみなし_離れる刻みがあれば別の頂点とみなす() -> None:
    faces: tuple[Triangle, ...] = ((0, 2, 1), (3, 4, 5))
    joined = ((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0), (1.0, 0.0, 1.0))
    opened = (*joined[:3], *((x + 1.0, y, z) for x, y, z in joined[3:]))
    assert layers.self_intersection(layer("布", 0, faces, joined, joined)).counts == (0, 0)
    assert layers.self_intersection(layer("布", 0, faces, joined, opened)).counts == (1, 0)


def test_つぶれた三角形は交差に数えず_残りの三角形で測る() -> None:
    lower = meshes.sheet(flat(plate(0.0)), numbered(SQUARE))
    points = (*wall(-0.5, 0.5), (0.0, -1.0, 0.0), (0.0, 0.0, 0.0), (0.0, 1.0, 0.0))
    found = meshes.crossed(lower, meshes.sheet(flat(points), numbered(((0, 1, 2), (4, 5, 6)))), None, ())
    assert found.pairs == ((0, 0), (1, 0))
    assert found.share == pytest.approx(1.0)


def test_不正な配列は計算の入口でも拒む() -> None:
    good, faces = flat(plate(0.0)), numbered(SQUARE)
    for points, corners, wanted in (
        (moving(plate(0.0)), faces, "頂点の形が .* と違う。直し方: "),
        (arrays.of([[0.0, 1.0]] * 4, "<f8"), faces, "頂点の形が .* と違う。直し方: "),
        (flat([(math.inf, 0.0, 0.0)] * 4), faces, "頂点に有限でない値がある。直し方: "),
        (good, arrays.rows(faces, 0, 0), r"三角形の形が \(0, 3\) で、.*直し方: "),
        (good, arrays.of([[0.0, 1.0]], "<f8"), "三角形の形が .* と違う。直し方: "),
        (good, numbered([(0, 1, 4)]), "三角形の頂点の番号が 0 から 3 の整数でない。直し方: "),
        (good, numbered([(-1, 1, 2)]), "三角形の頂点の番号が 0 から 3 の整数でない。直し方: "),
        (good, arrays.of([[0.0, 1.0, 1.5]], "<f8"), "三角形の頂点の番号が 0 から 3 の整数でない。直し方: "),
        (good, arrays.of([[0.0, 1.0, math.nan]], "<f8"), "三角形の頂点の番号が 0 から 3 の整数でない。直し方: "),
    ):
        with pytest.raises(Rejected, match=wanted):
            meshes.sheet(points, corners)


def test_自己交差も形の違う頂点と有限でない頂点と刻みの無い頂点を拒む() -> None:
    sound = layer("布", 0, SQUARE, plate(0.0))
    for vertices, wanted in (
        (flat(plate(0.0)), "層 布 の頂点の形が .* と違う。直し方: "),
        (arrays.rows(sound.vertices, 0, 0), r"層 布 の頂点の形が \(0, 4, 3\) で、.*直し方: "),
        (moving(((math.nan, 0.0, 0.0), *plate(0.0)[1:])), "層 布 の頂点に有限でない値がある。直し方: "),
    ):
        with pytest.raises(Rejected, match=wanted):
            layers.self_intersection(replace(sound, vertices=vertices))


def minus(first: Exact, second: Exact) -> Exact:
    return (first[0] - second[0], first[1] - second[1], first[2] - second[2])


def cross(first: Exact, second: Exact) -> Exact:
    return (
        first[1] * second[2] - first[2] * second[1],
        first[2] * second[0] - first[0] * second[2],
        first[0] * second[1] - first[1] * second[0],
    )


def dot(first: Exact, second: Exact) -> Fraction:
    return first[0] * second[0] + first[1] * second[1] + first[2] * second[2]


def normal(face: Corner3) -> Exact:
    return cross(minus(face[1], face[0]), minus(face[2], face[0]))


def holds(face: Corner3, point: Exact) -> bool:
    up = normal(face)
    return all(
        dot(cross(minus(face[(index + 1) % 3], face[index]), minus(point, face[index])), up) >= 0 for index in range(3)
    )


def segments_meet(a: Exact, b: Exact, c: Exact, d: Exact, up: Exact) -> bool:
    def side(start: Exact, stop: Exact, point: Exact) -> Fraction:
        return dot(cross(minus(stop, start), minus(point, start)), up)

    if any(max(a[axis], b[axis]) < min(c[axis], d[axis]) for axis in range(3)):
        return False
    if any(max(c[axis], d[axis]) < min(a[axis], b[axis]) for axis in range(3)):
        return False
    return side(a, b, c) * side(a, b, d) <= 0 and side(c, d, a) * side(c, d, b) <= 0


def pierces(start: Exact, stop: Exact, face: Corner3) -> bool:
    up = normal(face)
    here, there = dot(up, minus(start, face[0])), dot(up, minus(stop, face[0]))
    if here * there > 0:
        return False
    if here == there == 0:
        return (
            holds(face, start)
            or holds(face, stop)
            or any(segments_meet(start, stop, face[index], face[(index + 1) % 3], up) for index in range(3))
        )
    share = here / (here - there)
    along = minus(stop, start)
    return holds(face, (start[0] + share * along[0], start[1] + share * along[1], start[2] + share * along[2]))


def meets(first: Corner3, second: Corner3) -> bool:
    return any(
        pierces(one[index], one[(index + 1) % 3], other)
        for one, other in ((first, second), (second, first))
        for index in range(3)
    )


def exact(points: Sequence[Vector], face: Triangle) -> Corner3:
    first, second, third = (
        (Fraction(points[corner][0]), Fraction(points[corner][1]), Fraction(points[corner][2])) for corner in face
    )
    return first, second, third


def scattered(draw: random.Random, count: int, reach: float, grid: int | None) -> tuple[Vector, ...]:
    def spot(center: float) -> float:
        value = center + draw.uniform(-reach, reach)
        return value if grid is None else round(value * grid) / grid

    points: list[Vector] = []
    for _ in range(count):
        x, y, z = draw.random(), draw.random(), draw.random()
        points += [(spot(x), spot(y), spot(z)) for _ in range(3)]
    return tuple(points)


def loose(points: Sequence[Vector]) -> tuple[Triangle, ...]:
    faces = ((index, index + 1, index + 2) for index in range(0, len(points), 3))
    return tuple(face for face in faces if any(part != 0 for part in normal(exact(points, face))))


@pytest.mark.parametrize(("seed", "reach", "grid"), [(1, 0.3, None), (2, 0.35, None), (3, 0.3, 4), (4, 0.5, 2)])
def test_交差の組は有理数で総当たりした参照と全部一致する_枝刈りと接触と同じ平面の重なりを含む(
    seed: int, reach: float, grid: int | None
) -> None:
    draw = random.Random(seed)
    ours, theirs = scattered(draw, 45, reach, grid), scattered(draw, 30, reach, grid)
    first, second = loose(ours), loose(theirs)
    slowly = tuple(
        (left, right)
        for left, one in enumerate(first)
        for right, other in enumerate(second)
        if meets(exact(ours, one), exact(theirs, other))
    )
    assert 20 < len(slowly) < len(first) * len(second)
    inner, outer = meshes.sheet(flat(ours), numbered(first)), meshes.sheet(flat(theirs), numbered(second))
    assert meshes.crossed(inner, outer, None, ()).pairs == slowly
    assert meshes.crossed(outer, inner, None, ()).pairs == tuple(sorted((right, left) for left, right in slowly))


@pytest.mark.parametrize("seed", [5, 6])
def test_自己交差の組も総当たりと一致し_頂点を1つでも共有する組は含まない(seed: int) -> None:
    draw = random.Random(seed)
    points = tuple((draw.random(), draw.random(), draw.random()) for _ in range(24))
    faces: list[Triangle] = []
    for _ in range(50):
        first, second, third = draw.sample(range(24), 3)
        faces.append((first, second, third))
    slowly = tuple(
        (left, right)
        for (left, one), (right, other) in combinations(enumerate(faces), 2)
        if not set(one) & set(other) and meets(exact(points, one), exact(points, other))
    )
    assert len(slowly) > 20
    assert meshes.folded(meshes.sheet(flat(points), numbered(faces))).pairs == slowly


def test_まとめて確かめる数より候補が多くても全部の組を返す(monkeypatch: pytest.MonkeyPatch) -> None:
    lower, upper = meshes.sheet(flat(plate(0.0)), numbered(SQUARE)), meshes.sheet(flat(wall(-1, 1)), numbered(SQUARE))
    whole = meshes.crossed(lower, upper, None, ()).pairs
    monkeypatch.setattr(meshes, "BATCH", 1)
    assert whole == ((0, 0), (0, 1), (1, 0))
    assert meshes.crossed(lower, upper, None, ()).pairs == whole


CORE = Path(__file__).resolve().parents[1]


def imported(path: Path) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found |= {entry.name for entry in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            found |= {node.module, *(f"{node.module}.{entry.name}" for entry in node.names)}
    return found


def test_指標と判定と取り込みは参照の計算を間接にも読まず_数値の計算を直接読まない() -> None:
    folders = ("metrics", "judge", "intake")
    starts = {
        f"yurecheck.{folder}.{path.stem}" for folder in folders for path in (CORE / "yurecheck" / folder).glob("*.py")
    }
    assert {"yurecheck.metrics.layers", "yurecheck.judge.promises", "yurecheck.intake.remote"} <= starts
    tied: set[str] = set()
    for start in starts:
        seen: set[str] = set()
        waiting = {start}
        while waiting:
            name = waiting.pop()
            seen.add(name)
            path = CORE / f"{name.replace('.', '/')}.py"
            read = imported(path) if path.is_file() else set[str]()
            assert name != start or not {found.partition(".")[0] for found in read} & {"numpy", "igl"}
            waiting |= {found for found in read if found.startswith("yurecheck.")} - seen
        assert start != "yurecheck.metrics.layers" or "yurecheck.ext.meshes" in seen
        if any(name.startswith("yurecheck.ruler") for name in seen):
            tied.add(start)
    assert tied <= {"yurecheck.judge.deform"}
