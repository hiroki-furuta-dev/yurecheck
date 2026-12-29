import math
from collections.abc import Sequence
from dataclasses import replace

import numpy as np
import pytest
from yurecheck.assets import avatar, casing, shell
from yurecheck.assets.avatar import Avatar
from yurecheck.assets.casing import Cover
from yurecheck.assets.shell import Triangle
from yurecheck.ext import arrays
from yurecheck.ext.arrays import Values
from yurecheck.metrics import penetration
from yurecheck.metrics.penetration import Surface
from yurecheck.ruler import bone
from yurecheck.ruler.bone import Rigid
from yurecheck.synthetic import dress, humanoid
from yurecheck.trace.canonical import Vector
from yurecheck.trace.manifest import Rejected

QUADS = ((0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (0, 2, 6, 4), (1, 5, 7, 3), (2, 3, 7, 6))
FACES: tuple[Triangle, ...] = tuple(
    face for first, second, third, fourth in QUADS for face in ((first, second, third), (first, third, fourth))
)
OPEN = FACES[:-2]
VOLUME = 0.008
FOUND = avatar.load(dress.glb(0.25, 0.5, 0.75))


def box(x: float = 0.0, y: float = 0.0) -> list[Vector]:
    signs = (-0.1, 0.1)
    return [(x + first, y + second, third) for first in signs for second in signs for third in signs]


def values(points: Sequence[Vector]) -> Values:
    return arrays.of([list(point) for point in points], "<f8")


def after(faces: Sequence[Triangle], start: int) -> list[Triangle]:
    return [(first + start, second + start, third + start) for first, second, third in faces]


def flipped(faces: Sequence[Triangle]) -> list[Triangle]:
    return [(first, third, second) for first, second, third in faces]


def volumes(cover: Cover) -> list[float]:
    return [shell.volume(cover.rest, part.triangles) for part in shell.shells(cover.rest, cover.triangles)]


def torn(points: Sequence[Vector], faces: Sequence[Triangle], nudge: float) -> tuple[list[Vector], list[Triangle]]:
    apart = [
        (points[corner][0] + nudge * (number % 2), points[corner][1], points[corner][2])
        for number, face in enumerate(faces)
        for corner in face
    ]
    return apart, [(3 * number, 3 * number + 1, 3 * number + 2) for number in range(len(faces))]


def test_上の開いた箱は縁の重心への扇でふさがる() -> None:
    found = casing.enclosed(values(box()), OPEN)
    assert (found.holes, found.turned, found.flat) == ((4,), 0, 0)
    assert volumes(found.cover) == pytest.approx([VOLUME])
    assert len(found.cover.triangles) == len(OPEN) + 4
    assert found.cover.rest[-1] == pytest.approx((0.0, 0.1, 0.0))


@pytest.mark.parametrize("nudge", [0.0, 0.9e-5])
def test_面ごとに頂点が分かれていても近ければ1つの殻になる(nudge: float) -> None:
    points, faces = torn(box(), FACES, nudge)
    found = casing.enclosed(values(points), faces)
    assert (found.holes, found.flat) == ((), 0)
    assert volumes(found.cover) == pytest.approx([VOLUME], rel=1e-3)
    assert len(found.cover.sources) == 8
    assert sorted(corner for group in found.cover.sources for corner in group) == list(range(len(points)))


def test_まとめる幅より離れた面はつながない() -> None:
    found = casing.enclosed(values(torn(box(), FACES, 1.2e-5)[0]), torn(box(), FACES, 0.0)[1])
    assert found.cover.triangles == ()
    assert found.flat == len(FACES)


@pytest.mark.parametrize("axis", [0, 1, 2])
def test_区切りをまたぐ近い頂点もまとめ_幅より遠い頂点はまとめない(axis: int) -> None:
    def at(value: float) -> Vector:
        x, y, z = (value if index == axis else 0.0005 for index in range(3))
        return (x, y, z)

    line = 3 * casing.CELL_M
    points = [at(line - 4e-6), at(line + 4e-6), at(line + 7e-6), at(line + 9e-6)]
    assert casing.welded(points, range(4)) == {0: 0, 1: 0, 2: 2, 3: 2}
    assert casing.welded(points[::-1], range(4)) == {0: 0, 1: 0, 2: 0, 3: 3}


def test_まとめてつぶれた面は捨てて穴を作らない() -> None:
    points = [*box(), (-0.1, -0.1, -0.1 + 1e-6)]
    faces = [face if face != (0, 2, 6) else (8, 2, 6) for face in FACES]
    found = casing.enclosed(values(points), [*faces, (0, 2, 8)])
    assert found.holes == ()
    assert len(found.cover.triangles) == len(FACES)


def test_1辺を4面が共有する2つの箱は_面の並びによらず2つの殻に分かれる() -> None:
    points = [*box(), *box(0.2, 0.2)]
    second = after(FACES, 8)
    for faces in ([*FACES, *second], [*second[::-1], *FACES], [*FACES[:3], *second, *FACES[3:]]):
        assert not shell.closed(merged(points, faces))
        found = casing.enclosed(values(points), faces)
        assert found.holes == ()
        assert volumes(found.cover) == pytest.approx([VOLUME, VOLUME])


def merged(points: Sequence[Vector], faces: Sequence[Triangle]) -> list[Triangle]:
    owners = casing.welded(points, range(len(points)))
    return [(owners[first], owners[second], owners[third]) for first, second, third in faces]


def test_1辺を3面が共有するひれは箱から切り離す_箱は閉じたまま() -> None:
    points = [*box(), (-0.3, -0.3, 0.0)]
    for fin in ((0, 1, 8), (1, 0, 8)):
        for faces in ([*FACES, fin], [fin, *FACES]):
            found = casing.enclosed(values(points), faces)
            assert sum(volumes(found.cover)) == pytest.approx(VOLUME)
            assert (found.holes, found.flat) == ((), 1)


def test_内向きの部品は裏返し_数を残す() -> None:
    points = [*box(), *box(1.0)]
    found = casing.enclosed(values(points), [*OPEN, *flipped(after(OPEN, 8))])
    assert (found.holes, found.turned, found.flat) == ((4, 4), 1, 0)
    assert volumes(found.cover) == pytest.approx([VOLUME, VOLUME])


def test_蓋の頂点は動いた縁の重心に_まとめた頂点は元の頂点の平均に付いていく() -> None:
    points, faces = torn(box(), OPEN, 0.0)
    cover = casing.enclosed(values(points), faces).cover
    moved = [(x + number * 0.001, 2.0 * y, z) for number, (x, y, z) in enumerate(points)]
    placed = arrays.triples(casing.followed(cover, values(moved)))
    assert len(placed) == len(cover.rest)
    for group, place in zip(cover.sources, placed, strict=False):
        assert place == pytest.approx([math.fsum(moved[c][axis] for c in group) / len(group) for axis in range(3)])
    (rim,) = cover.added
    assert placed[-1] == pytest.approx([math.fsum(placed[c][axis] for c in rim) / 4 for axis in range(3)])
    assert placed[-1][1] == pytest.approx(0.2)


def test_合成のVRMの筒は両端をふさいだ体になり_揺れの面と分かれる() -> None:
    found, cloth = casing.built(FOUND)
    assert (found.holes, found.turned, found.flat) == ((8, 8), 1, 0)
    assert volumes(found.cover) == pytest.approx([0.25 * 0.125 * 0.75])
    start = len(dress.BODY.vertices)
    assert cloth.sources == tuple((start + index,) for index in range(len(dress.SPRING.vertices)))
    assert cloth.triangles == dress.SPRING.triangles
    assert cloth.rest[0] == pytest.approx(dress.SPRING.vertices[0].point)


def test_揺れない部品を後に置いても番号がずれない() -> None:
    found, cloth = casing.built(replace(FOUND, worn=FOUND.worn[::-1]))
    assert volumes(found.cover) == pytest.approx([0.25 * 0.125 * 0.75])
    assert cloth.sources[0] == (0,)


def shared(swaying: float) -> Avatar:
    joints = arrays.of([[0.0, 1.0, 2.0, 0.0]] * 3, "<u2")
    weights = arrays.of([[1.0 - swaying, swaying / 2.0, swaying / 2.0, 0.0]] * 3, "<f8")
    bones = (0, *humanoid.CHAIN[:2])
    piece = replace(
        FOUND.worn[0],
        points=arrays.of([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]], "<f4"),
        joints=joints,
        weights=weights,
        triangles=arrays.of([[0.0, 1.0, 2.0]], "<i8"),
        bones=bones,
        binds=FOUND.worn[0].binds[:3],
    )
    return replace(FOUND, worn=(piece,))


