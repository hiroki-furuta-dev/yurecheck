import ctypes
from collections.abc import Sequence
from typing import final

from yurecheck.synthetic import golden


@final
class Vec3(ctypes.Structure):
    _fields_ = [("x", ctypes.c_double), ("y", ctypes.c_double), ("z", ctypes.c_double)]


@final
class Quat(ctypes.Structure):
    _fields_ = [("x", ctypes.c_double), ("y", ctypes.c_double), ("z", ctypes.c_double), ("w", ctypes.c_double)]


@final
class Rigid(ctypes.Structure):
    _fields_ = [("position", Vec3), ("rotation", Quat)]


@final
class Joint(ctypes.Structure):
    _fields_ = [
        ("translation", Vec3),
        ("rotation", Quat),
        ("hit_radius", ctypes.c_double),
        ("stiffness", ctypes.c_double),
        ("gravity_power", ctypes.c_double),
        ("gravity_dir", Vec3),
        ("drag_force", ctypes.c_double),
    ]


@final
class Frame(ctypes.Structure):
    _fields_ = [("driver", Rigid), ("center", Rigid)]


@final
class Capsule(ctypes.Structure):
    _fields_ = [("head", Vec3), ("tail", Vec3), ("radius", ctypes.c_double)]


STRUCTS: Sequence[tuple[str, type[ctypes.Structure]]] = (
    ("yrc_rigid", Rigid),
    ("yrc_joint", Joint),
    ("yrc_frame", Frame),
    ("yrc_capsule", Capsule),
)


def leaves(kind: type[ctypes.Structure], prefix: str = "", start: int = 0) -> list[tuple[str, int]]:
    found: list[tuple[str, int]] = []
    for entry in kind._fields_:
        name, inner = entry[0], entry[1]
        placed: object = getattr(kind, name).offset
        offset = start + (placed if isinstance(placed, int) else 0)
        if issubclass(inner, ctypes.Structure):
            found.extend(leaves(inner, f"{prefix}{name}.", offset))
        else:
            found.append((f"{prefix}{name}", offset))
    return found


def text() -> str:
    lines = [golden.FORMAT, "kind abi"]
    for name, kind in STRUCTS:
        lines.append(f"struct {name} {ctypes.sizeof(kind)}")
        lines.extend(f"field {path} {offset}" for path, offset in leaves(kind))
    return "\n".join(lines) + "\n"
