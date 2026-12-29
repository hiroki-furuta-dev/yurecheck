import math
from collections.abc import Sequence

import pytest
from yurecheck.assets import avatar, swinging
from yurecheck.assets.avatar import Avatar, Hit, Node, Strand
from yurecheck.assets.swinging import Frame, Tick
from yurecheck.assets.tie import Kind, Tie
from yurecheck.ext import arrays
from yurecheck.ruler import bone
from yurecheck.ruler.bone import Capsule, Chain, Joint, Rigid, Sphere, Tails
from yurecheck.ruler.rot import IDENTITY, Quat
from yurecheck.synthetic import dress
from yurecheck.trace.canonical import Vector

DT = 1.0 / 60.0
ORIGIN: Vector = (0.0, 0.0, 0.0)
DOWN: Vector = (0.0, -0.1, 0.0)
X: Vector = (1.0, 0.0, 0.0)
ROOT, HEAD, ARM = 0, 1, 2
FIRST, SECOND = (3, 4, 5), (6, 7, 8)
PARENTS = (-1, 0, 0, 1, 3, 4, 1, 6, 7)
PLACES: tuple[Vector, ...] = (
    (0.0, 1.0, 0.0),
    (0.0, 0.5, 0.0),
    (0.3, 0.0, 0.0),
    (0.1, 0.0, 0.0),
    DOWN,
    DOWN,
    (-0.1, 0.0, 0.0),
    DOWN,
    DOWN,
)


def turn(axis: Vector, degrees: float) -> Quat:
    half = math.radians(degrees) / 2.0
    return (
        axis[0] * math.sin(half),
        axis[1] * math.sin(half),
        axis[2] * math.sin(half),
        math.cos(half),
    )


def strand(
    bones: tuple[int, ...],
    *hits: Hit,
    center: int | None = None,
    stiffness: float = 0.5,
) -> Strand:
    joints = tuple(Joint(PLACES[index], IDENTITY, 0.01, stiffness, 0.2, (0.0, -1.0, 0.0), 0.3) for index in bones)
    return Strand("strand", center, bones, Chain(joints), hits)


def body(
    *strands: Strand,
    ties: dict[int, Tie] | None = None,
    parents: Sequence[int] = PARENTS,
) -> Avatar:
    nodes = tuple(
        Node(f"node{index}", parent, Rigid(place, IDENTITY), (ties or {}).get(index))
        for index, (parent, place) in enumerate(zip(parents, PLACES, strict=True))
    )
    return Avatar(nodes, strands, ())


def posed(found: Avatar, changes: dict[int, Rigid] | None = None) -> list[Rigid]:
    return [(changes or {}).get(index, node.rest) for index, node in enumerate(found.nodes)]


def shifted(found: Avatar, x: float) -> list[Rigid]:
    return posed(found, {ROOT: Rigid((x, 1.0, 0.0), IDENTITY)})


def swayed(found: Avatar, count: int = 20) -> tuple[Frame, ...]:
    return swinging.run(
        found,
        [Tick(shifted(found, 0.05 * math.sin(0.4 * index))) for index in range(count)],
        DT,
    )


def near(first: Rigid, second: Rigid) -> bool:
    return first.position == pytest.approx(second.position, abs=1e-12) and first.rotation == pytest.approx(
        second.rotation, abs=1e-12
    )


def test_鎖が無ければ拘束を解いた姿勢をそのまま返す() -> None:
    found = body(ties={ARM: Tie(Kind.ROTATION, HEAD, X, 1.0)})
    given = posed(found, {HEAD: Rigid(PLACES[HEAD], turn(X, 40.0))})
    (frame,) = swinging.run(found, [Tick(given)], DT)
    assert frame.poses == avatar.settled(found, given)
    assert frame.poses[ARM].rotation == pytest.approx(turn(X, 40.0))
    assert frame.placed == avatar.world(found, frame.poses)
    assert frame.tails == ()


def test_刻みが無ければ何も返さない() -> None:
    assert swinging.run(body(strand(FIRST)), [], DT) == ()


def test_複数の鎖はそれぞれ1本だけの物差しと同じに揺れる() -> None:
    chains = (strand(FIRST), strand(SECOND, stiffness=2.0))
    found = body(*chains)
    frames = swayed(found)
    for number, (bones, own) in enumerate(zip((FIRST, SECOND), chains, strict=True)):
        tails: Tails | None = None
        for index, frame in enumerate(frames):
            driver = avatar.world(found, shifted(found, 0.05 * math.sin(0.4 * index)))[HEAD]
            tails, wanted = bone.step(
                own.chain,
                tails or bone.start(own.chain, driver, bone.WORLD),
                driver,
                bone.WORLD,
                (),
                DT,
            )
            assert [frame.poses[place].rotation for place in bones] == list(wanted.rotations)
            assert [frame.placed[place].position for place in bones] == list(wanted.positions)
            assert frame.tails[number] == tails
    assert frames[-1].poses[FIRST[0]].rotation != frames[-1].poses[SECOND[0]].rotation
    assert abs(frames[-1].poses[FIRST[0]].rotation[2]) > 1e-3