def test_揺れる骨の重みを足して半分を超える面だけを揺れの面にする() -> None:
    assert casing.split(shared(0.5)) == ([(0, 1, 2)], [])
    assert casing.split(shared(0.625)) == ([], [(0, 1, 2)])


def test_揺れの面と体のどちらかが無いと測らない() -> None:
    with pytest.raises(Rejected, match="揺れの面が無い。直し方: "):
        casing.built(replace(FOUND, strands=()))
    with pytest.raises(Rejected, match="体の側に、体積のある面が無い。直し方: "):
        casing.built(shared(0.625))


def test_有限でない頂点は測らない() -> None:
    body = replace(FOUND.worn[0], points=arrays.of([[math.nan] * 3] * len(dress.BODY.vertices), "<f4"))
    with pytest.raises(Rejected, match="rest の頂点に有限でない値がある。直し方: "):
        casing.built(replace(FOUND, worn=(body, FOUND.worn[1])))


def test_体ごと動くと食い込まず_揺れだけ体へ入れると食い込む() -> None:
    casing_, cloth = casing.built(FOUND)
    body = casing_.cover
    locals_ = [node.rest for node in FOUND.nodes]
    root = Rigid((1.0, 2.0, 3.0), (0.0, math.sqrt(0.5), 0.0, math.sqrt(0.5)))
    whole = casing.gathered(FOUND, avatar.world(FOUND, [root, *locals_[1:]]))
    rest = casing.gathered(FOUND, avatar.world(FOUND, locals_))
    center = (0.03125, 1.25, 0.0)
    middle = [math.fsum(point[axis] for point in cloth.rest) / len(cloth.rest) for axis in range(3)]
    shift = arrays.of([[center[axis] - middle[axis] for axis in range(3)]] * len(cloth.rest), "<f8")
    into = arrays.floats(casing.followed(cloth, rest)) + arrays.floats(shift)
    found = penetration.dent(
        Surface(body.rest, body.triangles),
        Surface(cloth.rest, cloth.triangles),
        arrays.stacked([casing.followed(body, whole), casing.followed(body, rest)]),
        arrays.stacked([casing.followed(cloth, whole), into]),
        0.02,
        0.001,
    )
    assert (found.frame, found.deepest_m) == (1, pytest.approx(0.0625, abs=0.02))
    still = penetration.dent(
        Surface(body.rest, body.triangles),
        Surface(cloth.rest, cloth.triangles),
        arrays.stacked([casing.followed(body, whole)]),
        arrays.stacked([casing.followed(cloth, whole)]),
        0.02,
        0.001,
    )
    assert still.deepest_m == pytest.approx(0.0, abs=1e-6)


