import math

import pytest
from yurecheck.ruler import bone, rot, vec
from yurecheck.ruler.bone import Capsule, Chain, Joint, Rigid, Sphere, Tails
from yurecheck.ruler.rot import Quat
from yurecheck.trace.canonical import Vector

S = math.sqrt(0.5)
Z90: Quat = (0.0, 0.0, S, S)
ORIGIN: Vector = (0.0, 0.0, 0.0)
BELOW: Vector = (0.0, -1.0, 0.0)
SIDE: Vector = (1.0, 0.0, 0.0)
H = 0.1


def joint(
    translation: Vector,
    *,
    rotation: Quat = rot.IDENTITY,
    radius: float = 0.0,
    stiffness: float = 0.0,
    power: float = 0.0,
    direction: Vector = BELOW,
    drag: float = 0.0,
) -> Joint:
    return Joint(translation, rotation, radius, stiffness, power, direction, drag)


def hanging(head: Joint) -> Chain:
    return Chain((head, joint(BELOW)))


def held(*points: Vector) -> Tails:
    return Tails(points, points)


def flat(points: tuple[tuple[float, ...], ...]) -> list[float]:
    return [part for point in points for part in point]


def test_力が無ければ先端は動かず関節の回転はrestのまま_静止の答え() -> None:
    for head in (joint(ORIGIN), joint(ORIGIN, stiffness=2.0, power=3.0, drag=0.4)):
        chain = hanging(head)
        tails = bone.start(chain, bone.WORLD, bone.WORLD)
        assert tails == held(BELOW)
        for _ in range(100):
            tails, pose = bone.step(chain, tails, bone.WORLD, bone.WORLD, [], H)
            assert tails == held(BELOW)
            assert pose.rotations == (rot.IDENTITY, rot.IDENTITY)
            assert pose.positions == (ORIGIN, BELOW)


def test_横向きの重力の1刻みの答えは手計算と一致する_長さの拘束で先端を円の上へ戻す() -> None:
    chain = hanging(joint(ORIGIN, power=1.0, direction=SIDE))
    tails, pose = bone.step(chain, held(BELOW), bone.WORLD, bone.WORLD, [], H)
    size = math.sqrt(1.01)
    assert tails.previous == (BELOW,)
    assert tails.current[0] == pytest.approx((0.1 / size, -1.0 / size, 0.0), rel=0, abs=1e-15)
    angle = math.atan(0.1)
    assert pose.rotations[0] == pytest.approx((0.0, 0.0, math.sin(angle / 2), math.cos(angle / 2)), rel=0, abs=1e-15)
    assert pose.rotations[1] == rot.IDENTITY
    assert pose.positions[0] == ORIGIN
    assert pose.positions[1] == pytest.approx(tails.current[0], rel=0, abs=1e-15)


@pytest.mark.parametrize(("drag", "raw"), [(0.0, (1.2, -0.6, 0.0)), (0.5, (0.9, -0.7, 0.0)), (1.0, (0.6, -0.8, 0.0))])
def test_慣性は前の刻みからの動きに1引く抗力を掛けて足す(drag: float, raw: Vector) -> None:
    chain = hanging(joint(ORIGIN, drag=drag))
    tails, _ = bone.step(chain, Tails((BELOW,), ((0.6, -0.8, 0.0),)), bone.WORLD, bone.WORLD, [], H)
    assert tails.previous == ((0.6, -0.8, 0.0),)
    assert tails.current[0] == pytest.approx(vec.over(raw, vec.length(raw)), rel=0, abs=1e-15)


@pytest.mark.parametrize(
    ("driver", "rotation", "start", "raw"),
    [
        (rot.IDENTITY, rot.IDENTITY, SIDE, (1.0, -0.3, 0.0)),
        (Z90, rot.IDENTITY, BELOW, (0.3, -1.0, 0.0)),
        (rot.IDENTITY, Z90, BELOW, (0.3, -1.0, 0.0)),
        (Z90, Z90, SIDE, (1.0, 0.3, 0.0)),
    ],
)
def test_剛性は親の回転とrestの回転を掛けた骨の軸の向きへ引く(
    driver: Quat, rotation: Quat, start: Vector, raw: Vector
) -> None:
    chain = hanging(joint(ORIGIN, rotation=rotation, stiffness=3.0))
    tails, _ = bone.step(chain, held(start), Rigid(ORIGIN, driver), bone.WORLD, [], H)
    assert tails.current[0] == pytest.approx(vec.over(raw, vec.length(raw)), rel=0, abs=1e-15)


