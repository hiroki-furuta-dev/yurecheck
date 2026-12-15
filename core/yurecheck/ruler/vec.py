import math

from yurecheck.trace.canonical import Vector


def add(first: Vector, second: Vector) -> Vector:
    return (first[0] + second[0], first[1] + second[1], first[2] + second[2])


def sub(first: Vector, second: Vector) -> Vector:
    return (first[0] - second[0], first[1] - second[1], first[2] - second[2])


def scale(value: Vector, factor: float) -> Vector:
    return (value[0] * factor, value[1] * factor, value[2] * factor)


def over(value: Vector, divisor: float) -> Vector:
    return (value[0] / divisor, value[1] / divisor, value[2] / divisor)


def length(value: Vector) -> float:
    return math.sqrt(value[0] * value[0] + value[1] * value[1] + value[2] * value[2])


def dot(first: Vector, second: Vector) -> float:
    return first[0] * second[0] + first[1] * second[1] + first[2] * second[2]


def unit(value: Vector, fallback: Vector) -> Vector:
    size = length(value)
    return fallback if size == 0.0 else over(value, size)