def slowly(found: Avatar, placed: Sequence[Rigid]) -> Values:
    parts: list[Values] = []
    for worn in found.worn:
        moves = arrays.of([[list(row) for row in bone.affine(placed[index])] for index in worn.bones], "<f8")
        binds = arrays.of([[list(row) for row in bind] for bind in worn.binds], "<f8")
        parts.append(arrays.skinned(worn.points, worn.joints, worn.weights, arrays.composed(moves, binds)))
    return arrays.join(parts)


def averaged(points: Values, groups: Sequence[Sequence[int]]) -> Values:
    sums = np.zeros((len(groups), 3))
    for number, group in enumerate(groups):
        for corner in group:
            sums[number] += points.astype(np.float64)[corner]
    return sums / np.array([[float(len(group))] for group in groups]).reshape(-1, 1)


def test_まとめて準備した頂点は_毎回作り直して1つずつ足した頂点とビットまで同じ() -> None:
    body, hair = FOUND.worn
    twice = replace(FOUND, worn=(hair, body, replace(hair, bones=hair.bones[::-1])))
    case, _ = casing.built(FOUND)
    lids = (*case.cover.added, (0, 1, 2))
    locals_ = [node.rest for node in FOUND.nodes]
    turned = [
        Rigid((x + 0.01 * index, y - 0.3, z + 0.7), (0.0, math.sin(0.1 * index), 0.0, math.cos(0.1 * index)))
        for index, (x, y, z) in enumerate(pose.position for pose in locals_)
    ]
    for found in (FOUND, twice):
        fit = avatar.fitted(found.worn)
        for poses in (locals_, turned):
            placed = avatar.world(found, poses)
            wanted = slowly(found, placed)
            points = avatar.wrapped(fit, placed)
            assert arrays.gap(points, wanted) == (0.0, 0)
            sources = [(0, 5, 9), *((index,) for index in range(len(wanted))), (3, 2, 1, 0, 11)]
            base = averaged(wanted, sources)
            assert arrays.same_bits(
                casing.posed(casing.tracked(sources, lids), points), arrays.join([base, averaged(base, lids)])
            )
