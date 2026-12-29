from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum

from yurecheck.ext import jsonvalue
from yurecheck.ext.jsonvalue import Json
from yurecheck.ruler import bone, rot, vec
from yurecheck.ruler.bone import Rigid
from yurecheck.ruler.rot import Quat
from yurecheck.trace.canonical import Vector
from yurecheck.trace.manifest import Rejected

EXTENSION = "VRMC_node_constraint"
AXES: Mapping[str, Vector] = {"X": (1.0, 0.0, 0.0), "Y": (0.0, 1.0, 0.0), "Z": (0.0, 0.0, 1.0)}
SIGNS = {"Positive": 1.0, "Negative": -1.0}


class Kind(StrEnum):
    ROLL = "roll"
    AIM = "aim"
    ROTATION = "rotation"


@dataclass(frozen=True)
class Tie:
    kind: Kind
    source: int
    axis: Vector
    weight: float


def axis(name: str, kind: Kind) -> Vector:
    sign = SIGNS.get(name[:-1]) if kind is Kind.AIM else {"": 1.0}.get(name[:-1])
    if sign is None or name[-1:] not in AXES:
        raise Rejected(f"拘束 {kind} の軸 {name} を扱えない。直し方: VRMC_node_constraint 1.0 の軸の名前を書く")
    return vec.scale(AXES[name[-1:]], sign)


def read(node: Mapping[str, Json], count: int) -> Tie | None:
    if "extensions" not in node:
        return None
    extensions = jsonvalue.member(node, "extensions")
    if EXTENSION not in extensions:
        return None
    found = jsonvalue.member(jsonvalue.member(extensions, EXTENSION), "constraint")
    kinds = [kind for kind in Kind if kind.value in found]
    if len(kinds) != 1:
        raise Rejected("拘束の種類が1つでない。直し方: roll、aim、rotation のどれか1つを書く")
    kind = kinds[0]
    body = jsonvalue.member(found, kind.value)
    source, weight = jsonvalue.integer(body, "source"), jsonvalue.number(body, "weight", 1.0)
    if not 0 <= source < count or not 0.0 <= weight <= 1.0:
        raise Rejected("拘束の元の番号か重みが範囲の外にある。直し方: ある節の番号と、0〜1 の重みを書く")
    along = AXES["X"] if kind is Kind.ROTATION else axis(jsonvalue.text(body, f"{kind}Axis"), kind)
    return Tie(kind, source, along, weight)


def rolled(rest: Quat, turned: Quat, along: Vector) -> Quat:
    own = rot.multiply(rot.conjugate(rest), rot.multiply(turned, rest))
    swing = rot.from_to(along, rot.rotate(own, along))
    return rot.multiply(rest, rot.multiply(rot.conjugate(swing), own))


def aimed(rest: Rigid, above: Rigid, target: Vector, along: Vector) -> Quat:
    placed = bone.under(above, rest)
    looking = rot.rotate(placed.rotation, along)
    swing = rot.from_to(looking, vec.unit(vec.sub(target, placed.position), looking))
    return rot.multiply(rot.conjugate(above.rotation), rot.multiply(swing, placed.rotation))


@dataclass(frozen=True)
class Solver:
    parents: Sequence[int]
    rests: Sequence[Rigid]
    ties: Sequence[Tie | None]
    given: Sequence[Rigid]
    solved: dict[int, Rigid | None]

    def world(self, index: int) -> Rigid:
        if index < 0:
            return bone.WORLD
        return bone.under(self.world(self.parents[index]), self.local(index))

    def local(self, index: int) -> Rigid:
        tie = self.ties[index]
        if tie is None:
            return self.given[index]
        if index not in self.solved:
            self.solved[index] = None
            self.solved[index] = Rigid(self.given[index].position, self.turned(index, tie))
        found = self.solved[index]
        if found is None:
            raise Rejected("拘束が輪になっている。直し方: 拘束の元をたどって、自分に戻らないようにする")
        return found

    def turned(self, index: int, tie: Tie) -> Quat:
        rest = self.rests[index]
        if tie.kind is Kind.AIM:
            above, target = self.world(self.parents[index]), self.world(tie.source).position
            goal = aimed(Rigid(self.given[index].position, rest.rotation), above, target, tie.axis)
        else:
            before, now = self.rests[tie.source].rotation, self.local(tie.source).rotation
            if tie.kind is Kind.ROLL:
                goal = rolled(rest.rotation, rot.multiply(now, rot.conjugate(before)), tie.axis)
            else:
                goal = rot.multiply(rest.rotation, rot.multiply(rot.conjugate(before), now))
        return rot.between(rest.rotation, goal, tie.weight)


def settled(
    parents: Sequence[int], rests: Sequence[Rigid], ties: Sequence[Tie | None], given: Sequence[Rigid]
) -> tuple[Rigid, ...]:
    solver = Solver(parents, rests, ties, given, {})
    return tuple(solver.local(index) for index in range(len(given)))
