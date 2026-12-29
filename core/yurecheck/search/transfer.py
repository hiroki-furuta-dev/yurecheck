import math
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, replace
from enum import StrEnum

from yurecheck.ext import jsonvalue
from yurecheck.ext.jsonvalue import Json, MalformedJson
from yurecheck.search import holdout
from yurecheck.trace import canonical
from yurecheck.trace.canonical import Vector
from yurecheck.trace.manifest import Rejected

SCHEMA = "yurecheck.transfer/1.0.0"
AXIS_SLACK = 1e-6

Axes = tuple[Vector, Vector, Vector]


class Status(StrEnum):
    APPLIED = "applied"
    UNAPPLICABLE = "unapplicable"


@dataclass(frozen=True)
class Shift:
    radius: float
    offset: Vector

    def __post_init__(self) -> None:
        if not all(math.isfinite(value) for value in (self.radius, *self.offset)):
            raise Rejected("半径か位置の差分が有限でない。直し方: 有限の数を渡す")


@dataclass(frozen=True)
class Landmark:
    length: float
    axes: Axes
    size: Vector
    low: float
    high: float

    def __post_init__(self) -> None:
        if not all(0.0 < value < math.inf for value in (self.length, *self.size)):
            raise Rejected("骨の代表長か、幅・厚み・長さが正の有限の数でない。直し方: 素材台帳の値を m で書く")
        if not 0.0 <= self.low <= self.high < math.inf:
            raise Rejected(f"半径の範囲 {self.low}〜{self.high} が正しくない。直し方: 0 以上で、下限を上限以下にする")
        width, depth, along = self.axes
        third = canonical.cross(width, depth)
        off = (math.hypot(*width) - 1.0, math.hypot(*depth) - 1.0, dot(width, depth), math.dist(third, along))
        if not all(abs(value) <= AXIS_SLACK for value in off):
            raise Rejected("局所軸が、直交する長さ 1 の右手系でない。直し方: 幅・厚み・長さの向きを単位ベクトルで書く")


@dataclass(frozen=True)
class Collider:
    group: str
    radius: float
    points: tuple[Vector, ...]


@dataclass(frozen=True)
class Body:
    name: str
    landmarks: Mapping[str, Landmark]
    colliders: tuple[Collider, ...]


@dataclass(frozen=True)
class Row:
    body: str
    status: Status
    reason: str
    colliders: tuple[Collider, ...]


def dot(first: Vector, second: Vector) -> float:
    return math.fsum(first[row] * second[row] for row in range(3))


def matched[T](before: Sequence[T], after: Sequence[T]) -> list[tuple[T, T]]:
    try:
        return list(zip(before, after, strict=True))
    except ValueError as error:
        raise Rejected(
            "直す前と後の当たり判定の数か端の数が違う。直し方: 同じ体の当たり判定を、同じ順で全部渡す"
        ) from error


def radius(before: float, shift: Shift, mark: Landmark) -> float:
    return min(mark.high, max(mark.low, before + shift.radius * mark.length))


def place(before: Vector, shift: Shift, mark: Landmark) -> Vector:
    width, depth, along = mark.axes
    sized: Vector = (
        shift.offset[0] * mark.size[0],
        shift.offset[1] * mark.size[1],
        shift.offset[2] * mark.size[2],
    )
    x, y, z = (before[row] + dot((width[row], depth[row], along[row]), sized) for row in range(3))
    return (x, y, z)


def moved(before: Collider, shift: Shift, mark: Landmark) -> Collider:
    return replace(
        before,
        radius=radius(before.radius, shift, mark),
        points=tuple(place(point, shift, mark) for point in before.points),
    )


