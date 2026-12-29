from yurecheck.assets import avatar, counting
from yurecheck.assets.avatar import Avatar, Hit, Node, Strand
from yurecheck.assets.census import Body, Counts
from yurecheck.ruler.bone import Capsule, Chain, Joint, Rigid, Sphere
from yurecheck.ruler.rot import IDENTITY
from yurecheck.synthetic import dress, humanoid
from yurecheck.trace.canonical import Vector

ORIGIN: Vector = (0.0, 0.0, 0.0)
BALL = Hit(0, Sphere(ORIGIN, 0.1))
PILL = Hit(0, Capsule(ORIGIN, (0.0, 1.0, 0.0), 0.1))
MOVED = Hit(1, Sphere(ORIGIN, 0.1))


def strand(bones: tuple[int, ...], *hits: Hit) -> Strand:
    joint = Joint(ORIGIN, IDENTITY, 0.0, 1.0, 0.0, (0.0, -1.0, 0.0), 0.5)
    return Strand("strand", None, bones, Chain((joint,) * len(bones)), hits)


def body(*strands: Strand) -> Avatar:
    return Avatar(tuple(Node(f"node{index}", index - 1, Rigid(ORIGIN, IDENTITY)) for index in range(9)), strands, ())


def test_鎖をまたいで使う骨とコライダーは1つと数え検査数は鎖ごとに足す() -> None:
    found = counting.counted(body(strand((2, 3, 4), BALL, PILL), strand((4, 5), PILL, MOVED), strand((6,))))
    assert found.counts == Counts(components=3, affected_transforms=5, colliders=3, collision_checks=3 * 2 + 2 * 2)


def test_同じ鎖が同じコライダーを2回指しても1回と数える() -> None:
    assert counting.counted(body(strand((2, 3), BALL, BALL))).counts == Counts(1, 2, 1, 2)


def test_揺れもメッシュも無い体は全部0になる() -> None:
    assert counting.counted(body()) == Body(0, Counts(0, 0, 0, 0))


def test_読んだVRMのボーンはメッシュの付く骨を重複なく数える() -> None:
    found = avatar.load(dress.glb(0.25, 0.5, 0.75))
    used = {index for worn in found.worn for index in worn.bones}
    assert len(found.worn) > 1
    assert 0 < len(used) <= len(found.nodes)
    assert counting.counted(found).bones == len(used)
    assert len(used) >= len(humanoid.BONES)
