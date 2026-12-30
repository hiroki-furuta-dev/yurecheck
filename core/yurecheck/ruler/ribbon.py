import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from yurecheck.ruler import vec
from yurecheck.trace.canonical import UP, Vector


@dataclass(frozen=True)
class Distance:
    first: int
    second: int
    rest: float
    compliance: float


@dataclass(frozen=True)
class Sphere:
    center: Vector
    radius: float


@dataclass(frozen=True)
class Ribbon:
    inverse_mass: tuple[float, ...]
    constraints: tuple[Distance, ...]
    gravity: Vector
    iterations: int


@dataclass(frozen=True)
class State:
    positions: tuple[Vector, ...]
    velocities: tuple[Vector, ...]


def at_rest(positions: Sequence[Vector]) -> State:
    return State(tuple(positions), ((0.0, 0.0, 0.0),) * len(positions))


def pinned(ribbon: Ribbon) -> list[int]:
    return [index for index, weight in enumerate(ribbon.inverse_mass) if weight == 0.0]


def predicted(ribbon: Ribbon, state: State, pins: Mapping[int, Vector], dt: float) -> list[Vector]:
    if sorted(pins) != pinned(ribbon):
        raise ValueError(
            f"ピンの位置が、質量の逆数が 0 の頂点 {pinned(ribbon)} と合わない: {sorted(pins)}。"
            "直し方: ピンの頂点の全部に、その刻みの位置を渡す"
        )
    found: list[Vector] = []
    for index, weight in enumerate(ribbon.inverse_mass):
        if weight == 0.0:
            found.append(pins[index])
        else:
            velocity = vec.add(state.velocities[index], vec.scale(ribbon.gravity, dt))
            found.append(vec.add(state.positions[index], vec.scale(velocity, dt)))
    return found


def solve(found: list[Vector], multipliers: list[float], ribbon: Ribbon, dt: float) -> None:
    for number, constraint in enumerate(ribbon.constraints):
        apart = vec.sub(found[constraint.first], found[constraint.second])
        length = vec.length(apart)
        scaled = constraint.compliance / (dt * dt)
        weight = ribbon.inverse_mass[constraint.first] + ribbon.inverse_mass[constraint.second] + scaled
        if length == 0.0 or weight == 0.0:
            continue
        change = (constraint.rest - length - scaled * multipliers[number]) / weight
        multipliers[number] += change
        along = vec.scale(vec.over(apart, length), change)
        found[constraint.first] = vec.add(
            found[constraint.first], vec.scale(along, ribbon.inverse_mass[constraint.first])
        )
        found[constraint.second] = vec.sub(
            found[constraint.second], vec.scale(along, ribbon.inverse_mass[constraint.second])
        )


def pushed(point: Vector, sphere: Sphere) -> Vector:
    apart = vec.sub(point, sphere.center)
    length = vec.length(apart)
    if length >= sphere.radius:
        return point
    outward = UP if length == 0.0 else vec.over(apart, length)
    return vec.add(sphere.center, vec.scale(outward, sphere.radius))


def collide(found: list[Vector], ribbon: Ribbon, spheres: Sequence[Sphere]) -> None:
    for sphere in spheres:
        for index, weight in enumerate(ribbon.inverse_mass):
            if weight != 0.0:
                found[index] = pushed(found[index], sphere)


def step(ribbon: Ribbon, state: State, pins: Mapping[int, Vector], spheres: Sequence[Sphere], dt: float) -> State:
    if not (math.isfinite(dt) and dt > 0.0):
        raise ValueError(f"刻みの長さが {dt} で、計算を進められない。直し方: dt に、0 より大きい有限の秒数を渡す")
    counts = (len(ribbon.inverse_mass), len(state.positions), len(state.velocities))
    if len(set(counts)) != 1:
        raise ValueError(
            f"頂点の数が合わない(質量の逆数 {counts[0]}、位置 {counts[1]}、速度 {counts[2]})。"
            "直し方: 3つを同じ頂点の数でそろえる"
        )
    found = predicted(ribbon, state, pins, dt)
    multipliers = [0.0] * len(ribbon.constraints)
    for _ in range(ribbon.iterations):
        solve(found, multipliers, ribbon, dt)
        collide(found, ribbon, spheres)
    velocities = tuple(vec.over(vec.sub(found[index], old), dt) for index, old in enumerate(state.positions))
    return State(tuple(found), velocities)
