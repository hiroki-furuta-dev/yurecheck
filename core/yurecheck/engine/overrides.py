import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace

from yurecheck.assets.avatar import Avatar, Hit, Strand
from yurecheck.ruler.bone import Chain, Joint
from yurecheck.search import knobs
from yurecheck.search.knobs import Knob, Space, Timing
from yurecheck.trace.manifest import Rejected

WHOLE = "全部の鎖"
STIFFNESS = "stiffness_scale"
DRAG = "drag_force"
GRAVITY = "gravity_power_scale"
HIT = "hit_radius_scale"
COLLIDER = "colliders.radius_scale"


@dataclass(frozen=True)
class Group:
    name: str
    strands: tuple[int, ...]


def reach(strand: Strand) -> float:
    return math.fsum(math.hypot(*joint.translation) for joint in strand.chain.joints[1:])


def grouped(found: Avatar, wanted: Sequence[str] = ()) -> tuple[Group, ...]:
    swaying_ = {number: strand.name for number, strand in enumerate(found.strands) if reach(strand) > 0.0}
    groups = tuple(
        Group(text or WHOLE, tuple(number for number, name in swaying_.items() if text in name))
        for text in (wanted or ("",))
    )
    for group in groups:
        if not group.strands:
            raise Rejected(
                f"{group.name} に当たる、長さのある揺れの鎖が無い。"
                f"直し方: 次の名前の一部を書く: {', '.join(dict.fromkeys(swaying_.values()))}"
            )
    owned = [number for group in groups for number in group.strands]
    repeated = sorted({swaying_[number] for number in owned if owned.count(number) > 1})
    if repeated:
        raise Rejected(f"2つの組に入る鎖がある: {', '.join(repeated)}。直し方: 組の名前を、重ならないように書く")
    return groups


def moving(found: Avatar, group: Group) -> list[Joint]:
    return [joint for number in group.strands for joint in found.strands[number].chain.joints[:-1]]


def mean_drag(found: Avatar, group: Group) -> float:
    drags = [joint.drag_force for joint in moving(found, group)]
    return math.fsum(drags) / len(drags)


def touching(found: Avatar, groups: Sequence[Group]) -> frozenset[Hit]:
    return frozenset(hit for group in groups for number in group.strands for hit in found.strands[number].hits)


def label(number: int, name: str) -> str:
    return f"group{number}.{name}"


def space(found: Avatar, groups: Sequence[Group]) -> Space:
    made: list[Knob] = []

    def add(name: str, low: float, high: float, default: float, part: str, timing: Timing) -> None:
        made.append(Knob(name, low, high, "1", default, part, timing, None, name))

    for number, group in enumerate(groups):
        joints = moving(found, group)
        hitting = [
            joint
            for index in group.strands
            if found.strands[index].hits
            for joint in found.strands[index].chain.joints[:-1]
        ]
        if any(joint.stiffness != 0.0 for joint in joints):
            add(label(number, STIFFNESS), 0.25, 4.0, 1.0, group.name, Timing.NEXT_TICK)
        add(label(number, DRAG), 0.0, 1.0, mean_drag(found, group), group.name, Timing.NEXT_TICK)
        if any(joint.gravity_power != 0.0 for joint in joints):
            add(label(number, GRAVITY), 0.0, 2.0, 1.0, group.name, Timing.NEXT_TICK)
        if any(joint.hit_radius != 0.0 for joint in hitting):
            add(label(number, HIT), 0.5, 2.0, 1.0, group.name, Timing.NEXT_TICK)
    if any(hit.shape.radius != 0.0 for hit in touching(found, groups)):
        add(COLLIDER, 0.8, 1.25, 1.0, "当たり判定", Timing.REBUILD)
    return Space(tuple(made))


def tuned(strand: Strand, values: Mapping[str, float], number: int, drag: float) -> Strand:
    stiff, heavy, thick = (values.get(label(number, name), 1.0) for name in (STIFFNESS, GRAVITY, HIT))
    shift = values[label(number, DRAG)] - drag

    def changed(joint: Joint) -> Joint:
        return replace(
            joint,
            stiffness=joint.stiffness * stiff,
            drag_force=min(1.0, max(0.0, joint.drag_force + shift)),
            gravity_power=joint.gravity_power * heavy,
            hit_radius=joint.hit_radius * thick,
        )

    *joints, last = strand.chain.joints
    return replace(strand, chain=Chain((*(changed(joint) for joint in joints), last)))


def resized(hit: Hit, scale: float) -> Hit:
    return replace(hit, shape=replace(hit.shape, radius=hit.shape.radius * scale))


def applied(found: Avatar, groups: Sequence[Group], values: Mapping[str, float]) -> Avatar:
    names = {knob.name for knob in space(found, groups).knobs}
    if set(values) != names:
        raise Rejected(
            f"つまみの名前が宣言と違う: {', '.join(sorted(set(values) ^ names))}。"
            "直し方: space が作ったつまみの値を全部渡す"
        )
    strands = list(found.strands)
    for number, group in enumerate(groups):
        drag = mean_drag(found, group)
        for index in group.strands:
            strands[index] = tuned(strands[index], values, number, drag)
    shared, scale = touching(found, groups), values.get(COLLIDER, 1.0)
    return replace(
        found,
        strands=tuple(
            replace(strand, hits=tuple(resized(hit, scale) if hit in shared else hit for hit in strand.hits))
            for strand in strands
        ),
    )


def overridden(found: Avatar, wanted: Sequence[str], values: Mapping[str, float]) -> Avatar:
    groups = grouped(found, wanted)
    made = space(found, groups)
    whole = {**knobs.named(made, knobs.original(made)), **values}
    trial = applied(found, groups, whole)
    for knob in made.knobs:
        knobs.effective(knob, whole[knob.name])
    return trial
