import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from yurecheck.ruler import abi, bone, ribbon, rot
from yurecheck.ruler.bone import Capsule, Chain, Joint, Rigid, Tails
from yurecheck.ruler.ribbon import Distance, Ribbon, Sphere
from yurecheck.ruler.rot import Quat
from yurecheck.synthetic import golden
from yurecheck.trace import manifest
from yurecheck.trace.canonical import Vector

FORMAT = golden.FORMAT
DIRECTORY = manifest.SCHEMAS.parent / "vectors"
DT = 1.0 / 60.0
DOWN: Vector = (0.0, -9.80665, 0.0)
ORIGIN: Vector = (0.0, 0.0, 0.0)


@dataclass(frozen=True)
class RibbonScenario:
    cloth: Ribbon
    start: tuple[Vector, ...]
    spheres: tuple[Sphere, ...]
    dt: float
    pins: tuple[Mapping[int, Vector], ...]


def numbers(*values: float) -> str:
    return " ".join(value.hex() for value in values)


def setup_lines(scenario: RibbonScenario) -> list[str]:
    cloth = scenario.cloth
    return [
        FORMAT,
        "kind ribbon",
        f"dt {numbers(scenario.dt)}",
        f"gravity {numbers(*cloth.gravity)}",
        f"iterations {cloth.iterations}",
        f"inverse_mass {numbers(*cloth.inverse_mass)}",
        *(
            f"constraint {found.first} {found.second} {numbers(found.rest, found.compliance)}"
            for found in cloth.constraints
        ),
        *(f"sphere {numbers(*found.center, found.radius)}" for found in scenario.spheres),
        *(f"position {numbers(*found)}" for found in scenario.start),
    ]


def ribbon_text(scenario: RibbonScenario) -> str:
    lines = setup_lines(scenario)
    state = ribbon.at_rest(scenario.start)
    for pins in scenario.pins:
        state = ribbon.step(scenario.cloth, state, pins, scenario.spheres, scenario.dt)
        lines.append("step")
        lines.extend(f"pin {index} {numbers(*pins[index])}" for index in sorted(pins))
        lines.extend(f"expect {numbers(*found)}" for found in state.positions)
    return "\n".join(lines) + "\n"


def swaying(frame: int) -> Mapping[int, Vector]:
    shift = 0.15 * math.sin(2.0 * math.pi * 1.5 * frame * DT)
    return {0: (shift, 1.5, 0.0), 1: (0.2 + shift, 1.5, 0.02 * frame * DT)}


def falling() -> RibbonScenario:
    cloth = Ribbon((1.0,), (), DOWN, 1)
    free: Mapping[int, Vector] = {}
    return RibbonScenario(cloth, ((0.25, 2.0, -0.5),), (), DT, (free,) * 30)


def swinging() -> RibbonScenario:
    edges = [(0, 2), (1, 3), (2, 4), (3, 5), (2, 3), (4, 5)]
    crossing = [(0, 3), (2, 5)]
    start: tuple[Vector, ...] = (
        (0.0, 1.5, 0.0),
        (0.2, 1.5, 0.0),
        (0.0, 1.3, 0.0),
        (0.2, 1.3, 0.0),
        (0.0, 1.1, 0.0),
        (0.2, 1.1, 0.0),
    )
    constraints = (
        *(Distance(first, second, 0.2, 0.0) for first, second in edges),
        *(Distance(first, second, math.sqrt(0.08), 1e-6) for first, second in crossing),
    )
    cloth = Ribbon((0.0, 0.0, 1.0, 1.0, 2.0, 0.5), constraints, DOWN, 4)
    spheres = (Sphere((0.25, 1.2, 0.05), 0.12), Sphere((-0.1, 1.0, 0.0), 0.1))
    return RibbonScenario(cloth, start, spheres, DT, tuple(swaying(frame) for frame in range(1, 91)))


