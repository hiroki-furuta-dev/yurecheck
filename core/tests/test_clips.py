import itertools
import math
from dataclasses import replace

import pytest
from yurecheck.assets import avatar, clips
from yurecheck.assets.avatar import Avatar, Node
from yurecheck.assets.clips import Clip
from yurecheck.engine import suite
from yurecheck.ruler import rot, vec
from yurecheck.ruler.bone import Rigid
from yurecheck.ruler.rot import Quat
from yurecheck.synthetic import dress
from yurecheck.trace.canonical import FRONT, LEFT, UP, Vector
from yurecheck.trace.manifest import Rejected
from yurecheck.trace.tags import Tag

SKEW: Quat = rot.normalized((0.3, 0.5, -0.2, 0.7))
ASKEW: Quat = rot.normalized((-0.4, 0.1, 0.6, 0.5))
HIPS, NECK, HEAD = 1, 2, 3
BODY = Avatar(
    (
        Node("root", -1, Rigid((0.1, 0.0, 0.2), SKEW)),
        Node("a", 0, Rigid((0.0, 1.0, 0.0), ASKEW)),
        Node("b", 1, Rigid((0.2, 0.3, 0.0), SKEW)),
        Node("head 1", 2, Rigid((0.0, 0.1, 0.1), ASKEW)),
    ),
    (),
    (),
    {"hips": HIPS, "neck": NECK, "head": HEAD},
)
RESTS = [node.rest for node in BODY.nodes]
PLACED = avatar.world(BODY, RESTS)
FIRST, STOP = 60, 300


def turn(axis: Vector, angle: float) -> Quat:
    x, y, z = vec.scale(axis, math.sin(angle / 2.0))
    return (x, y, z, math.cos(angle / 2.0))


def same(one: Quat, other: Quat) -> bool:
    return abs(sum(a * b for a, b in zip(one, other, strict=True))) == pytest.approx(1.0, abs=1e-12)


def placed(clip: Clip, tick: int, found: Avatar = BODY) -> tuple[Rigid, ...]:
    return avatar.world(found, clip.ticks[tick].poses)


def moves(clip: Clip, index: int) -> list[Vector]:
    return [
        vec.sub(avatar.world(BODY, tick.poses)[index].position, PLACED[index].position)
        for tick in clip.ticks[FIRST - 1 : STOP]
    ]


def yaws(clip: Clip, index: int) -> list[float]:
    found: list[float] = []
    for tick in clip.ticks[FIRST - 1 : STOP]:
        now = avatar.world(BODY, tick.poses)[index].rotation
        change = rot.multiply(now, rot.conjugate(PLACED[index].rotation))
        facing = rot.rotate(change, FRONT)
        assert rot.rotate(change, UP) == pytest.approx(UP, abs=1e-12)
        found.append(math.degrees(math.atan2(facing[0], facing[2])))
    return found


@pytest.mark.parametrize("axis", [UP, LEFT, FRONT])
@pytest.mark.parametrize("index", [0, HIPS, HEAD])
def test_回す軸は世界の軸_骨の局所の軸と親の向きが傾いていても(axis: Vector, index: int) -> None:
    poses = list(RESTS)
    poses[index] = Rigid(RESTS[index].position, clips.turned(BODY, PLACED, index, axis, 0.7))
    found = avatar.world(BODY, poses)[index]
    assert found.position == PLACED[index].position
    assert same(found.rotation, rot.multiply(turn(axis, 0.7), PLACED[index].rotation))


def test_ずらす向きは世界の向き_親が傾いていても() -> None:
    poses = list(RESTS)
    poses[HIPS] = Rigid(clips.shifted(BODY, PLACED, HIPS, (0.1, 0.2, -0.3)), RESTS[HIPS].rotation)
    found = avatar.world(BODY, poses)[HIPS].position
    assert vec.sub(found, PLACED[HIPS].position) == pytest.approx((0.1, 0.2, -0.3), abs=1e-12)


@pytest.mark.parametrize("name", clips.MOTIONS)
def test_動きは8秒_前後に1秒の静止_動きのすぐ後に収まりの印が付く(name: str) -> None:
    clip = clips.clip(BODY, name)
    assert (clip.name, clip.fps, len(clip.ticks)) == (name, 60, 480)
    spans = [(tag, len(list(group))) for tag, group in itertools.groupby(clip.marks)]
    assert spans == [(Tag.IDLE, 60), (Tag.MOVE, 240), (Tag.SETTLE, 120), (Tag.IDLE, 60)]
    changed = [one.poses != other.poses for one, other in itertools.pairwise(clip.ticks)]
    assert not any(changed[: FIRST - 1])
    assert all(changed[FIRST - 1 : STOP - 1])
    assert not any(changed[STOP - 1 :])
    for index, node in enumerate(BODY.nodes):
        assert clip.ticks[0].poses[index].position == pytest.approx(node.rest.position)
        assert same(clip.ticks[0].poses[index].rotation, node.rest.rotation)


@pytest.mark.parametrize("name", clips.MOTIONS)
def test_動きの終わりは勢いが残ったまま元の姿勢で急に止まる(name: str) -> None:
    clip = clips.clip(BODY, name)
    end, before = placed(clip, STOP - 1), placed(clip, STOP - 2)
    for now, rest in zip(end, PLACED, strict=True):
        assert now.position == pytest.approx(rest.position, abs=1e-12)
        assert same(now.rotation, rest.rotation)
    shift = math.dist(end[HIPS].position, before[HIPS].position) * 60.0
    share = abs(sum(a * b for a, b in zip(end[HEAD].rotation, before[HEAD].rotation, strict=True)))
    turning = 2.0 * math.degrees(math.acos(min(share, 1.0))) * 60.0
    assert shift > 0.2 or turning > 200.0


