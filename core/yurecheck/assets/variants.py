from collections.abc import Callable, Mapping
from dataclasses import replace

from yurecheck.assets.avatar import Avatar, Strand
from yurecheck.ruler.bone import Chain, Joint
from yurecheck.trace.manifest import Rejected

STIFF = 10.0
STIFF_LEAST = 1.0
STIFF_SLIP = 0.2
LOOSE = 0.1
LOOSE_DRAG = 0.2


def firmer(joint: Joint) -> Joint:
    return replace(
        joint,
        stiffness=STIFF * max(joint.stiffness, STIFF_LEAST),
        drag_force=1.0 - STIFF_SLIP * (1.0 - joint.drag_force),
    )


def softer(joint: Joint) -> Joint:
    return replace(joint, stiffness=LOOSE * joint.stiffness, drag_force=LOOSE_DRAG * joint.drag_force)


def kept(strand: Strand) -> Strand:
    return strand


def stiff(strand: Strand) -> Strand:
    return replace(strand, chain=Chain(tuple(firmer(joint) for joint in strand.chain.joints)))


def loose(strand: Strand) -> Strand:
    return replace(strand, chain=Chain(tuple(softer(joint) for joint in strand.chain.joints)))


def bare(strand: Strand) -> Strand:
    return replace(strand, hits=())


VARIANTS: Mapping[str, Callable[[Strand], Strand]] = {
    "default": kept,
    "stiff": stiff,
    "loose": loose,
    "no_colliders": bare,
}


def applied(found: Avatar, name: str) -> Avatar:
    if name not in VARIANTS:
        raise Rejected(f"変種 {name} が無い。直し方: 次のどれかを書く: {', '.join(VARIANTS)}")
    return replace(found, strands=tuple(VARIANTS[name](strand) for strand in found.strands))
