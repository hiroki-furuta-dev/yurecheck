import math
from collections.abc import Sequence

import pytest
from yurecheck.assets import tie
from yurecheck.assets.tie import Kind, Tie
from yurecheck.ext import jsonvalue
from yurecheck.ext.jsonvalue import Json
from yurecheck.ruler import bone, rot
from yurecheck.ruler.bone import Rigid
from yurecheck.ruler.rot import IDENTITY, Quat
from yurecheck.trace.canonical import Vector
from yurecheck.trace.manifest import Rejected

X: Vector = (1.0, 0.0, 0.0)
Y: Vector = (0.0, 1.0, 0.0)
Z: Vector = (0.0, 0.0, 1.0)


def turn(axis: Vector, degrees: float) -> Quat:
    half = math.radians(degrees) / 2.0
    return (axis[0] * math.sin(half), axis[1] * math.sin(half), axis[2] * math.sin(half), math.cos(half))


def turned(first: Quat, second: Quat) -> bool:
    return abs(sum(one * other for one, other in zip(first, second, strict=True))) == pytest.approx(1.0, abs=1e-12)


def solved(
    ties: Sequence[Tie | None], rests: Sequence[Quat], given: Sequence[Quat], parents: Sequence[int]
) -> list[Quat]:
    places: list[Vector] = [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 0.0)]
    before = [Rigid(place, rest) for place, rest in zip(places, rests, strict=True)]
    after = [Rigid(place, now) for place, now in zip(places, given, strict=True)]
    return [found.rotation for found in tie.settled(parents, before, ties, after)]


def written(kind: str, **body: Json) -> dict[str, Json]:
    return {"extensions": {tie.EXTENSION: {"constraint": {kind: body}}}}


def test_ひねりだけを写す拘束は曲げを写さない_重みの分だけ回る() -> None:
    twist, bend = turn(X, 60.0), turn(Z, 40.0)
    given = [IDENTITY, rot.multiply(bend, twist), IDENTITY]
    for weight in (0.0, 0.5, 1.0):
        ties = [None, None, Tie(Kind.ROLL, 1, X, weight)]
        assert turned(solved(ties, [IDENTITY] * 3, given, (-1, 0, 0))[2], turn(X, 60.0 * weight))


def test_ひねりの軸は写す先の元の向きで見る_元の回転があっても元の姿勢では動かない() -> None:
    rests = [IDENTITY, turn(Y, 25.0), turn(Z, 90.0)]
    ties = [None, None, Tie(Kind.ROLL, 1, X, 1.0)]
    assert turned(solved(ties, rests, rests, (-1, 0, 0))[2], rests[2])
    given = [IDENTITY, rot.multiply(turn(Y, 50.0), rests[1]), rests[2]]
    assert turned(solved(ties, rests, given, (-1, 0, 0))[2], rot.multiply(turn(Y, 50.0), rests[2]))


def test_回転を写す拘束は元からの回転をそれぞれの向きで写す() -> None:
    rests = [IDENTITY, turn(Y, 30.0), turn(Z, 90.0)]
    given = [IDENTITY, rot.multiply(rests[1], turn(X, 80.0)), rests[2]]
    ties = [None, None, Tie(Kind.ROTATION, 1, X, 0.25)]
    assert turned(solved(ties, rests, given, (-1, 0, 0))[2], rot.multiply(rests[2], turn(X, 20.0)))


@pytest.mark.parametrize("above", [0.0, 35.0])
def test_向ける拘束は軸を相手の世界の位置に向ける_親が回っていても(above: float) -> None:
    parents, places = (-1, 0, 1, 0), [(0.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.5, 0.0, 0.0), (0.0, 1.0, 0.0)]
    rests = [Rigid((x, y, z), IDENTITY) for x, y, z in places]
    given = [
        Rigid(rests[0].position, turn(Y, above)),
        Rigid(rests[1].position, turn(Z, -70.0)),
        rests[2],
        rests[3],
    ]
    ties = [None, None, None, Tie(Kind.AIM, 2, X, 1.0)]
    sleeve = tie.settled(parents, rests, ties, given)[3]
    assert sleeve.position == rests[3].position
    assert turned(sleeve.rotation, turn(Z, -70.0))
    half = tie.settled(parents, rests, [*ties[:3], Tie(Kind.AIM, 2, X, 0.5)], given)[3]
    assert turned(half.rotation, turn(Z, -35.0))


