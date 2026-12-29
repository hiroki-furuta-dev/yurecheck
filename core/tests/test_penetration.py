import math
from collections.abc import Sequence

import pytest
from yurecheck.assets import shell
from yurecheck.assets.shell import Triangle
from yurecheck.ext import arrays, solids
from yurecheck.ext.arrays import Values
from yurecheck.metrics import penetration
from yurecheck.metrics.penetration import Surface
from yurecheck.trace.canonical import Vector
from yurecheck.trace.manifest import Rejected

QUADS = ((0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3))
FACES: tuple[Triangle, ...] = tuple(
    triangle for first, second, third, fourth in QUADS for triangle in ((first, second, third), (first, third, fourth))
)
SPACING = 0.02


def box(center: Vector, half: Vector) -> tuple[Vector, ...]:
    signs = (-1.0, 1.0)
    return tuple(
        (center[0] + x * half[0], center[1] + y * half[1], center[2] + z * half[2])
        for x in signs
        for y in signs
        for z in signs
    )


def joined(*parts: tuple[Vector, ...]) -> Surface:
    points = tuple(point for part in parts for point in part)
    faces = tuple(
        (first + 8 * number, second + 8 * number, third + 8 * number)
        for number in range(len(parts))
        for first, second, third in FACES
    )
    return Surface(points, faces)


def sheet(height: float, reach: float = 1.0) -> Surface:
    points = ((-reach, height, -reach), (reach, height, -reach), (0.0, height, reach))
    return Surface(points, ((0, 1, 2),))


def flowed(*frames: Sequence[Vector]) -> Values:
    return arrays.of([[list(point) for point in frame] for frame in frames], "<f4")


BODY = joined(box((0.0, 0.0, 0.0), (0.1, 0.1, 0.1)))


def test_箱の面は外向きに閉じている_ほかの試験の前提() -> None:
    assert shell.closed(FACES)
    assert shell.volume(BODY.rest, FACES) == pytest.approx(0.008)


def test_面の内側だけを横切る接触を深さつきで見つける_頂点だけを見ない() -> None:
    cloth = sheet(0.3)
    lowered = sheet(0.04)
    found = penetration.dent(
        BODY, cloth, flowed(BODY.rest, BODY.rest), flowed(cloth.rest, lowered.rest), SPACING, 0.001
    )
    assert found.frame == 1
    assert found.deepest_m == pytest.approx(0.06, abs=1e-6)
    assert found.place is not None
    x, height, z = found.place
    assert max(abs(x), abs(z)) < 0.04 + 1e-6
    assert height == pytest.approx(0.04)
    inside = 0.2 * 0.2 / 2.0
    assert found.share == pytest.approx(inside / 2.0, rel=0.05)
    corners = arrays.of([list(point) for point in lowered.rest], "<f8")
    around = arrays.of([list(point) for point in BODY.rest], "<f8")
    assert (
        max(arrays.numbers(solids.depths(corners, around, arrays.of([list(map(float, t)) for t in FACES], "<f8")))) < 0
    )


def test_深さの不足は面の点の間隔より小さい_間隔が測る細かさを決める() -> None:
    thin = joined(box((0.013, 0.0, 0.007), (0.02, 0.1, 0.02)))
    cloth, lowered = sheet(0.3), sheet(0.0)
    for spacing in (0.03, 0.01):
        found = penetration.dent(thin, cloth, flowed(thin.rest), flowed(lowered.rest), spacing, 0.001)
        assert 0.02 - spacing * 2.0 / 3.0 <= found.deepest_m <= 0.02 + 1e-6


def test_重なる殻は1つずつ測り最も深い値を採る_埋もれた面までの距離で浅く数えない() -> None:
    body = joined(box((0.0, 0.0, 0.0), (0.1, 0.1, 0.1)), box((0.15, 0.0, 0.0), (0.1, 0.05, 0.05)))
    cloth = joined(box((0.0, 0.5, 0.0), (0.001, 0.001, 0.001)))
    sunk = box((0.0495, 0.0, 0.0), (0.001, 0.001, 0.001))
    found = penetration.dent(body, cloth, flowed(body.rest), flowed(sunk), SPACING, 0.001)
    assert found.deepest_m == pytest.approx(0.0515, abs=5e-4)
    assert found.share == pytest.approx(1.0)


def test_restで食い込んでいる深さは貫通に数えない_素材の作りの食い込みを道具のせいにしない() -> None:
    cloth = sheet(0.07)
    still = penetration.dent(BODY, cloth, flowed(BODY.rest), flowed(cloth.rest), SPACING, 0.001)
    assert still.deepest_m == pytest.approx(0.0, abs=1e-6)
    assert still.share == 0.0
    deeper = penetration.dent(BODY, cloth, flowed(BODY.rest), flowed(sheet(0.05).rest), SPACING, 0.001)
    assert deeper.deepest_m == pytest.approx(0.02, abs=1e-6)


def test_体から離れた揺れの面は貫通0_近さを貫通に数えない() -> None:
    cloth = sheet(0.101)
    found = penetration.dent(BODY, cloth, flowed(BODY.rest), flowed(cloth.rest), SPACING, 0.0)
    assert (found.deepest_m, found.share) == (0.0, 0.0)


def test_穴のある殻と向きのそろわない殻と裏返しの殻は測らない_内側の点を外と数えない() -> None:
    turned: Triangle = (FACES[0][0], FACES[0][2], FACES[0][1])
    inward = tuple((first, third, second) for first, second, third in FACES)
    for faces, wanted in (
        (FACES[1:], "評価殻 0 が閉じていないか、面の向きがそろっていない。直し方: "),
        ((turned, *FACES[1:]), "評価殻 0 が閉じていないか、面の向きがそろっていない。直し方: "),
        ((*FACES, FACES[0]), "評価殻 0 が閉じていないか、面の向きがそろっていない。直し方: "),
        (inward, "評価殻 0 の面が内側を向いている。直し方: "),
        ((), "評価殻に三角形が無い。直し方: "),
    ):
        with pytest.raises(Rejected, match=wanted):
            shell.shells(BODY.rest, faces)