def test_世界の姿勢は揺れた後の局所の姿勢から作ったものと同じ() -> None:
    found = body(strand(FIRST), strand(SECOND))
    for frame in swayed(found):
        assert frame.placed == avatar.world(found, frame.poses)


def test_揺れる骨の位置は元のまま_渡した姿勢の位置と回転は使わない() -> None:
    found = body(strand(FIRST))
    odd = posed(found, {index: Rigid((9.0, 9.0, 9.0), turn(X, 50.0)) for index in FIRST})
    given, wanted = (swinging.run(found, [Tick(poses)] * 3, DT)[-1] for poses in (odd, posed(found)))
    assert given == wanted
    assert [given.poses[index].position for index in FIRST] == [PLACES[index] for index in FIRST]


@pytest.mark.parametrize("swapped", [False, True])
def test_揺れる骨の先に付いた鎖は揺れた後の親に付く_並び順に依らない(
    swapped: bool,
) -> None:
    parents = (*PARENTS[:6], FIRST[1], *PARENTS[7:])
    chains = [strand(FIRST), strand(SECOND)]
    found = body(*(reversed(chains) if swapped else chains), parents=parents)
    frames = swayed(found)
    wanted = swayed(body(*chains, parents=parents))
    assert [frame.placed for frame in frames] == [frame.placed for frame in wanted]
    tails = frames[-2].tails[0 if swapped else 1]
    driver = frames[-1].placed[FIRST[1]]
    pose = bone.step(chains[1].chain, tails, driver, bone.WORLD, (), DT)[1]
    assert [frames[-1].placed[index].position for index in SECOND] == list(pose.positions)
    assert frames[-1].placed == avatar.world(found, frames[-1].poses)


def test_揺れる骨の先に付いた鎖でない節も孫まで一緒に動く() -> None:
    found = body(strand(FIRST), parents=(*PARENTS[:6], FIRST[1], *PARENTS[7:]))
    frame = swayed(found)[-1]
    assert frame.placed == avatar.world(found, frame.poses)
    assert frame.poses[SECOND[0]].rotation == IDENTITY
    assert abs(frame.placed[SECOND[2]].rotation[2]) > 1e-3


def test_先頭の骨に親が無い鎖は世界に付く() -> None:
    found = body(strand((0, 1)), parents=(-1, 0, 0, 1, 3, 4, 1, 6, 7))
    frame = swinging.run(found, [Tick(posed(found))] * 5, DT)[-1]
    assert near(frame.placed[ROOT], Rigid(PLACES[ROOT], IDENTITY))
    assert frame.tails[0].current[0] == pytest.approx(frame.placed[HEAD].position)
    assert frame.placed == avatar.world(found, frame.poses)


@pytest.mark.parametrize(
    "shape",
    [
        Sphere((0.0, 0.05, 0.0), 0.06),
        Capsule((0.0, 0.05, -0.2), (0.0, 0.05, 0.2), 0.06),
    ],
    ids=["球", "カプセル"],
)
def test_当たり判定は骨と一緒に動いて先端を外に保つ(shape: Sphere | Capsule) -> None:
    found = body(strand(FIRST, Hit(ARM, shape)))
    quarter = turn((0.0, 0.0, 1.0), 90.0)
    far = posed(found, {ARM: Rigid((0.7, 0.4, 0.0), quarter)})
    close = posed(found, {ARM: Rigid((0.12, 0.4, 0.0), quarter)})
    frames = swinging.run(found, [Tick(far), Tick(close), Tick(close)], DT)
    free = swinging.run(body(strand(FIRST)), [Tick(far), Tick(close), Tick(close)], DT)
    assert frames[0].placed == free[0].placed
    center = (0.07, 1.4, 0.0)
    tip, loose = (found_[-1].placed[FIRST[1]].position for found_ in (frames, free))
    assert math.dist(loose, center) < 0.07 - 1e-3
    assert math.dist(tip, center) >= 0.07 - 1e-3
    assert tip[0] > loose[0]


def test_当たり判定の形は骨の回転と位置で世界に移る_半径は変えない() -> None:
    placed = [bone.WORLD, Rigid((1.0, 2.0, 3.0), turn((0.0, 0.0, 1.0), 90.0))]
    ball = swinging.carried(Hit(1, Sphere((1.0, 0.0, 0.0), 0.4)), placed)
    pill = swinging.carried(Hit(1, Capsule((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), 0.5)), placed)
    assert isinstance(ball, Sphere)
    assert isinstance(pill, Capsule)
    assert (ball.center, ball.radius) == (pytest.approx((1.0, 3.0, 3.0)), 0.4)
    assert (pill.head, pill.tail, pill.radius) == (
        pytest.approx((1.0, 3.0, 3.0)),
        pytest.approx((0.0, 2.0, 3.0)),
        0.5,
    )