def test_剛性と重力の釣り合いの向きは2つの力の和の向きになる_収束の答え() -> None:
    chain = hanging(joint(ORIGIN, stiffness=2.0, power=1.0, direction=SIDE, drag=0.5))
    tails = bone.start(chain, bone.WORLD, bone.WORLD)
    pose = bone.rest_pose(chain, bone.WORLD)
    for _ in range(2000):
        tails, pose = bone.step(chain, tails, bone.WORLD, bone.WORLD, [], 1.0 / 60.0)
    size = math.sqrt(5.0)
    assert tails.current[0] == pytest.approx((1.0 / size, -2.0 / size, 0.0), rel=0, abs=1e-9)
    assert rot.rotate(pose.rotations[0], BELOW) == pytest.approx((1.0 / size, -2.0 / size, 0.0), rel=0, abs=1e-9)


def test_動く親に付いた骨の長さは毎刻み変わらない_固定の長さの答え() -> None:
    chain = Chain(
        (
            joint((0.0, 0.5, 0.0), power=2.0, drag=0.1),
            joint((0.0, -0.25, 0.0), stiffness=1.0, power=2.0, drag=0.1),
            joint((0.0, 0.0, 0.5)),
        )
    )
    tails = bone.start(chain, bone.WORLD, bone.WORLD)
    turned = 0.0
    for frame in range(200):
        angle = 0.02 * frame
        driver = Rigid((math.sin(0.3 * frame), 0.0, 0.01 * frame), (0.0, 0.0, math.sin(angle), math.cos(angle)))
        tails, pose = bone.step(chain, tails, driver, bone.WORLD, [], 1.0 / 60.0)
        assert pose.positions[0] == pytest.approx(bone.to_world(driver, (0.0, 0.5, 0.0)), rel=0, abs=1e-15)
        assert vec.length(vec.sub(pose.positions[1], pose.positions[0])) == pytest.approx(0.25, rel=0, abs=1e-12)
        assert vec.length(vec.sub(pose.positions[2], pose.positions[1])) == pytest.approx(0.5, rel=0, abs=1e-12)
        assert flat((pose.positions[1], pose.positions[2])) == pytest.approx(flat(tails.current), rel=0, abs=1e-12)
        turned = max(turned, abs(pose.rotations[1][0]) + abs(pose.rotations[1][1]) + abs(pose.rotations[1][2]))
    assert turned > 0.1


def test_鎖は根元から先へ順に解く_先の関節は親の新しい回転の上で動く() -> None:
    chain = Chain(
        (
            joint(ORIGIN, power=1.0, direction=SIDE, drag=0.5),
            joint(BELOW, power=1.0, direction=SIDE, drag=0.5),
            joint(BELOW),
        )
    )
    tails = bone.start(chain, bone.WORLD, bone.WORLD)
    assert tails == held(BELOW, (0.0, -2.0, 0.0))
    pose = bone.rest_pose(chain, bone.WORLD)
    assert pose.positions == (ORIGIN, BELOW, (0.0, -2.0, 0.0))
    for _ in range(3000):
        tails, pose = bone.step(chain, tails, bone.WORLD, bone.WORLD, [], 1.0 / 60.0)
    assert flat(pose.positions) == pytest.approx([0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 2.0, 0.0, 0.0], rel=0, abs=1e-6)
    assert pose.rotations[0] == pytest.approx(Z90, rel=0, abs=1e-6)
    assert pose.rotations[1] == pytest.approx(rot.IDENTITY, rel=0, abs=1e-6)


def test_球に入った先端は関節の半径と球の半径の和まで押し出してから長さを戻す() -> None:
    chain = hanging(joint(ORIGIN, radius=0.125))
    ball = Sphere((0.25, -1.0, 0.0), 0.375)
    tails, pose = bone.step(chain, held(BELOW), bone.WORLD, bone.WORLD, [ball], H)
    pushed: Vector = (-0.25, -1.0, 0.0)
    assert tails.current[0] == pytest.approx(vec.over(pushed, vec.length(pushed)), rel=0, abs=1e-15)
    assert pose.rotations[0][2] < -0.1
    apart = Sphere((0.5, -1.0, 0.0), 0.25)
    assert bone.step(chain, held(BELOW), bone.WORLD, bone.WORLD, [apart], H)[0] == held(BELOW)
    slim = hanging(joint(ORIGIN, radius=0.0))
    assert bone.step(slim, held(BELOW), bone.WORLD, bone.WORLD, [Sphere((0.5, -1.0, 0.0), 0.375)], H)[0] == held(BELOW)