def cornered() -> RibbonScenario:
    constraints = (Distance(0, 1, 0.5, 0.0), Distance(2, 3, 0.5, 0.0), Distance(3, 4, 0.25, 1e-4))
    start: tuple[Vector, ...] = (
        ORIGIN,
        (0.0, 2.0, 0.0),
        (0.3, 0.3, 0.3),
        (0.3, 0.3, 0.3),
        (1.0, 1.0, 1.0),
        (2.0, 2.0, 2.0),
    )
    cloth = Ribbon((0.0, 0.0, 1.0, 1.0, 1.0, 1.0), constraints, ORIGIN, 2)
    spheres = (Sphere((1.0, 1.0, 1.0), 0.25), Sphere((2.0, 2.0, 2.0), 0.25))
    pins = {0: ORIGIN, 1: (0.0, 2.0, 0.0)}
    return RibbonScenario(cloth, start, spheres, DT, (pins,) * 3)


@dataclass(frozen=True)
class BoneFrame:
    driver: Rigid
    center: Rigid
    colliders: tuple[bone.Sphere | Capsule, ...]


@dataclass(frozen=True)
class BoneScenario:
    chain: Chain
    tails: Tails
    dt: float
    frames: tuple[BoneFrame, ...]


def joint_line(joint: Joint) -> str:
    found = numbers(
        *joint.translation,
        *joint.rotation,
        joint.hit_radius,
        joint.stiffness,
        joint.gravity_power,
        *joint.gravity_dir,
        joint.drag_force,
    )
    return f"joint {found}"


def collider_line(collider: bone.Sphere | Capsule) -> str:
    if isinstance(collider, Capsule):
        return f"capsule {numbers(*collider.head, *collider.tail, collider.radius)}"
    return f"sphere {numbers(*collider.center, collider.radius)}"


def frame_lines(frame: BoneFrame) -> list[str]:
    return [
        "step",
        f"driver {numbers(*frame.driver.position, *frame.driver.rotation)}",
        f"center {numbers(*frame.center.position, *frame.center.rotation)}",
        *map(collider_line, frame.colliders),
    ]


def bone_text(scenario: BoneScenario) -> str:
    tails = scenario.tails
    lines = [
        FORMAT,
        "kind bone",
        f"dt {numbers(scenario.dt)}",
        *map(joint_line, scenario.chain.joints),
        *(f"tail {numbers(*before, *now)}" for before, now in zip(tails.previous, tails.current, strict=True)),
    ]
    for frame in scenario.frames:
        tails, pose = bone.step(scenario.chain, tails, frame.driver, frame.center, frame.colliders, scenario.dt)
        lines.extend(frame_lines(frame))
        lines.extend(f"expect_rotation {numbers(*found)}" for found in pose.rotations)
        lines.extend(f"expect_position {numbers(*found)}" for found in pose.positions)
        lines.extend(f"expect_tail {numbers(*found)}" for found in tails.current)
    return "\n".join(lines) + "\n"


def turned(axis: Vector, angle: float) -> Quat:
    half = math.sin(angle / 2.0)
    return (axis[0] * half, axis[1] * half, axis[2] * half, math.cos(angle / 2.0))


def strand() -> Chain:
    return Chain(
        (
            Joint((0.0, 1.5, 0.0), rot.IDENTITY, 0.02, 1.0, 0.3, (0.0, -1.0, 0.0), 0.4),
            Joint((0.0, -0.12, 0.01), turned((1.0, 0.0, 0.0), 0.2), 0.02, 0.6, 0.4, (0.0, -1.0, 0.0), 0.3),
            Joint((0.0, -0.1, 0.0), rot.IDENTITY, 0.015, 0.2, 0.5, (0.1, -1.0, 0.0), 0.2),
            Joint((0.0, -0.08, 0.0), rot.IDENTITY, 0.0, 0.0, 0.0, (0.0, -1.0, 0.0), 0.0),
        )
    )


def carried(frame: int) -> Rigid:
    time = frame * DT
    position: Vector = (
        0.2 * math.sin(2.0 * math.pi * 0.8 * time),
        0.05 * math.sin(2.0 * math.pi * 1.6 * time),
        0.1 * time,
    )
    return Rigid(position, turned((0.0, 1.0, 0.0), 0.6 * math.sin(2.0 * math.pi * 0.5 * time)))


