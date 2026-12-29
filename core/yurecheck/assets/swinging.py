import math
from collections.abc import Sequence
from dataclasses import dataclass

from yurecheck.assets import avatar
from yurecheck.assets.avatar import Avatar, Hit, Strand
from yurecheck.ruler import bone, rot, vec
from yurecheck.ruler.bone import Capsule, Rigid, Sphere, Tails
from yurecheck.trace.canonical import Vector


@dataclass(frozen=True)
class Tick:
    poses: Sequence[Rigid]
    reset: bool = False


@dataclass(frozen=True)
class Frame:
    poses: tuple[Rigid, ...]
    placed: tuple[Rigid, ...]
    tails: tuple[Tails, ...]


def carried(hit: Hit, placed: Sequence[Rigid]) -> Sphere | Capsule:
    frame, shape = placed[hit.bone], hit.shape
    if isinstance(shape, Sphere):
        return Sphere(bone.to_world(frame, shape.center), shape.radius)
    return Capsule(bone.to_world(frame, shape.head), bone.to_world(frame, shape.tail), shape.radius)


def ordered(strands: Sequence[Strand]) -> list[int]:
    return sorted(range(len(strands)), key=lambda number: strands[number].bones[0])


def follow(found: Avatar, bones: Sequence[int], poses: Sequence[Rigid], placed: list[Rigid]) -> None:
    moved = set(bones)
    for index in range(bones[0], len(placed)):
        parent = found.nodes[index].parent
        if index in moved or parent in moved:
            moved.add(index)
            placed[index] = poses[index] if parent < 0 else bone.under(placed[parent], poses[index])


def checked(found: Avatar, tails: Sequence[Tails] | None, given: Sequence[Rigid], dt: float) -> None:
    if not 0.0 < dt < math.inf:
        raise ValueError(f"刻みの長さ {dt} が正の数でない。直し方: 1刻みの秒数を、0 より大きい有限の数で渡す")
    if len(given) != len(found.nodes):
        raise ValueError(
            f"姿勢の数が節の数と合わない(姿勢 {len(given)}、節 {len(found.nodes)})。"
            "直し方: 全部の節の局所の姿勢を、節の並び順で渡す"
        )
    if not all(math.isfinite(value) for pose in given for value in (*pose.position, *pose.rotation)):
        raise ValueError("姿勢に有限でない数がある。直し方: 位置と回転を有限の数で渡す")
    if tails is not None and len(tails) != len(found.strands):
        raise ValueError(
            f"先端の組の数が鎖の数と合わない(先端 {len(tails)}、鎖 {len(found.strands)})。"
            "直し方: 同じアバターの前の刻みの先端を渡す。初めの刻みとリセットの刻みは None を渡す"
        )


def advanced(found: Avatar, tails: Sequence[Tails] | None, given: Sequence[Rigid], dt: float) -> Frame:
    checked(found, tails, given, dt)
    poses = list(avatar.settled(found, given))
    placed = list(avatar.world(found, poses))
    kept: dict[int, Tails] = {}
    for number in ordered(found.strands):
        strand = found.strands[number]
        parent = found.nodes[strand.bones[0]].parent
        driver = bone.WORLD if parent < 0 else placed[parent]
        center = bone.WORLD if strand.center is None else placed[strand.center]
        colliders = [carried(hit, placed) for hit in strand.hits]
        before = bone.start(strand.chain, driver, center) if tails is None else tails[number]
        kept[number], swung = bone.step(strand.chain, before, driver, center, colliders, dt)
        for index, joint, rotation in zip(strand.bones, strand.chain.joints, swung.rotations, strict=True):
            poses[index] = Rigid(joint.translation, rotation)
        follow(found, strand.bones, poses, placed)
    return Frame(
        tuple(poses),
        tuple(placed),
        tuple(kept[number] for number in range(len(found.strands))),
    )


def swings(found: Avatar, still: Sequence[Rigid], placed: Sequence[Rigid]) -> list[Vector]:
    apart: list[Vector] = []
    for strand in found.strands:
        parent = found.nodes[strand.bones[0]].parent
        turned = rot.conjugate((bone.WORLD if parent < 0 else still[parent]).rotation)
        apart.extend(
            rot.rotate(turned, vec.sub(placed[index].position, still[index].position)) for index in strand.bones
        )
    return apart


def run(found: Avatar, ticks: Sequence[Tick], dt: float) -> tuple[Frame, ...]:
    frames: list[Frame] = []
    for tick in ticks:
        tails = None if tick.reset or not frames else frames[-1].tails
        frames.append(advanced(found, tails, tick.poses, dt))
    return tuple(frames)