def test_中心の節と一緒に動くだけなら鎖は揺れない_中心が無ければ遅れる() -> None:
    for center, still in ((ROOT, True), (None, False)):
        found = body(strand(FIRST, center=center))
        frames = swinging.run(found, [Tick(shifted(found, 0.03 * index)) for index in range(5)], DT)
        lag = 0.03 * 4 + 0.1 - frames[-1].placed[FIRST[2]].position[0]
        assert (abs(lag) < 1e-12) is still
        assert still or lag > 0.01


def test_拘束で動いた親と当たり判定に鎖が従う() -> None:
    ball = Hit(ARM, Sphere((-0.18, 0.4, 0.0), 0.06))
    quarter = Rigid(PLACES[ROOT], turn(X, 35.0))
    for tied in (HEAD, ARM):
        source = ARM if tied == HEAD else HEAD
        ties = {tied: Tie(Kind.ROTATION, source, X, 1.0)}
        found, plain = body(strand(FIRST, ball), ties=ties), body(strand(FIRST, ball))
        given = posed(found, {source: Rigid(PLACES[source], quarter.rotation)})
        solved = avatar.settled(found, given)
        assert solved[tied].rotation == pytest.approx(quarter.rotation)
        frames = swinging.run(found, [Tick(given)] * 4, DT)
        assert frames == swinging.run(plain, [Tick(solved)] * 4, DT)
        assert frames[-1].placed != swinging.run(plain, [Tick(given)] * 4, DT)[-1].placed


def test_リセットの刻みは前の揺れを忘れて初めの刻みと同じになる() -> None:
    found = body(strand(FIRST), strand(SECOND, center=HEAD))
    before = [Tick(shifted(found, 0.05 * index)) for index in range(6)]
    jumped = shifted(found, 3.0)
    fresh = swinging.run(found, [Tick(jumped)] * 3, DT)
    assert swinging.run(found, [*before, Tick(jumped, reset=True), Tick(jumped), Tick(jumped)], DT)[6:] == fresh
    assert swinging.run(found, [*before, Tick(jumped)], DT)[-1] != fresh[0]


def test_1刻みずつ進めても全部まとめて流しても同じ() -> None:
    found = body(strand(FIRST))
    ticks = [Tick(shifted(found, 0.02 * index)) for index in range(4)]
    tails: tuple[Tails, ...] | None = None
    for tick, wanted in zip(ticks, swinging.run(found, ticks, DT), strict=True):
        frame = swinging.advanced(found, tails, tick.poses, DT)
        assert frame == wanted
        tails = frame.tails


@pytest.mark.parametrize("dt", [0.0, -DT, math.inf, math.nan])
def test_正でない刻みの長さは拒む(dt: float) -> None:
    found = body(strand(FIRST))
    with pytest.raises(ValueError, match=r"刻みの長さ .* が正の数でない。直し方: "):
        swinging.run(found, [Tick(posed(found))], dt)


def test_節の数と違う姿勢は拒む() -> None:
    found = body(strand(FIRST))
    for given in (posed(found)[:-1], [*posed(found), bone.WORLD]):
        with pytest.raises(ValueError, match=rf"姿勢 {len(given)}、節 9.*直し方: "):
            swinging.run(found, [Tick(given)], DT)


@pytest.mark.parametrize(
    "bad",
    [Rigid((math.nan, 0.0, 0.0), IDENTITY), Rigid(ORIGIN, (0.0, 0.0, math.inf, 1.0))],
    ids=["位置", "回転"],
)
def test_有限でない姿勢は拒む(bad: Rigid) -> None:
    found = body(strand(FIRST))
    with pytest.raises(ValueError, match=r"有限でない数がある。直し方: "):
        swinging.run(found, [Tick(posed(found, {HEAD: bad}))], DT)


def test_鎖の数と違う先端は拒む() -> None:
    found = body(strand(FIRST), strand(SECOND))
    tails = swinging.run(found, [Tick(posed(found))], DT)[0].tails
    for wrong in ((), tails[:1], (*tails, tails[0])):
        with pytest.raises(ValueError, match=rf"先端 {len(wrong)}、鎖 2.*直し方: "):
            swinging.advanced(found, wrong, posed(found), DT)


def test_ファイルから読んだアバターも揺らして頂点まで動かせる() -> None:
    found = avatar.load(dress.glb(0.25, 0.5, 0.75))
    ticks = [
        Tick(
            [
                Rigid((0.02 * index, 1.0, 0.0), IDENTITY),
                *(node.rest for node in found.nodes[1:]),
            ]
        )
        for index in range(5)
    ]
    last = swinging.run(found, ticks, DT)[-1]
    held = avatar.world(found, ticks[-1].poses)
    apart = [max(arrays.apart(avatar.dressed(worn, last.placed), avatar.dressed(worn, held))) for worn in found.worn]
    assert apart[0] < 1e-6
    assert apart[1] > 1e-3


def test_骨と関節の数が違う鎖は揺らさない() -> None:
    whole = strand(FIRST)
    found = body(Strand(whole.name, None, FIRST[:2], whole.chain, ()))
    with pytest.raises(ValueError, match="zip"):
        swinging.run(found, [Tick(posed(found))], DT)
