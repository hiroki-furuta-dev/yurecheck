import math

import pytest
from yurecheck.assets.shell import Triangle
from yurecheck.ext import arrays
from yurecheck.ext.arrays import Values
from yurecheck.metrics import lifting
from yurecheck.metrics.lifting import Lift
from yurecheck.metrics.penetration import Surface
from yurecheck.trace.canonical import Vector
from yurecheck.trace.manifest import Rejected
from yurecheck.trace.tags import Tag

QUADS = ((0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3))
FACES: tuple[Triangle, ...] = tuple(
    triangle for first, second, third, fourth in QUADS for triangle in ((first, second, third), (first, third, fourth))
)
SPACING = 0.02
LENGTH = 0.4
CORNERS = ((-0.02, -0.02), (0.02, -0.02), (0.0, 0.02))


def boxes(*centers: Vector) -> Surface:
    signs = (-0.1, 0.1)
    points = tuple((x + a, y + b, z + c) for x, y, z in centers for a in signs for b in signs for c in signs)
    faces = tuple(
        (first + 8 * number, second + 8 * number, third + 8 * number)
        for number in range(len(centers))
        for first, second, third in FACES
    )
    return Surface(points, faces)


def patches(*heights: float, scale: float = 1.0, side: float = 0.0) -> tuple[Vector, ...]:
    sizes = (1.0, *[scale] * (len(heights) - 1))
    return tuple(
        (side + x * size, height, z * size) for height, size in zip(heights, sizes, strict=True) for x, z in CORNERS
    )


def surface(points: tuple[Vector, ...]) -> Surface:
    return Surface(points, tuple((first, first + 1, first + 2) for first in range(0, len(points), 3)))


def flowed(*frames: tuple[Vector, ...]) -> Values:
    return arrays.of([[list(point) for point in frame] for frame in frames], "<f8")


def marked(*found: Tag) -> Values:
    return arrays.of([float(tag) for tag in found], "|u1")


BODY = boxes((0.0, 0.0, 0.0))
NEAR = patches(0.11)
FAR = patches(0.15)


def measured(
    shown: tuple[Vector, ...], rigid: tuple[Vector, ...], body: Surface = BODY, length: float = LENGTH
) -> Lift | None:
    return lifting.lift(
        body, surface(rigid), flowed(body.rest), flowed(shown), flowed(rigid), marked(Tag.IDLE), SPACING, length
    )


@pytest.mark.parametrize(
    ("rigid", "shown", "wanted"), [(0.11, 0.15, 0.04), (0.08, 0.13, 0.05), (0.07, 0.09, 0.02), (0.15, 0.11, 0.0)]
)
def test_浮きは一次姿勢より体から離れた距離_体の中から出た分も数え近づいた分は0(
    rigid: float, shown: float, wanted: float
) -> None:
    found = measured(patches(shown), patches(rigid))
    assert found is not None
    assert found.high_m == pytest.approx(wanted, abs=1e-9)
    assert found.ratio == pytest.approx(wanted / LENGTH, abs=1e-9)


def test_静止の刻みだけを測る_動作で大きく離れても浮きに数えない() -> None:
    high = patches(0.9)
    found = lifting.lift(
        BODY,
        surface(NEAR),
        flowed(*[BODY.rest] * 5),
        flowed(high, high, FAR, high, high),
        flowed(*[NEAR] * 5),
        marked(Tag.MOVE, Tag.WARMUP, Tag.IDLE, Tag.SETTLE, Tag.TELEPORT),
        SPACING,
        LENGTH,
    )
    assert found is not None
    assert found.high_m == pytest.approx(0.04, abs=1e-9)


def test_静止の区間が無ければ測れない_0と書かない() -> None:
    frames = flowed(NEAR, FAR)
    found = lifting.lift(
        BODY,
        surface(NEAR),
        flowed(BODY.rest, BODY.rest),
        frames,
        frames,
        marked(Tag.MOVE, Tag.SETTLE),
        SPACING,
        LENGTH,
    )
    assert found is None