def ratio(before: Collider, after: Collider, mark: Landmark) -> tuple[float, Vector]:
    ends = matched(before.points, after.points)
    if before.group != after.group or not ends:
        raise Rejected("直す前と後の当たり判定が対にならない。直し方: 同じ体の当たり判定を、同じ順で渡す")
    x, y, z = (math.fsum(late[row] - early[row] for early, late in ends) / len(ends) for row in range(3))
    width, depth, along = (dot(axis, (x, y, z)) for axis in mark.axes)
    return (
        (after.radius - before.radius) / mark.length,
        (width / mark.size[0], depth / mark.size[1], along / mark.size[2]),
    )


def learned(body: Body, fixed: Sequence[Collider]) -> dict[str, Shift]:
    pairs = matched(body.colliders, fixed)
    changed = {before.group for before, after in pairs if before != after}
    missing = sorted(changed - set(body.landmarks))
    if missing:
        raise Rejected(f"直した骨の目印が無い: {', '.join(missing)}。直し方: 学習の体の素材台帳に、代表長と軸を足す")
    found: dict[str, Shift] = {}
    for group in sorted(changed):
        ratios = [ratio(before, after, body.landmarks[group]) for before, after in pairs if before.group == group]
        x, y, z = (math.fsum(offset[row] for _, offset in ratios) / len(ratios) for row in range(3))
        found[group] = Shift(math.fsum(size for size, _ in ratios) / len(ratios), (x, y, z))
    return found


def freeze(shifts: Mapping[str, Shift]) -> str:
    if not shifts:
        raise Rejected("転用する差分が1つも無い。直し方: 当たり判定を直した骨の差分を渡す")
    groups: dict[str, Json] = {
        name: {"delta_r": found.radius, "delta_o": list(found.offset)} for name, found in shifts.items()
    }
    return holdout.sealed({"schema": SCHEMA, "groups": groups})


def verified(text: str) -> tuple[dict[str, Shift], str]:
    inside, kept = holdout.unsealed(text)
    try:
        if inside.get("schema") != SCHEMA:
            raise MalformedJson(f"schema が {SCHEMA} でない。直し方: freeze で作ったファイルを渡す")
        groups, found = jsonvalue.member(inside, "groups"), dict[str, Shift]()
        for name in groups:
            row = jsonvalue.member(groups, name)
            size, x, y, z = (
                *jsonvalue.vector({"delta_r": [row.get("delta_r")]}, "delta_r", (0.0,)),
                *jsonvalue.vector({"delta_o": jsonvalue.sequence(row, "delta_o")}, "delta_o", (0.0, 0.0, 0.0)),
            )
            found[name] = Shift(size, (x, y, z))
    except MalformedJson as error:
        raise Rejected(f"転用の差分を読めない: {error}") from error
    return found, kept


def transferred(body: Body, shifts: Mapping[str, Shift]) -> Row:
    owned = {found.group for found in body.colliders}
    lacks = [
        f"{name} の{what}"
        for name in sorted(shifts)
        for what, there in (("目印", name in body.landmarks), ("当たり判定", name in owned))
        if not there
    ]
    if lacks:
        return Row(body.name, Status.UNAPPLICABLE, f"{'、'.join(lacks)}が無い", body.colliders)
    return Row(
        body.name,
        Status.APPLIED,
        "",
        tuple(
            moved(found, shifts[found.group], body.landmarks[found.group]) if found.group in shifts else found
            for found in body.colliders
        ),
    )


def spread(bodies: Sequence[Body], shifts: Mapping[str, Shift]) -> tuple[Row, ...]:
    return tuple(transferred(body, shifts) for body in bodies)


def success_rate(rows: Sequence[Row], passed: Collection[str]) -> float:
    names = [row.body for row in rows]
    if not rows or len(set(names)) != len(names):
        raise Rejected("転用の行が無いか、同じ体の行が2つある。直し方: 1つの体に1行ずつ渡す")
    applied = {row.body for row in rows if row.status is Status.APPLIED}
    wrong = sorted(set(passed) - applied)
    if wrong:
        raise Rejected(f"適用していない体が合格に入っている: {', '.join(wrong)}。直し方: 適用した体の判定だけを渡す")
    return len(set(passed)) / len(rows)