def test_つながっていない面は別の殻に分ける() -> None:
    body = joined(box((0.0, 0.0, 0.0), (0.1, 0.1, 0.1)), box((1.0, 0.0, 0.0), (0.1, 0.1, 0.1)))
    found = shell.shells(body.rest, body.triangles)
    assert [part.triangles for part in found] == [body.triangles[:12], body.triangles[12:]]


def test_面の点は三角形を等しい面積に分けた重心で_合計の面積が変わらない() -> None:
    triangle: tuple[Vector, ...] = ((0.0, 0.0, 0.0), (0.3, 0.0, 0.0), (0.0, 0.4, 0.0))
    found = shell.samples(triangle, ((0, 1, 2),), 0.1)
    assert len(found.areas) == 25
    assert math.fsum(found.areas) == pytest.approx(0.06)
    assert set(found.areas) == {found.areas[0]}
    assert len(set(found.shares)) == 25
    for share in found.shares:
        assert math.fsum(share) == pytest.approx(1.0)
        assert min(share) > 0.0
    assert [math.fsum(share[axis] for share in found.shares) / 25 for axis in range(3)] == pytest.approx([1 / 3] * 3)
    assert len(shell.samples(triangle, ((0, 1, 2),), 1.0).areas) == 1


def test_形の違う頂点と有限でない頂点は測らない() -> None:
    cloth = sheet(0.3)
    bad = flowed(cloth.rest)
    bad[0, 1, 1] = math.nan
    good_body, good_cloth = flowed(BODY.rest), flowed(cloth.rest)
    for bodies, cloths, wanted in (
        (good_body, bad, "揺れの面の頂点に有限でない値がある。直し方: "),
        (good_cloth, good_cloth, "体の頂点の形が .* 8 頂点と違う。直し方: "),
        (good_body, good_body, "揺れの面の頂点の形が .* 3 頂点と違う。直し方: "),
        (good_body, flowed(cloth.rest, cloth.rest), "体と揺れの面の刻みの数が違う。直し方: "),
    ):
        with pytest.raises(Rejected, match=wanted):
            penetration.dent(BODY, cloth, bodies, cloths, SPACING, 0.001)


def test_届かない面を省いても全部の点を測った値と同じ_速さのために答えを変えない() -> None:
    body = arrays.of([list(point) for point in BODY.rest], "<f8")
    faces = arrays.of([list(map(float, face)) for face in FACES], "<f8")
    for height, reach, wanted in ((0.0999, 0.5, True), (0.1001, 0.5, True), (0.3, 0.05, False), (0.0, 0.01, True)):
        cloth = arrays.of([list(point) for point in sheet(height, reach).rest], "<f8")
        found = solids.touched(cloth, arrays.of([[0.0, 1.0, 2.0]], "<f8"), body, faces)
        assert arrays.numbers(found) == (float(wanted),)
    corner = 0.108
    beside = arrays.of(
        [
            [corner + 0.01, corner, corner],
            [corner - 0.005, corner + 0.0086, corner],
            [corner - 0.005, corner - 0.0086, corner],
        ],
        "<f8",
    )
    assert arrays.numbers(solids.touched(beside, arrays.of([[0.0, 1.0, 2.0]], "<f8"), body, faces)) == (0.0,)


def test_多くの刻みと重なる殻の貫通は_全部の殻と全部の点の総当たりと同じ() -> None:
    body = joined(
        box((0.0, 0.0, 0.0), (0.1, 0.1, 0.1)),
        box((0.15, 0.02, 0.0), (0.1, 0.05, 0.05)),
        box((-0.3, 0.0, 0.1), (0.05, 0.2, 0.05)),
    )
    cloth = sheet(0.09, 0.5)
    bodies = arrays.of([[[x + 0.01 * tick, y, z] for x, y, z in body.rest] for tick in range(5)], "<f8")
    cloths = arrays.of(
        [[[x, y - 0.02 * tick + 0.1 * z * tick, z] for x, y, z in cloth.rest] for tick in range(5)], "<f8"
    )
    spots = shell.samples(cloth.rest, cloth.triangles, SPACING)
    corners = arrays.of([list(map(float, corner)) for corner in spots.corners], "<f8")
    shares = arrays.of([*map(list, spots.shares)], "<f8")

    def slowly(around: Values, over: Values) -> list[float]:
        asked = solids.blended(over, corners, shares)
        depths = [arrays.numbers(solids.depths(asked, around, part)) for part in penetration.parts(body)]
        return [max(0.0, *(row[place] for row in depths)) for place in range(len(depths[0]))]

    rest = slowly(penetration.points(body.rest), penetration.points(cloth.rest))
    excess = [
        [
            max(now - before, 0.0)
            for now, before in zip(slowly(arrays.frame(bodies, tick), arrays.frame(cloths, tick)), rest, strict=True)
        ]
        for tick in range(5)
    ]
    deepest = [max(row) for row in excess]
    found = penetration.dent(body, cloth, bodies, cloths, SPACING, 0.001)
    assert min(deepest[1:]) > 0.01
    assert found.deepest_m == max(deepest)
    assert found.frame == deepest.index(max(deepest))
    whole = math.fsum(spots.areas)
    shared = [math.fsum(a for a, v in zip(spots.areas, row, strict=True) if v > 0.001) / whole for row in excess]
    assert found.share == pytest.approx(math.fsum(shared) / 5)
