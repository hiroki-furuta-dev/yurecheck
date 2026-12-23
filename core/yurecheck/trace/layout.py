from dataclasses import dataclass


@dataclass(frozen=True)
class Layout:
    descr: str
    tail: tuple[int | None, ...]
    per_frame: bool = True


EXACT: dict[str, Layout] = {
    "dt": Layout("<f8", ()),
    "frame_tags": Layout("|u1", ()),
    "bones/primary": Layout("<f8", (None, 3, 4)),
    "bones/final": Layout("<f8", (None, 3, 4)),
    "bones/pos": Layout("<f4", (None, 3)),
    "bones/rot": Layout("<f4", (None, 4)),
    "body/shell": Layout("<f4", (None, 3)),
    "validity/bones": Layout("|u1", (None,)),
}
PREFIXED: dict[str, Layout] = {
    "mesh/render/": Layout("<f4", (None, 3)),
    "mesh/solver/": Layout("<f4", (None, 3)),
    "validity/mesh/": Layout("|u1", (None,)),
    "check/body/": Layout("<f4", (3,), per_frame=False),
    "check/spring/": Layout("<f4", (3,), per_frame=False),
}
BONE_ARRAYS = ("bones/primary", "bones/final", "bones/pos", "bones/rot", "validity/bones")


def of(name: str) -> Layout | None:
    if name in EXACT:
        return EXACT[name]
    return next((found for prefix, found in PREFIXED.items() if name.startswith(prefix)), None)


def tail_fits(found: Layout, shape: tuple[int, ...]) -> bool:
    tail = shape[1:]
    return len(tail) == len(found.tail) and all(
        want is None or want == size for want, size in zip(found.tail, tail, strict=True)
    )


def readable(name: str, descr: str, shape: tuple[int, ...]) -> bool:
    found = of(name)
    return found is not None and descr == found.descr and tail_fits(found, shape)


def problem(name: str, descr: str, shape: tuple[int, ...], frames: int) -> str | None:
    found = of(name)
    if found is None:
        return "決まった名前の配列でない"
    if descr != found.descr:
        return f"型が {descr} で、決まりの {found.descr} と違う"
    if not tail_fits(found, shape):
        wanted = ", ".join("*" if want is None else str(want) for want in found.tail)
        return (
            f"形が {shape} で、決まりの (*, {wanted}) と違う" if found.tail else f"形が {shape} で、決まりの1次元と違う"
        )
    if found.per_frame and shape[0] != frames:
        return f"先頭の次元が {shape[0]} で、目録のフレーム数 {frames} と違う"
    return None