def test_球の中心に重なった先端は上へ押し出す_向きの決まらない場合の規則() -> None:
    chain = hanging(joint(ORIGIN))
    tails, _ = bone.step(chain, held(BELOW), bone.WORLD, bone.WORLD, [Sphere(BELOW, 0.5)], H)
    assert tails.current[0] == (0.0, -1.0, 0.0)
    side = Chain((joint(ORIGIN), joint(SIDE)))
    tails, _ = bone.step(side, held(SIDE), bone.WORLD, bone.WORLD, [Sphere(SIDE, 0.5)], H)
    raw: Vector = (1.0, 0.5, 0.0)
    assert tails.current[0] == pytest.approx(vec.over(raw, vec.length(raw)), rel=0, abs=1e-15)


def test_コライダーは渡した順に当てる_先の押し出しの結果に次を当てる() -> None:
    chain = hanging(joint(ORIGIN))
    first = Sphere((0.25, -1.0, 0.0), 0.5)
    second = Sphere((-0.5, -1.0, 0.0), 0.5)
    after_first = bone.collided(ORIGIN, BELOW, 1.0, BELOW, 0.0, [first])
    both = bone.collided(ORIGIN, BELOW, 1.0, BELOW, 0.0, [first, second])
    assert both == bone.collided(ORIGIN, after_first, 1.0, BELOW, 0.0, [second])
    assert both != bone.collided(ORIGIN, BELOW, 1.0, BELOW, 0.0, [second, first])
    assert bone.step(chain, held(BELOW), bone.WORLD, bone.WORLD, [first, second], H)[0].current[0] == both


@pytest.mark.parametrize(
    ("tail", "expected"),
    [
        ((-1.0, 0.5, 0.0), (-1.0, 0.5, 0.0)),
        ((5.0, 0.5, 0.25), (1.0, 0.5, 0.25)),
        ((3.0, 0.5, -0.25), (0.0, 0.5, -0.25)),
        ((0.0, 0.5, 0.0), (0.0, 0.5, 0.0)),
        ((4.0, 0.5, 0.0), (0.0, 0.5, 0.0)),
    ],
)
def test_カプセルは線分の上の最も近い点からの向きで測る_頭の側と尾の側は端の球(tail: Vector, expected: Vector) -> None:
    capsule = Capsule(ORIGIN, (4.0, 0.0, 0.0), 0.5)
    assert bone.offset(capsule, tail) == expected
    shifted = Capsule((1.0, 1.0, 1.0), (5.0, 1.0, 1.0), 0.5)
    assert bone.offset(shifted, vec.add(tail, (1.0, 1.0, 1.0))) == expected


def test_長さ0のカプセルは球として扱う_0で割らない() -> None:
    assert bone.offset(Capsule(SIDE, SIDE, 0.5), (1.0, 2.0, 3.0)) == (0.0, 2.0, 3.0)
    assert bone.offset(Capsule(SIDE, SIDE, 0.5), SIDE) == ORIGIN
    assert bone.offset(Sphere(SIDE, 0.5), (1.0, 2.0, 3.0)) == (0.0, 2.0, 3.0)


def test_カプセルに入った先端は側面まで押し出す() -> None:
    chain = hanging(joint(ORIGIN, radius=0.125))
    capsule = Capsule((0.25, -3.0, 0.0), (0.25, 3.0, 0.0), 0.375)
    tails, _ = bone.step(chain, held(BELOW), bone.WORLD, bone.WORLD, [capsule], H)
    pushed: Vector = (-0.25, -1.0, 0.0)
    assert tails.current[0] == pytest.approx(vec.over(pushed, vec.length(pushed)), rel=0, abs=1e-15)


def test_center空間では中心と一緒に動く分を慣性に数えない_移動で髪が流れない() -> None:
    chain = hanging(joint(ORIGIN, drag=0.2))
    carried = bone.start(chain, bone.WORLD, bone.WORLD)
    dragged = bone.start(chain, bone.WORLD, bone.WORLD)
    pose = bone.rest_pose(chain, bone.WORLD)
    lagging = bone.rest_pose(chain, bone.WORLD)
    for frame in range(1, 31):
        driver = Rigid((0.05 * frame, 0.0, 0.0), rot.IDENTITY)
        carried, pose = bone.step(chain, carried, driver, driver, [], H)
        dragged, lagging = bone.step(chain, dragged, driver, bone.WORLD, [], H)
        assert carried == held(BELOW)
        assert pose.rotations[0] == rot.IDENTITY
        assert pose.positions == ((0.05 * frame, 0.0, 0.0), (0.05 * frame, -1.0, 0.0))
    assert lagging.rotations[0][2] < -0.05
    assert vec.length(vec.sub(dragged.current[0], (1.5, 0.0, 0.0))) == pytest.approx(1.0, rel=0, abs=1e-12)


