import math
from dataclasses import dataclass

from yurecheck.assets import shell
from yurecheck.ext import arrays, solids
from yurecheck.ext.arrays import Floats, Values
from yurecheck.metrics import penetration
from yurecheck.metrics.penetration import Surface
from yurecheck.trace import tags
from yurecheck.trace.manifest import Rejected
from yurecheck.trace.tags import Tag

SHARE = 0.95


@dataclass(frozen=True)
class Lift:
    high_m: float
    ratio: float


def lift(
    body: Surface,
    cloth: Surface,
    bodies: Values,
    cloths: Values,
    rigids: Values,
    marks: Values,
    spacing: float,
    length: float,
) -> Lift | None:
    for name, frames, surface in (
        ("体", bodies, body),
        ("揺れの面", cloths, cloth),
        ("一次姿勢の揺れの面", rigids, cloth),
    ):
        penetration.checked(name, frames, surface.rest, "浮き")
    if len({arrays.shape(frames)[0] for frames in (bodies, cloths, rigids, marks)}) != 1:
        raise Rejected("体と揺れの面と区間の印の刻みの数が違う。直し方: 同じ実行の、同じ刻みの値を渡す")
    if not length > 0.0:
        raise Rejected(f"部位の長さが {length} で、浮きの比を出せない。直し方: 骨を2本以上つないだ部位を渡す")
    parts = penetration.parts(body)
    found = shell.samples(cloth.rest, cloth.triangles, spacing)
    if not math.fsum(found.areas) > 0.0:
        raise Rejected("揺れの面に面積が無い。直し方: 面積のある三角形を持つ面を渡す")
    places = arrays.of(penetration.corners(found.corners), "<f8")
    shares, areas = arrays.of([list(row) for row in found.shares], "<f8"), arrays.of(list(found.areas), "<f8")

    def depth(frames: Values, index: int) -> Floats:
        asked = solids.blended(arrays.frame(frames, index), places, shares)
        return solids.innermost(asked, arrays.frame(bodies, index), parts)

    idle = [index for index, tag in enumerate(tags.read(marks)) if tag is Tag.IDLE]
    if not idle:
        return None
    raised: list[Values] = [solids.beyond(depth(rigids, index), depth(cloths, index)) for index in idle]
    high = arrays.quantile(arrays.join(raised), arrays.join([areas] * len(idle)), SHARE)
    return Lift(high, high / length)