def test_同じ刻みの一次姿勢と体に比べる_体ごと動いた分を浮きに数えない() -> None:
    raised = boxes((0.0, 0.5, 0.0))
    found = lifting.lift(
        BODY,
        surface(NEAR),
        flowed(BODY.rest, raised.rest),
        flowed(NEAR, patches(0.64)),
        flowed(NEAR, patches(0.61)),
        marked(Tag.MOVE, Tag.IDLE),
        SPACING,
        LENGTH,
    )
    assert found is not None
    assert found.high_m == pytest.approx(0.03, abs=1e-9)


@pytest.mark.parametrize(("scale", "wanted"), [(0.2, 0.0), (0.25, 0.04)])
def test_分位は面積で重みを付ける_狭い所だけの浮きは95分位に出さない(scale: float, wanted: float) -> None:
    rest = patches(0.11, 0.11, scale=scale)
    shown = patches(0.11, 0.15, scale=scale)
    share = scale * scale / (1.0 + scale * scale)
    assert (share > 0.05) is (wanted > 0.0)
    found = lifting.lift(
        BODY, surface(rest), flowed(BODY.rest), flowed(shown), flowed(rest), marked(Tag.IDLE), 1.0, LENGTH
    )
    assert found is not None
    assert found.high_m == pytest.approx(wanted, abs=1e-9)


@pytest.mark.parametrize(("raised", "wanted"), [(1, 0.0), (2, 0.04)])
def test_分位は静止の全部の刻みを合わせて取る_一瞬の浮きは出さない(raised: int, wanted: float) -> None:
    count = 25
    found = lifting.lift(
        BODY,
        surface(NEAR),
        flowed(*[BODY.rest] * count),
        flowed(*[FAR] * raised, *[NEAR] * (count - raised)),
        flowed(*[NEAR] * count),
        marked(*[Tag.IDLE] * count),
        SPACING,
        LENGTH,
    )
    assert found is not None
    assert found.high_m == pytest.approx(wanted, abs=1e-9)


def test_殻が複数なら最も近い殻からの距離で測る_遠い殻の距離を足さない() -> None:
    body = boxes((0.0, 0.0, 0.0), (1.0, 0.0, 0.0))
    for side in (0.0, 1.0):
        found = measured(patches(0.15, side=side), patches(0.11, side=side), body)
        assert found is not None
        assert found.high_m == pytest.approx(0.04, abs=1e-9)


def test_測れない入力は拒む() -> None:
    bad = flowed(NEAR)
    bad[0, 1, 1] = math.nan
    good, body, idle = flowed(NEAR), flowed(BODY.rest), marked(Tag.IDLE)
    for bodies, cloths, rigids, marks, wanted in (
        (body, bad, good, idle, "^揺れの面の頂点に有限でない値がある。直し方: .*浮きは測らない"),
        (body, good, bad, idle, "^一次姿勢の揺れの面の頂点に有限でない値がある。直し方: "),
        (good, good, good, idle, "^体の頂点の形が .* 8 頂点と違う。直し方: "),
        (body, good, body, idle, "^一次姿勢の揺れの面の頂点の形が .* 3 頂点と違う。直し方: "),
        (body, good, flowed(NEAR, NEAR), idle, "刻みの数が違う。直し方: "),
        (body, good, good, marked(Tag.IDLE, Tag.IDLE), "刻みの数が違う。直し方: "),
    ):
        with pytest.raises(Rejected, match=wanted):
            lifting.lift(BODY, surface(NEAR), bodies, cloths, rigids, marks, SPACING, LENGTH)
    with pytest.raises(Rejected, match=r"部位の長さが 0\.0 で、浮きの比を出せない。直し方: "):
        measured(NEAR, NEAR, length=0.0)
    with pytest.raises(Rejected, match="評価殻 0 が閉じていない"):
        measured(NEAR, NEAR, Surface(BODY.rest, FACES[1:]))
    with pytest.raises(Rejected, match="揺れの面に面積が無い。直し方: "):
        measured((NEAR[0],) * 3, (NEAR[0],) * 3)
