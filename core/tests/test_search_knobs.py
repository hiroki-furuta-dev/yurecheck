import math
from dataclasses import replace

import pytest
from yurecheck.search import knobs
from yurecheck.search.knobs import Change, Frozen, Knob, Space, Timing
from yurecheck.trace.manifest import Rejected

STIFFNESS = Knob("hair.stiffness", 0.0, 4.0, "1", 1.0, "髪", Timing.NEXT_TICK, None, "joints[0].stiffness")
RADIUS = Knob("hair.radius", 0.01, 0.05, "m", 0.02, "髪", Timing.REBUILD, 0.01, "joints[0].hitRadius")
SPACE = Space((STIFFNESS, RADIUS))


def test_即時反映と再構築のつまみを分けて取り出す() -> None:
    assert knobs.layer(SPACE, Timing.NEXT_TICK) == (STIFFNESS,)
    assert knobs.layer(SPACE, Timing.REBUILD) == (RADIUS,)
    assert knobs.original(SPACE) == (1.0, 0.02)
    assert knobs.named(SPACE, (3.0, 0.02)) == {"hair.stiffness": 3.0, "hair.radius": 0.02}
    assert knobs.named(SPACE, (3.0, 0.02), Timing.REBUILD) == {"hair.radius": 0.02}
    assert knobs.named(SPACE, (3.0, 0.02), Timing.NEXT_TICK) == {"hair.stiffness": 3.0}


@pytest.mark.parametrize(
    ("low", "high", "default"),
    [
        (4.0, 0.0, 1.0),
        (1.0, 1.0, 1.0),
        (0.0, 4.0, 4.1),
        (0.0, 4.0, -0.1),
        (math.nan, 4.0, 1.0),
        (0.0, math.inf, 1.0),
        (0.0, 4.0, math.nan),
        (-1.7e308, 1.7e308, 0.0),
    ],
)
def test_範囲か既定値の不正は拒む(low: float, high: float, default: float) -> None:
    with pytest.raises(Rejected, match=r"hair\.stiffness の.*直し方: "):
        replace(STIFFNESS, low=low, high=high, default=default)


def test_範囲の端の既定値は受け取る() -> None:
    assert [replace(STIFFNESS, default=value).default for value in (0.0, 4.0)] == [0.0, 4.0]


@pytest.mark.parametrize("step", [0.0, -0.01, 0.05, math.nan, math.inf])
def test_正でないか範囲より広い刻み幅は拒む(step: float) -> None:
    with pytest.raises(Rejected, match=r"刻み幅 .*直し方: "):
        replace(RADIUS, step=step)


def test_刻みに乗らない既定値は拒む_元の設定を丸めで変えないため() -> None:
    with pytest.raises(Rejected, match=r"既定値 0\.025 が、low から刻み幅 .*直し方: "):
        replace(RADIUS, default=0.025)


@pytest.mark.parametrize("change", [{"unit": ""}, {"part": ""}])
def test_単位か部位の無いつまみは拒む(change: dict[str, str]) -> None:
    with pytest.raises(Rejected, match=r"単位か対象部位が空。直し方: "):
        replace(STIFFNESS, unit=change.get("unit", "1"), part=change.get("part", "髪"))


@pytest.mark.parametrize("name", ["", "剛性", "...", "0"])
def test_英数字の名前でないつまみは拒む(name: str) -> None:
    for changed in ("name", "readback"):
        with pytest.raises(Rejected, match=r"英数字の名前でない。直し方: "):
            if changed == "name":
                replace(STIFFNESS, name=name)
            else:
                replace(STIFFNESS, readback=name)


@pytest.mark.parametrize(
    ("name", "kind"),
    [
        ("skirt.blendWeight", Frozen.BLEND),
        ("animationPoseRatio", Frozen.BLEND),
        ("hair.gravity_dir", Frozen.GRAVITY),
        ("gravityDirection.x", Frozen.GRAVITY),
        ("gravity.direction", Frozen.GRAVITY),
        ("gravitydir", Frozen.GRAVITY),
        ("gravity.y", Frozen.GRAVITY),
        ("boneWeights[3]", Frozen.WEIGHTS),
        ("skirt.pin", Frozen.WEIGHTS),
        ("motion", Frozen.MOTION),
        ("evaluation_motion", Frozen.MOTION),
        ("animation.speed", Frozen.MOTION),
        ("evalShell.offset", Frozen.SHELL),
        ("FPS", Frozen.FPS),
        ("fps60", Frozen.FPS),
        ("targetFrameRate", Frozen.FPS),
        ("fixedDeltaTime", Frozen.FPS),
    ],
)
def test_探索で変えてはいけない項目は名前でも読み戻し名でも拒む(name: str, kind: Frozen) -> None:
    assert knobs.frozen(name) is kind
    with pytest.raises(Rejected, match=rf"つまみの名前 .*{kind.value}.*直し方: "):
        replace(STIFFNESS, name=name)
    with pytest.raises(Rejected, match=rf"つまみの読み戻し名 .*{kind.value}.*直し方: "):
        replace(STIFFNESS, readback=name)


