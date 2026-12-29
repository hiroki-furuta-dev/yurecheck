import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

from yurecheck.assets import avatar
from yurecheck.assets.avatar import Avatar
from yurecheck.assets.swinging import Tick
from yurecheck.ruler import rot, vec
from yurecheck.ruler.bone import Rigid
from yurecheck.ruler.rot import Quat
from yurecheck.trace.canonical import UP, Vector
from yurecheck.trace.manifest import Rejected
from yurecheck.trace.tags import Tag

FPS = 60
SECONDS = 8.0
IDLE_S = 1.0
MOVING = 2.0 / 3.0
ORIGIN: Vector = (0.0, 0.0, 0.0)
LOOK = math.radians(40.0)
STEP_M = 0.25
HOP_M = 0.3
SIDE_M = 0.03
BOB_M = 0.02
TWIST = math.radians(8.0)
SWING_HZ = 1.0
HOP_HZ = 2.0
SPIN_HZ = 0.5


@dataclass(frozen=True)
class Beat:
    shift: Vector = ORIGIN
    spin: float = 0.0
    look: float = 0.0


@dataclass(frozen=True)
class Clip:
    name: str
    fps: int
    ticks: tuple[Tick, ...]
    marks: tuple[Tag, ...]


type Motion = Callable[[float, float], Beat]


def rounds(seconds: float, rate: float) -> int:
    return max(1, round(seconds * rate))


def swung(share: float, count: int) -> float:
    return min(1.0, share * count) * math.sin(math.tau * count * share)


def head_turn(share: float, seconds: float) -> Beat:
    return Beat(look=LOOK * swung(share, rounds(seconds, SWING_HZ)))


def step_stop(share: float, seconds: float) -> Beat:
    return Beat((0.0, 0.0, STEP_M * swung(share, rounds(seconds, SWING_HZ))))


def hop(share: float, seconds: float) -> Beat:
    part = share * rounds(seconds, HOP_HZ) % 1.0
    return Beat((0.0, 4.0 * HOP_M * part * (1.0 - part), 0.0))


def spin(share: float, seconds: float) -> Beat:
    return Beat(spin=math.tau * rounds(seconds, SPIN_HZ) * share * share)


def walk_sway(share: float, seconds: float) -> Beat:
    count = rounds(seconds, SWING_HZ)
    side = swung(share, count)
    return Beat((SIDE_M * side, BOB_M * swung(share, 2 * count), 0.0), TWIST * side)


MOTIONS: Mapping[str, Motion] = {
    "head_turn": head_turn,
    "step_stop": step_stop,
    "hop": hop,
    "spin": spin,
    "walk_sway": walk_sway,
}


def above(found: Avatar, placed: Sequence[Rigid], index: int) -> Quat:
    parent = found.nodes[index].parent
    return rot.IDENTITY if parent < 0 else placed[parent].rotation


def turned(found: Avatar, placed: Sequence[Rigid], index: int, axis: Vector, angle: float) -> Quat:
    parent = above(found, placed, index)
    x, y, z = vec.scale(axis, math.sin(angle / 2.0))
    turn = (x, y, z, math.cos(angle / 2.0))
    whole = rot.multiply(turn, rot.multiply(parent, found.nodes[index].rest.rotation))
    return rot.multiply(rot.conjugate(parent), whole)


def shifted(found: Avatar, placed: Sequence[Rigid], index: int, shift: Vector) -> Vector:
    own = rot.rotate(rot.conjugate(above(found, placed, index)), shift)
    return vec.add(found.nodes[index].rest.position, own)


def bone_of(found: Avatar, name: str) -> int:
    if name not in found.humanoid:
        raise Rejected(f"人型の骨 {name} が無い。直し方: VRMC_vrm の humanBones に {name} の節の番号を書く")
    return found.humanoid[name]


def posed(found: Avatar, placed: Sequence[Rigid], beat: Beat) -> tuple[Rigid, ...]:
    poses = [node.rest for node in found.nodes]
    hips = bone_of(found, "hips")
    poses[hips] = Rigid(shifted(found, placed, hips, beat.shift), turned(found, placed, hips, UP, beat.spin))
    looking = [found.humanoid[name] for name in ("neck",) if name in found.humanoid]
    looking.append(bone_of(found, "head"))
    for index in looking:
        turn = turned(found, placed, index, UP, beat.look / len(looking))
        poses[index] = Rigid(poses[index].position, turn)
    return tuple(poses)


def marked(fps: int, seconds: float) -> tuple[Tag, ...]:
    if fps < 1 or not 0.0 < seconds < math.inf:
        raise Rejected(f"1秒の刻み {fps} か長さ {seconds} 秒が正でない。直し方: どちらも 0 より大きい有限の数で渡す")
    still = round(IDLE_S * fps)
    left = round(seconds * fps) - 2 * still
    moving = round(left * MOVING)
    if not 0 < moving < left:
        raise Rejected(f"長さ {seconds} 秒では、動きと収まりの区間が残らない。直し方: 前後の静止の 2 秒より長くする")
    return (
        *(Tag.IDLE,) * still,
        *(Tag.MOVE,) * moving,
        *(Tag.SETTLE,) * (left - moving),
        *(Tag.IDLE,) * still,
    )


def clip(found: Avatar, name: str, fps: int = FPS, seconds: float = SECONDS) -> Clip:
    if name not in MOTIONS:
        raise Rejected(f"動き {name} が無い。直し方: 次のどれかを書く: {', '.join(MOTIONS)}")
    marks = marked(fps, seconds)
    first, moving = marks.index(Tag.MOVE), marks.count(Tag.MOVE)
    placed = avatar.world(found, [node.rest for node in found.nodes])
    shares = [min(max(index + 1 - first, 0) / moving, 1.0) for index in range(len(marks))]
    ticks = tuple(Tick(posed(found, placed, MOTIONS[name](share, moving / fps))) for share in shares)
    return Clip(name, fps, ticks, marks)
