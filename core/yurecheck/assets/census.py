from dataclasses import dataclass, fields

from yurecheck.trace.manifest import Rejected


@dataclass(frozen=True)
class Counted:
    def __post_init__(self) -> None:
        for entry in fields(self):
            value: object = getattr(self, entry.name)
            if isinstance(value, int) and value < 0:
                raise Rejected(f"{entry.name} の数が負({value})。直し方: 数え直して 0 以上の数を渡す")


@dataclass(frozen=True)
class Counts(Counted):
    components: int
    affected_transforms: int
    colliders: int
    collision_checks: int


@dataclass(frozen=True)
class Body(Counted):
    bones: int
    counts: Counts
