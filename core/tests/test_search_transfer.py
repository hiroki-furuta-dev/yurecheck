import ast
import math
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest
from yurecheck.search import holdout, transfer
from yurecheck.search.transfer import Body, Collider, Landmark, Row, Shift, Status
from yurecheck.trace.manifest import Rejected

CORE = Path(__file__).resolve().parents[1]
PLAIN = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
TURNED = ((0.0, 1.0, 0.0), (0.0, 0.0, 1.0), (1.0, 0.0, 0.0))
MARK = Landmark(0.5, TURNED, (0.2, 0.1, 0.4), 0.02, 0.2)
SHIFT = Shift(0.1, (0.5, -1.0, 0.25))
BALL = Collider("chest", 0.05, ((1.0, 2.0, 3.0),))
PILL = Collider("hips", 0.08, ((0.0, 0.0, 0.0), (0.0, 0.3, 0.0)))
BODY = Body("s1", {"chest": MARK, "hips": replace(MARK, axes=PLAIN)}, (BALL, PILL))


def same(found: tuple[float, ...], wanted: tuple[float, ...]) -> bool:
    return found == pytest.approx(wanted, abs=1e-12)


def test_半径は代表長に_位置は幅と厚みと長さに比例し_局所軸で回して写す() -> None:
    row = transfer.transferred(BODY, {"chest": SHIFT})
    assert (row.body, row.status, row.reason) == ("s1", Status.APPLIED, "")
    assert row.colliders[0].radius == pytest.approx(0.05 + 0.1 * 0.5)
    assert same(row.colliders[0].points[0], (1.0 + 0.25 * 0.4, 2.0 + 0.5 * 0.2, 3.0 - 1.0 * 0.1))
    assert row.colliders[1] == PILL


def test_カプセルは両端を同じだけ動かす() -> None:
    found = transfer.transferred(BODY, {"hips": SHIFT}).colliders[1]
    assert same(found.points[0], (0.1, -0.1, 0.1))
    assert same(found.points[1], (0.1, 0.2, 0.1))


@pytest.mark.parametrize(("delta", "wanted"), [(10.0, 0.2), (-10.0, 0.02), (0.0, 0.05)])
def test_半径は体ごとの範囲で止める(delta: float, wanted: float) -> None:
    found = transfer.transferred(BODY, {"chest": Shift(delta, (0.0, 0.0, 0.0))})
    assert found.colliders[0] == replace(BALL, radius=wanted)


def test_学習の体から差分を取り_同じ体に写すと元に戻る() -> None:
    fixed = transfer.transferred(BODY, {"chest": SHIFT, "hips": Shift(-0.05, (0.0, 0.1, 0.2))}).colliders
    shifts = transfer.learned(BODY, fixed)
    assert list(shifts) == ["chest", "hips"]
    assert shifts["chest"].radius == pytest.approx(SHIFT.radius)
    assert same(shifts["chest"].offset, SHIFT.offset)
    again = transfer.transferred(BODY, shifts).colliders
    for one, other in zip(again, fixed, strict=True):
        assert one.radius == pytest.approx(other.radius)
        assert all(same(own, wanted) for own, wanted in zip(one.points, other.points, strict=True))


def test_差分は骨ごとの当たり判定の平均で_動かさない骨は含めない() -> None:
    body = replace(BODY, colliders=(BALL, BALL, PILL))
    shifts = transfer.learned(body, (replace(BALL, radius=0.1), BALL, PILL))
    assert list(shifts) == ["chest"]
    assert shifts["chest"].radius == pytest.approx(0.05)
    assert transfer.learned(BODY, BODY.colliders) == {}


def test_対にならない当たり判定と_目印の無い学習の体は拒む() -> None:
    for fixed, why in (
        ((BALL,), "端の数が違う"),
        ((replace(BALL, group="hips"), PILL), "対にならない"),
        ((replace(BALL, points=PILL.points), PILL), "端の数が違う"),
    ):
        with pytest.raises(Rejected, match=rf"{why}。直し方: "):
            transfer.learned(BODY, fixed)
    with pytest.raises(Rejected, match=r"目印が無い: chest。直し方: "):
        transfer.learned(replace(BODY, landmarks={}), (replace(BALL, radius=0.1), PILL))
    bare = Collider("chest", 0.05, ())
    with pytest.raises(Rejected, match=r"対にならない。直し方: "):
        transfer.learned(replace(BODY, colliders=(bare,)), (replace(bare, radius=0.1),))