def test_首振りは首と頭で半分ずつ左右に振る_腰は動かない() -> None:
    clip = clips.clip(BODY, "head_turn")
    head, neck = yaws(clip, HEAD), yaws(clip, NECK)
    assert neck == pytest.approx([value / 2.0 for value in head], abs=1e-9)
    assert (max(head), min(head)) == pytest.approx((40.0, -40.0), abs=0.01)
    assert head[15] == pytest.approx(10.0)
    assert head[75] == pytest.approx(40.0)
    assert all(tick.poses[HIPS].position == clip.ticks[0].poses[HIPS].position for tick in clip.ticks)
    assert yaws(clip, HIPS) == pytest.approx([0.0] * 241, abs=1e-9)


def test_首の無い体は頭だけで同じ角度を振る() -> None:
    found = replace(BODY, humanoid={"hips": HIPS, "head": HEAD})
    clip = clips.clip(found, "head_turn")
    assert yaws(clip, HEAD) == pytest.approx(yaws(clips.clip(BODY, "head_turn"), HEAD), abs=1e-9)
    assert clip.ticks[100].poses[NECK] == RESTS[NECK]


def test_踏み込みは腰を前後だけに動かす() -> None:
    found = moves(clips.clip(BODY, "step_stop"), HIPS)
    assert max(math.hypot(x, y) for x, y, _ in found) < 1e-12
    ahead = [z for _, _, z in found]
    assert (max(ahead), min(ahead)) == pytest.approx((0.25, -0.25), abs=1e-4)
    assert ahead[-1] > ahead[-2]


def test_跳ねは腰を上だけに動かし_0_5秒ごとに着く() -> None:
    found = moves(clips.clip(BODY, "hop"), HIPS)
    assert max(math.hypot(x, z) for x, _, z in found) < 1e-12
    high = [y for _, y, _ in found]
    assert min(high) > -1e-12
    assert high[15::30] == pytest.approx([0.3] * 8)
    assert high[::30] == pytest.approx([0.0] * 9, abs=1e-12)
    assert high[5] == pytest.approx(0.3 * 4.0 * 5.0 * 25.0 / 900.0)


def test_体回しは縦の軸で2回まわる_だんだん速く() -> None:
    found = yaws(clips.clip(BODY, "spin"), HIPS)
    steps = [(after - before) % 360.0 for before, after in itertools.pairwise(found)]
    assert sum(steps) == pytest.approx(720.0)
    assert steps == sorted(steps)
    assert found[60] == pytest.approx(45.0)


def test_歩きは腰を左右に1回揺らす間に上下に2回揺らし_わずかにひねる() -> None:
    clip = clips.clip(BODY, "walk_sway")
    found = moves(clip, HIPS)
    assert [z for _, _, z in found] == pytest.approx([0.0] * 241, abs=1e-12)
    assert found[75] == pytest.approx((0.03, 0.0, 0.0), abs=1e-12)
    assert found[67][:2] == pytest.approx((0.03 * math.sin(math.tau * 67 / 60), 0.02 * math.sin(math.tau * 67 / 30)))
    assert yaws(clip, HIPS)[75] == pytest.approx(8.0)
    assert found[8][:2] == pytest.approx(
        (0.03 * 8 / 60 * math.sin(math.tau * 8 / 60), 0.02 * 16 / 60 * math.sin(math.tau * 8 / 30))
    )


def test_1秒の刻みと長さを変えられる_ごく短い動きも1回は動く() -> None:
    clip = clips.clip(BODY, "spin", 30, 2.5)
    counts = [clip.marks.count(tag) for tag in (Tag.IDLE, Tag.MOVE, Tag.SETTLE)]
    assert (clip.fps, len(clip.ticks), counts) == (30, 75, [60, 10, 5])
    turned = rot.multiply(placed(clip, 34)[HIPS].rotation, rot.conjugate(PLACED[HIPS].rotation))
    assert same(turned, turn(UP, math.tau / 4.0))


@pytest.mark.parametrize(("fps", "seconds"), [(0, 8.0), (60, 0.0), (60, math.inf), (60, math.nan), (60, 2.0), (1, 3.0)])
def test_区間を作れない長さは拒む(fps: int, seconds: float) -> None:
    with pytest.raises(Rejected, match="直し方: "):
        clips.clip(BODY, "hop", fps, seconds)


def test_無い動きと_要る骨の無い体は拒む() -> None:
    with pytest.raises(Rejected, match="動き jump が無い。直し方: 次のどれかを書く: head_turn, step_stop, hop, spin"):
        clips.clip(BODY, "jump")
    for name in ("hips", "head"):
        kept = {key: index for key, index in BODY.humanoid.items() if key != name}
        with pytest.raises(Rejected, match=f"人型の骨 {name} が無い。直し方: "):
            clips.clip(replace(BODY, humanoid=kept), "spin")


def test_評価用の動きは約束の試験の一式に入らない() -> None:
    names = {entry.name for entry in suite.cases()}
    assert not any(motion in name for name in names for motion in clips.MOTIONS)
    assert clips.clip(avatar.load(dress.glb(0.25, 0.5, 0.75)), "spin").fps == 60
