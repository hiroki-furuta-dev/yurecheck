from pathlib import Path

import pytest
from yurecheck.ext import jsonvalue
from yurecheck.ext.jsonvalue import Json
from yurecheck.judge import thresholds
from yurecheck.judge.thresholds import State, Threshold
from yurecheck.trace.manifest import Rejected

ENTRY: dict[str, Json] = {"value": 0.5, "unit": "m", "state": "frozen", "basis": "測定 2026-01-01"}


def ledger(directory: Path, entries: dict[str, Json], version: str = "yurecheck.thresholds/1.0.0") -> Path:
    path = directory / "thresholds.json"
    path.write_text(jsonvalue.canonical({"schema": version, "entries": entries}), encoding="utf-8")
    return path


def test_しきい値は台帳から値と状態と根拠つきで読む_試験に値を直接書かない(tmp_path: Path) -> None:
    found = thresholds.load(
        ledger(tmp_path, {"E0.position_m": ENTRY, "count": {**ENTRY, "value": 3, "state": "provisional"}})
    )
    assert found.entries["E0.position_m"] == Threshold(0.5, "m", State.FROZEN, "測定 2026-01-01")
    assert found.entries["count"] == Threshold(3.0, "m", State.PROVISIONAL, "測定 2026-01-01")
    assert found.value("E0.position_m") == 0.5
    assert sorted(found.entries) == ["E0.position_m", "count"]


def test_台帳に無いしきい値は足し方を添えて拒む_既定の値で黙って判定しない(tmp_path: Path) -> None:
    found = thresholds.load(ledger(tmp_path, {"a": ENTRY}))
    with pytest.raises(Rejected, match=r"しきい値の台帳に b が無い。直し方: ledgers/thresholds\.json に"):
        found.value("b")


def test_刻みのdtの線は仮の状態で台帳にある_エンジンの実測の前でも試験を書ける() -> None:
    found = thresholds.load()
    assert found.value("P03.dt_abs_s") == 1e-9
    assert found.entries["P03.dt_abs_s"].state is State.PROVISIONAL
    assert found.entries["P03.dt_abs_s"].unit == "s"


def test_形の違うしきい値の台帳は読まない_根拠の無い値を使わない(tmp_path: Path) -> None:
    missing = {key: value for key, value in ENTRY.items() if key != "basis"}
    with pytest.raises(Rejected, match="'basis' is a required property"):
        thresholds.load(ledger(tmp_path, {"a": missing}))
    with pytest.raises(Rejected, match="'maybe' is not one of"):
        thresholds.load(ledger(tmp_path, {"a": {**ENTRY, "state": "maybe"}}))
    with pytest.raises(Rejected, match="しきい値の台帳がスキーマに合わない"):
        thresholds.load(ledger(tmp_path, {"a": ENTRY}, version="yurecheck.thresholds/2.0.0"))
    with pytest.raises(Rejected, match="does not match"):
        thresholds.load(ledger(tmp_path, {"a b": ENTRY}))
    with pytest.raises(Rejected, match="'x' is not of type 'number'"):
        thresholds.load(ledger(tmp_path, {"a": {**ENTRY, "value": "x"}}))


def test_読めないしきい値の台帳は場所を添えて拒む(tmp_path: Path) -> None:
    with pytest.raises(Rejected, match=r"しきい値の台帳を読めない: .*none\.json"):
        thresholds.load(tmp_path / "none.json")
    broken = tmp_path / "broken.json"
    broken.write_text("{", encoding="utf-8")
    with pytest.raises(Rejected, match=r"しきい値の台帳を読めない: .*JSON として読めない"):
        thresholds.load(broken)
    broken.write_text("[]", encoding="utf-8")
    with pytest.raises(Rejected, match="しきい値の台帳がスキーマに合わない"):
        thresholds.load(broken)


def test_真偽を数のしきい値として読まない() -> None:
    with pytest.raises(Rejected, match="しきい値の value が数でない"):
        thresholds.threshold({**ENTRY, "value": True})
    with pytest.raises(Rejected, match="しきい値の value が数でない"):
        thresholds.threshold({**ENTRY, "value": None})
    assert thresholds.threshold({**ENTRY, "value": 2}).value == 2.0


@pytest.mark.parametrize(
    ("key", "value", "unit"),
    [
        ("P11.bone_abs", 1e-5, "m"),
        ("E0.position_m", 1e-4, "m"),
        ("E0.rotation_deg", 0.05, "deg"),
        ("E1.position_m", 1e-4, "m"),
        ("E1.rotation_deg", 0.05, "deg"),
    ],
)
def test_受け入れの線は設計の値を仮の状態で台帳に置く_エンジンの実測で決め直すまで凍結しない(
    key: str, value: float, unit: str
) -> None:
    found = thresholds.load().entries[key]
    assert (found.value, found.unit, found.state) == (value, unit, State.PROVISIONAL)
    assert "決め直す" in found.basis
