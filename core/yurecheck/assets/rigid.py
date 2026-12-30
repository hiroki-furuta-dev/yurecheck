from dataclasses import dataclass

from yurecheck.trace.canonical import Vector, cross

Quat = tuple[float, float, float, float]

AXES: tuple[Vector, Vector, Vector] = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))


@dataclass(frozen=True)
class Rigid:
    position: Vector
    rotation: Quat


def rotate(turn: Quat, value: Vector) -> Vector:
    axis: Vector = (turn[0], turn[1], turn[2])
    once = cross(axis, value)
    twice: Vector = (once[0] * 2.0, once[1] * 2.0, once[2] * 2.0)
    again = cross(axis, twice)
    return (
        value[0] + twice[0] * turn[3] + again[0],
        value[1] + twice[1] * turn[3] + again[1],
        value[2] + twice[2] * turn[3] + again[2],
    )


def affine(pose: Rigid) -> tuple[tuple[float, ...], ...]:
    columns = [rotate(pose.rotation, axis) for axis in AXES]
    return tuple((*(column[row] for column in columns), pose.position[row]) for row in range(3))