@pytest.mark.parametrize(
    "name", ["gravityPower", "dragForce", "motionConstraint.maxDistance", "spring", "damping", "width"]
)
def test_変えてよい項目は禁止名と間違えない(name: str) -> None:
    assert knobs.frozen(name) is None
    assert replace(STIFFNESS, name=name).name == name


def test_刻みのあるつまみは範囲の中の刻みへ丸め_連続なら変えない() -> None:
    assert [knobs.effective(RADIUS, value) for value in (0.01, 0.0149, 0.0151, 0.05)] == [0.01, 0.01, 0.02, 0.05]
    assert knobs.effective(STIFFNESS, 1.2345) == 1.2345
    short = replace(RADIUS, step=0.03, default=0.04)
    assert knobs.effective(short, 0.05) == 0.04
    assert knobs.grid(short) == (0.03, 2)
    assert knobs.grid(RADIUS) == (0.01, 5)
    assert knobs.grid(STIFFNESS) is None


def test_元の設定は丸めても1ビットも変わらない() -> None:
    odd = Knob("spring", 0.1, 0.9, "1", 0.3, "髪", Timing.NEXT_TICK, 0.1, "spring")
    assert 0.1 + 2 * 0.1 != 0.3
    assert knobs.effective(odd, 0.31) == 0.3
    assert knobs.change_ratio(Space((odd,)), (0.31,)) == Change(0.0, 0.0)


@pytest.mark.parametrize("value", [-0.1, 4.1, math.nan, math.inf])
def test_範囲の外の値は拒む(value: float) -> None:
    with pytest.raises(Rejected, match=r"範囲 .*の外。直し方: "):
        knobs.effective(STIFFNESS, value)


def test_つまみの数と違う値は拒む() -> None:
    for values in ((1.0,), (1.0, 0.02, 0.0)):
        with pytest.raises(Rejected, match=rf"値の数 {len(values)} がつまみの数 2 と違う。直し方: "):
            knobs.rounded(SPACE, values)


def test_同じ有効値に丸められた候補は同じキーになる() -> None:
    assert knobs.key(SPACE, (1.0, 0.0201)) == knobs.key(SPACE, (1.0, 0.0199))
    assert knobs.key(SPACE, (1.0, 0.02)) != knobs.key(SPACE, (1.0, 0.03))
    assert knobs.key(SPACE, (1.0, 0.02)) != knobs.key(SPACE, (math.nextafter(1.0, 2.0), 0.02))
    assert knobs.key(SPACE, (0.0, 0.02)) == knobs.key(SPACE, (-0.0, 0.02))


def test_刻みだけの空間は候補の総数を数え_連続があれば数えない() -> None:
    assert knobs.size(SPACE) is None
    assert knobs.size(Space((RADIUS, replace(RADIUS, name="b", readback="b", step=0.02, default=0.03)))) == 15


def test_変更量は範囲の幅で割った差の二乗平均平方根と最大値() -> None:
    assert knobs.change_ratio(SPACE, (1.0, 0.02)) == Change(0.0, 0.0)
    found = knobs.change_ratio(SPACE, (4.0, 0.0101))
    assert found.largest == pytest.approx(0.75)
    assert found.rms == pytest.approx(math.sqrt((0.75**2 + 0.25**2) / 2))


def test_つまみが無いか名前の重なる宣言は拒む() -> None:
    with pytest.raises(Rejected, match=r"つまみが1つも無い。直し方: "):
        Space(())
    with pytest.raises(Rejected, match=r"名前が重なっている: hair\.stiffness。直し方: "):
        Space((STIFFNESS, replace(STIFFNESS, readback="other")))
    with pytest.raises(Rejected, match=r"読み戻し名が重なっている: joints\[0\]\.stiffness。直し方: "):
        Space((STIFFNESS, replace(STIFFNESS, name="other")))