def test_相手と同じ位置なら向きを変えない() -> None:
    rests = [Rigid((0.0, 0.0, 0.0), IDENTITY), Rigid((0.0, 0.0, 0.0), turn(Y, 20.0))]
    found = tie.settled((-1, 0), rests, [None, Tie(Kind.AIM, 0, X, 1.0)], rests)
    assert turned(found[1].rotation, rests[1].rotation)


def test_拘束の元が別の拘束で動くときは先に元を解く_並び順に依らない() -> None:
    ties = [None, Tie(Kind.ROTATION, 2, X, 1.0), Tie(Kind.ROTATION, 0, X, 1.0)]
    found = solved(ties, [IDENTITY] * 3, [turn(X, 40.0), IDENTITY, IDENTITY], (-1, -1, -1))
    assert turned(found[1], turn(X, 40.0))
    assert turned(found[2], turn(X, 40.0))


@pytest.mark.parametrize(("first", "second"), [(1, 2), (2, 2)])
def test_輪になった拘束は拒む_終わらない計算をしない(first: int, second: int) -> None:
    ties = [None, Tie(Kind.ROTATION, second, X, 1.0), Tie(Kind.ROTATION, first, X, 1.0)]
    with pytest.raises(Rejected, match=r"輪になっている。直し方: "):
        solved(ties, [IDENTITY] * 3, [IDENTITY] * 3, (-1, 0, 0))


def test_拘束の無い節は渡した姿勢のまま() -> None:
    given = [turn(X, 10.0), turn(Y, 20.0), turn(Z, 30.0)]
    assert solved([None] * 3, [IDENTITY] * 3, given, (-1, 0, 0)) == given


def test_仕様の形から種類と軸と重みを読む_重みの既定は1() -> None:
    assert tie.read(written("roll", source=1, rollAxis="Y", weight=0.5), 3) == Tie(Kind.ROLL, 1, Y, 0.5)
    assert tie.read(written("aim", source=2, aimAxis="NegativeZ"), 3) == Tie(Kind.AIM, 2, (-0.0, -0.0, -1.0), 1.0)
    assert tie.read(written("aim", source=0, aimAxis="PositiveX"), 3) == Tie(Kind.AIM, 0, X, 1.0)
    assert tie.read(written("rotation", source=0), 3) == Tie(Kind.ROTATION, 0, X, 1.0)
    assert tie.read({}, 3) is None
    assert tie.read({"extensions": {"other": {}}}, 3) is None


@pytest.mark.parametrize(
    ("node", "why"),
    [
        (written("spin", source=0), "種類が1つでない"),
        ({"extensions": {tie.EXTENSION: {"constraint": {"roll": {}, "aim": {}}}}}, "種類が1つでない"),
        (written("rotation", source=3), "範囲の外"),
        (written("rotation", source=-1), "範囲の外"),
        (written("rotation", source=0, weight=1.01), "範囲の外"),
        (written("rotation", source=0, weight=-0.01), "範囲の外"),
        (written("roll", source=0, rollAxis="W"), "軸 W を扱えない"),
        (written("roll", source=0, rollAxis="PositiveX"), "軸 PositiveX を扱えない"),
        (written("aim", source=0, aimAxis="X"), "軸 X を扱えない"),
        (written("aim", source=0, aimAxis=""), "軸  を扱えない"),
    ],
)
def test_扱えない拘束は拒む_黙って動かさない(node: dict[str, Json], why: str) -> None:
    with pytest.raises(Rejected, match=rf"{why}.*直し方: "):
        tie.read(node, 3)


def test_元の番号の無い拘束は読まない() -> None:
    with pytest.raises(jsonvalue.MalformedJson, match="source が整数でない"):
        tie.read(written("rotation"), 3)


def test_回転の間は近い側を通り端では端の回転になる() -> None:
    start, end = turn(X, 20.0), turn(X, 100.0)
    far = (-end[0], -end[1], -end[2], -end[3])
    for goal in (end, far):
        assert turned(rot.between(start, goal, 0.25), turn(X, 40.0))
        assert turned(rot.between(start, goal, 1.0), end)
    assert rot.between(start, start, 0.5) == start
    assert turned(rot.between(turn(X, -150.0), turn(X, -170.0), 0.5), turn(X, -160.0))
    assert bone.WORLD.rotation == IDENTITY
