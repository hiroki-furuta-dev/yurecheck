import math

from yurecheck.ruler import vec
from yurecheck.trace.canonical import Vector, cross

Quat = tuple[float, float, float, float]

IDENTITY: Quat = (0.0, 0.0, 0.0, 1.0)
OPPOSITE = 1e-12
AXES: tuple[Vector, Vector, Vector] = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))


def multiply(first: Quat, second: Quat) -> Quat:
    return (
        first[3] * second[0] + first[0] * second[3] + first[1] * second[2] - first[2] * second[1],
        first[3] * second[1] - first[0] * second[2] + first[1] * second[3] + first[2] * second[0],
        first[3] * second[2] + first[0] * second[1] - first[1] * second[0] + first[2] * second[3],
        first[3] * second[3] - first[0] * second[0] - first[1] * second[1] - first[2] * second[2],
    )


def conjugate(value: Quat) -> Quat:
    return (-value[0], -value[1], -value[2], value[3])


def rotate(turn: Quat, value: Vector) -> Vector:
    axis: Vector = (turn[0], turn[1], turn[2])
    twice = vec.scale(cross(axis, value), 2.0)
    return vec.add(vec.add(value, vec.scale(twice, turn[3])), cross(axis, twice))


def normalized(value: Quat) -> Quat:
    size = math.sqrt(value[0] * value[0] + value[1] * value[1] + value[2] * value[2] + value[3] * value[3])
    return (value[0] / size, value[1] / size, value[2] / size, value[3] / size)


def least(value: Vector) -> Vector:
    sizes = [abs(part) for part in value]
    return AXES[sizes.index(min(sizes))]


def from_to(start: Vector, end: Vector) -> Quat:
    real = 1.0 + vec.dot(start, end)
    if real < OPPOSITE:
        axis = vec.unit(cross(start, least(start)), AXES[0])
        return (axis[0], axis[1], axis[2], 0.0)
    axis = cross(start, end)
    return normalized((axis[0], axis[1], axis[2], real))


def between(start: Quat, end: Quat, share: float) -> Quat:
    near = sum(first * second for first, second in zip(start, end, strict=True))
    goal = end if near >= 0.0 else (-end[0], -end[1], -end[2], -end[3])
    angle = 2.0 * math.atan2(
        math.hypot(*(first - second for first, second in zip(start, goal, strict=True))),
        math.hypot(*(first + second for first, second in zip(start, goal, strict=True))),
    )
    if angle == 0.0:
        return start
    first, second = math.sin((1.0 - share) * angle), math.sin(share * angle)
    x, y, z, w = (first * one + second * other for one, other in zip(start, goal, strict=True))
    return normalized((x, y, z, w))