def test_center空間が回っていても重力は世界の向きで掛ける() -> None:
    chain = hanging(joint(ORIGIN, power=1.0, direction=SIDE))
    center = Rigid((0.0, 2.0, 0.0), Z90)
    tails = bone.start(chain, bone.WORLD, center)
    assert tails.current[0] == pytest.approx((-3.0, 0.0, 0.0), rel=0, abs=1e-15)
    moved, pose = bone.step(chain, tails, bone.WORLD, center, [], H)
    size = math.sqrt(1.01)
    assert pose.positions[1] == pytest.approx((0.1 / size, -1.0 / size, 0.0), rel=0, abs=1e-15)
    assert bone.to_world(center, moved.current[0]) == pytest.approx(pose.positions[1], rel=0, abs=1e-15)
    assert bone.to_local(center, (0.0, 2.0, 5.0)) == pytest.approx((0.0, 0.0, 5.0), rel=0, abs=1e-15)


def test_先端が関節に重なったら骨のrestの向きへ戻す_向きの決まらない場合の規則() -> None:
    chain = hanging(joint(ORIGIN, rotation=Z90))
    tails, pose = bone.step(chain, held(ORIGIN), bone.WORLD, bone.WORLD, [], H)
    assert tails.current[0] == pytest.approx(SIDE, rel=0, abs=1e-15)
    assert pose.rotations[0] == pytest.approx(Z90, rel=0, abs=1e-15)


def test_長さ0の骨は動かさずrestの回転のままにする_0で割らない() -> None:
    chain = Chain(
        (joint(SIDE, rotation=Z90, power=1.0), joint(ORIGIN, power=1.0, direction=(0.0, 1.0, 0.0)), joint(BELOW))
    )
    tails = bone.start(chain, bone.WORLD, bone.WORLD)
    assert flat(tails.current) == pytest.approx([1.0, 0.0, 0.0, 2.0, 0.0, 0.0], rel=0, abs=1e-15)
    tails, pose = bone.step(chain, tails, bone.WORLD, bone.WORLD, [], H)
    assert pose.rotations[0] == Z90
    assert pose.positions[0] == SIDE
    assert pose.positions[1] == SIDE
    assert tails.current[0] == SIDE
    raw: Vector = (1.0, 0.1, 0.0)
    assert tails.current[1] == pytest.approx(vec.add(SIDE, vec.over(raw, vec.length(raw))), rel=0, abs=1e-15)


def test_restの姿勢は親の変換に関節の並進と回転を順に重ねる() -> None:
    chain = Chain((joint((0.0, 1.0, 0.0), rotation=Z90), joint(SIDE, rotation=Z90), joint(SIDE)))
    pose = bone.rest_pose(chain, Rigid((10.0, 0.0, 0.0), Z90))
    assert pose.rotations == (Z90, Z90, rot.IDENTITY)
    assert flat(pose.positions) == pytest.approx([9.0, 0.0, 0.0, 8.0, 0.0, 0.0, 8.0, -1.0, 0.0], rel=0, abs=1e-14)
    moved = bone.step(chain, bone.start(chain, bone.WORLD, bone.WORLD), bone.WORLD, bone.WORLD, [], H)[1]
    assert flat(moved.positions) == pytest.approx(flat(bone.rest_pose(chain, bone.WORLD).positions), rel=0, abs=1e-14)
    assert flat(moved.rotations) == pytest.approx(flat((Z90, Z90, rot.IDENTITY)), rel=0, abs=1e-14)


@pytest.mark.parametrize(
    ("tails", "counts"),
    [
        (Tails((), ()), "前の先端 0、今の先端 0"),
        (Tails((BELOW,), (BELOW, BELOW)), "前の先端 1、今の先端 2"),
        (Tails((BELOW, BELOW), (BELOW,)), "前の先端 2、今の先端 1"),
        (Tails((BELOW, BELOW), (BELOW, BELOW)), "前の先端 2、今の先端 2"),
    ],
)
def test_先端の数が関節と合わなければ計算しない(tails: Tails, counts: str) -> None:
    with pytest.raises(
        ValueError, match=rf"先端の数が合わない\(関節 2、{counts}\)。直し方: 先端は、末端を除く関節の数だけ渡す"
    ):
        bone.step(hanging(joint(ORIGIN)), tails, bone.WORLD, bone.WORLD, [], H)


def test_関節の無い鎖は計算しない() -> None:
    with pytest.raises(ValueError, match="先端の数が合わない"):
        bone.step(Chain(()), Tails((), ()), bone.WORLD, bone.WORLD, [], H)