def tossed() -> BoneScenario:
    chain = strand()
    colliders = (
        bone.Sphere((0.05, 1.3, 0.0), 0.06),
        Capsule((-0.15, 1.25, -0.1), (-0.15, 1.25, 0.1), 0.04),
    )
    frames = tuple(BoneFrame(carried(frame), bone.WORLD, colliders) for frame in range(1, 121))
    return BoneScenario(chain, bone.start(chain, carried(0), bone.WORLD), DT, frames)


def anchored(frame: int) -> Rigid:
    driver = carried(frame)
    return Rigid((driver.position[0], 0.0, driver.position[2]), driver.rotation)


def centered() -> BoneScenario:
    chain = strand()
    frames = tuple(BoneFrame(carried(frame), anchored(frame), ()) for frame in range(1, 61))
    return BoneScenario(chain, bone.start(chain, carried(0), anchored(0)), DT, frames)


def plain(
    translation: Vector, rotation: Quat = rot.IDENTITY, power: float = 0.0, direction: Vector = (0.0, -1.0, 0.0)
) -> Joint:
    return Joint(translation, rotation, 0.0, 0.0, power, direction, 0.0)


def still(chain: Chain, tails: Tails, count: int, *colliders: tuple[bone.Sphere | Capsule, ...]) -> BoneScenario:
    around = colliders or ((),)
    frames = tuple(BoneFrame(bone.WORLD, bone.WORLD, around[frame % len(around)]) for frame in range(count))
    return BoneScenario(chain, tails, DT, frames)


def opposite() -> BoneScenario:
    chain = Chain((plain(ORIGIN), plain((0.0, -1.0, 0.0))))
    return still(chain, Tails(((0.0, 1.0, 0.0),), ((0.0, 1.0, 0.0),)), 2)


def collapsed() -> BoneScenario:
    chain = Chain((plain(ORIGIN, turned((0.0, 0.0, 1.0), math.pi / 2.0)), plain((0.0, -1.0, 0.0))))
    return still(chain, Tails((ORIGIN,), (ORIGIN,)), 2)


def zero_length() -> BoneScenario:
    chain = Chain(
        (
            plain((1.0, 0.0, 0.0), turned((0.0, 0.0, 1.0), math.pi / 2.0), 1.0),
            plain(ORIGIN, rot.IDENTITY, 1.0, (0.0, 1.0, 0.0)),
            plain((0.0, -1.0, 0.0)),
        )
    )
    return still(chain, bone.start(chain, bone.WORLD, bone.WORLD), 3)


def buried() -> BoneScenario:
    chain = Chain((plain(ORIGIN), plain((0.0, -1.0, 0.0))))
    below: Vector = (0.0, -1.0, 0.0)
    return still(
        chain,
        bone.start(chain, bone.WORLD, bone.WORLD),
        4,
        (bone.Sphere(below, 0.5),),
        (Capsule(below, below, 0.25),),
    )


def texts() -> Mapping[str, str]:
    return {
        "ribbon_falling": ribbon_text(falling()),
        "ribbon_swinging": ribbon_text(swinging()),
        "ribbon_cornered": ribbon_text(cornered()),
        "bone_swaying": bone_text(tossed()),
        "bone_centered": bone_text(centered()),
        "bone_opposite": bone_text(opposite()),
        "bone_collapsed": bone_text(collapsed()),
        "bone_zero_length": bone_text(zero_length()),
        "bone_buried": bone_text(buried()),
        "abi": abi.text(),
        **golden.texts(),
    }


def file_name(name: str) -> str:
    return f"{name}.vectors"


def write_all(directory: Path, found: Mapping[str, str]) -> Sequence[Path]:
    directory.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for name, text in found.items():
        path = directory / file_name(name)
        path.write_text(text, encoding="utf-8", newline="\n")
        written.append(path)
    return written