def test_目印か当たり判定の欠けた体は_適用不能の行を残し_何も変えない() -> None:
    blind = Body("s2", {"hips": MARK}, (BALL, PILL))
    bare = Body("s3", BODY.landmarks, (PILL,))
    rows = transfer.spread([BODY, blind, bare], {"chest": SHIFT})
    assert [row.status for row in rows] == [Status.APPLIED, Status.UNAPPLICABLE, Status.UNAPPLICABLE]
    assert rows[1] == Row("s2", Status.UNAPPLICABLE, "chest の目印が無い", (BALL, PILL))
    assert rows[2].reason == "chest の当たり判定が無い"


def test_成功率の分母は適用不能の体を含む() -> None:
    blind = replace(BODY, name="s2", landmarks={})
    rows = transfer.spread([BODY, blind, replace(BODY, name="s3"), replace(BODY, name="s4")], {"chest": SHIFT})
    assert transfer.success_rate(rows, ["s1", "s3"]) == 0.5
    assert transfer.success_rate(rows, []) == 0.0
    with pytest.raises(Rejected, match=r"適用していない体が合格に入っている: s2。直し方: "):
        transfer.success_rate(rows, ["s1", "s2"])
    for bad in ((), (rows[0], rows[0])):
        with pytest.raises(Rejected, match=r"同じ体の行が2つある。直し方: "):
            transfer.success_rate(bad, [])


def test_凍結した差分は読み戻せて_書き換えると拒む() -> None:
    text = transfer.freeze({"chest": SHIFT})
    found, kept = transfer.verified(text)
    assert found == {"chest": SHIFT}
    assert kept in text
    with pytest.raises(Rejected, match=r"SHA-256 と合わない"):
        transfer.verified(text.replace("-1.0", "-1.5"))
    with pytest.raises(Rejected, match=r"差分が1つも無い。直し方: "):
        transfer.freeze({})


@pytest.mark.parametrize(
    "inside",
    [
        {"schema": "other", "groups": {}},
        {"schema": transfer.SCHEMA},
        {"schema": transfer.SCHEMA, "groups": {"chest": {"delta_r": "1", "delta_o": [0, 0, 0]}}},
        {"schema": transfer.SCHEMA, "groups": {"chest": {"delta_o": [0, 0, 0]}}},
        {"schema": transfer.SCHEMA, "groups": {"chest": {"delta_r": 1, "delta_o": [0, 0]}}},
        {"schema": transfer.SCHEMA, "groups": {"chest": {"delta_r": 1}}},
    ],
)
def test_形の合わない差分は拒む(inside: dict[str, dict[str, dict[str, int]]]) -> None:
    with pytest.raises(Rejected, match=r"転用の差分を読めない: .*直し方: "):
        transfer.verified(holdout.sealed(inside))


@pytest.mark.parametrize(
    ("make", "why"),
    [
        (lambda: replace(MARK, length=0.0), "代表長か"),
        (lambda: replace(MARK, size=(0.1, math.nan, 0.1)), "代表長か"),
        (lambda: replace(MARK, low=0.3), "半径の範囲"),
        (lambda: replace(MARK, low=-0.1), "半径の範囲"),
        (lambda: replace(MARK, high=math.inf), "半径の範囲"),
        (lambda: replace(MARK, axes=(PLAIN[1], PLAIN[0], PLAIN[2])), "右手系でない"),
        (lambda: replace(MARK, axes=((2.0, 0.0, 0.0), PLAIN[1], (0.0, 0.0, 2.0))), "右手系でない"),
        (lambda: Shift(math.nan, (0.0, 0.0, 0.0)), "有限でない"),
        (lambda: Shift(0.0, (0.0, math.inf, 0.0)), "有限でない"),
    ],
)
def test_成り立たない目印と差分は拒む(make: Callable[[], object], why: str) -> None:
    with pytest.raises(Rejected, match=rf"{why}.*直し方: "):
        make()


def test_凍結と転用は_物差しと素材を直接読み込まない() -> None:
    for name in ("holdout", "transfer"):
        tree = ast.parse((CORE / "yurecheck" / "search" / f"{name}.py").read_text(encoding="utf-8"))
        read = [node.module or "" for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)]
        assert "yurecheck.trace.manifest" in read
        assert not [module for module in read if module.startswith(("yurecheck.ruler", "yurecheck.assets"))]
