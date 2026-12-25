from collections.abc import Sequence
from dataclasses import dataclass

from yurecheck.ruler import rot, vec
from yurecheck.ruler.rot import Quat
from yurecheck.trace.canonical import UP, Vector


@dataclass(frozen=True)
class Rigid:
    position: Vector
    rotation: Quat


WORLD = Rigid((0.0, 0.0, 0.0), rot.IDENTITY)
AXES: tuple[Vector, ...] = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))


@dataclass(frozen=True)
class Joint:
    translation: Vector
    rotation: Quat
    hit_radius: float
    stiffness: float
    gravity_power: float
    gravity_dir: Vector
    drag_force: float


@dataclass(frozen=True)
class Chain:
    joints: tuple[Joint, ...]


@dataclass(frozen=True)
class Sphere:
    center: Vector
    radius: float


@dataclass(frozen=True)
class Capsule:
    head: Vector
    tail: Vector
    radius: float


@dataclass(frozen=True)
class Tails:
    previous: tuple[Vector, ...]
    current: tuple[Vector, ...]


@dataclass(frozen=True)
class Pose:
    rotations: tuple[Quat, ...]
    positions: tuple[Vector, ...]


def to_world(frame: Rigid, point: Vector) -> Vector:
    return vec.add(frame.position, rot.rotate(frame.rotation, point))


def under(parent: Rigid, own: Rigid) -> Rigid:
    return Rigid(to_world(parent, own.position), rot.multiply(parent.rotation, own.rotation))


def affine(pose: Rigid) -> tuple[tuple[float, ...], ...]:
    columns = [rot.rotate(pose.rotation, axis) for axis in AXES]
    return tuple((*(column[row] for column in columns), pose.position[row]) for row in range(3))


def to_local(frame: Rigid, point: Vector) -> Vector:
    return rot.rotate(rot.conjugate(frame.rotation), vec.sub(point, frame.position))


def rest_pose(chain: Chain, driver: Rigid) -> Pose:
    parent = driver
    positions: list[Vector] = []
    for joint in chain.joints:
        parent = Rigid(to_world(parent, joint.translation), rot.multiply(parent.rotation, joint.rotation))
        positions.append(parent.position)
    return Pose(tuple(joint.rotation for joint in chain.joints), tuple(positions))


def start(chain: Chain, driver: Rigid, center: Rigid) -> Tails:
    tails = tuple(to_local(center, position) for position in rest_pose(chain, driver).positions[1:])
    return Tails(tails, tails)


def constrained(head: Vector, point: Vector, length: float, fallback: Vector) -> Vector:
    return vec.add(head, vec.scale(vec.unit(vec.sub(point, head), fallback), length))


def offset(collider: Sphere | Capsule, tail: Vector) -> Vector:
    if isinstance(collider, Sphere):
        return vec.sub(tail, collider.center)
    delta = vec.sub(tail, collider.head)
    along = vec.sub(collider.tail, collider.head)
    reach = vec.dot(along, delta)
    whole = vec.dot(along, along)
    if reach < 0.0:
        return delta
    if reach > whole:
        return vec.sub(delta, along)
    if whole == 0.0:
        return delta
    return vec.sub(delta, vec.scale(along, reach / whole))


def collided(
    head: Vector, tail: Vector, length: float, fallback: Vector, radius: float, colliders: Sequence[Sphere | Capsule]
) -> Vector:
    found = tail
    for collider in colliders:
        delta = offset(collider, found)
        distance = vec.length(delta) - collider.radius - radius
        if distance < 0.0:
            pushed = vec.sub(found, vec.scale(vec.unit(delta, UP), distance))
            found = constrained(head, pushed, length, fallback)
    return found


def swung(joint: Joint, resting: Vector, previous: Vector, current: Vector, dt: float) -> Vector:
    inertia = vec.scale(vec.sub(current, previous), 1.0 - joint.drag_force)
    stiffness = vec.scale(resting, dt * joint.stiffness)
    external = vec.scale(joint.gravity_dir, dt * joint.gravity_power)
    return vec.add(vec.add(vec.add(current, inertia), stiffness), external)


def step(
    chain: Chain, tails: Tails, driver: Rigid, center: Rigid, colliders: Sequence[Sphere | Capsule], dt: float
) -> tuple[Tails, Pose]:
    if not len(tails.previous) == len(tails.current) == len(chain.joints) - 1:
        raise ValueError(
            f"先端の数が合わない(関節 {len(chain.joints)}、前の先端 {len(tails.previous)}、今の先端 {len(tails.current)})。"
            "直し方: 先端は、末端を除く関節の数だけ渡す"
        )
    parent = driver
    rotations: list[Quat] = []
    positions: list[Vector] = []
    moved: list[Vector] = []
    for index, joint in enumerate(chain.joints[:-1]):
        child = chain.joints[index + 1].translation
        head = to_world(parent, joint.translation)
        rest = rot.multiply(parent.rotation, joint.rotation)
        length = vec.length(child)
        local = joint.rotation
        tail = head
        if length != 0.0:
            axis = vec.over(child, length)
            resting = rot.rotate(rest, axis)
            free = swung(
                joint, resting, to_world(center, tails.previous[index]), to_world(center, tails.current[index]), dt
            )
            tail = collided(
                head, constrained(head, free, length, resting), length, resting, joint.hit_radius, colliders
            )
            aim = rot.rotate(rot.conjugate(rest), vec.sub(tail, head))
            local = rot.multiply(joint.rotation, rot.from_to(axis, vec.unit(aim, axis)))
        moved.append(to_local(center, tail))
        rotations.append(local)
        positions.append(head)
        parent = Rigid(head, rot.multiply(parent.rotation, local))
    last = chain.joints[-1]
    rotations.append(last.rotation)
    positions.append(to_world(parent, last.translation))
    return Tails(tails.current, tuple(moved)), Pose(tuple(rotations), tuple(positions))
