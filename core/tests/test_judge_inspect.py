import ast
import json
import math
from dataclasses import replace
from pathlib import Path

import pytest
from yurecheck.ext import jsonvalue
from yurecheck.ext.jsonvalue import Json
from yurecheck.judge import inspect, thresholds
from yurecheck.judge.inspect import Inspection, Measure, Motion, Reading, StyleProfile, Verdict
from yurecheck.judge.thresholds import State
from yurecheck.trace.manifest import Rejected

CORE = Path(__file__).resolve().parents[1]
ROOT = CORE.parent
LINES = thresholds.load()
ANIME, REALISTIC = inspect.STYLES["anime"], inspect.STYLES["realistic"]
CALM = {
    Measure.NONFINITE: 0.0,
    Measure.STRETCH: 0.00001,
    Measure.REACH: 0.5,
    Measure.SPEED: 1.0,
    Measure.PENETRATION: 0.001,
    Measure.SHARE: 0.001,
    Measure.LIFT: 0.01,
    Measure.FLUTTER: 0.001,
    Measure.SWING: 0.1,
}


def motion(name: str = "spin", changes: dict[Measure, float | None] | None = None) -> Motion:
    values = {**CALM, **(changes or {})}
    return Motion(
        name,
        10.0,
        tuple(
            Reading(measure, value, place, place, "前髪", (place,))
            for place, (measure, value) in enumerate(values.items())
            if value is not None
        ),
    )


def judged(*motions: Motion, profile: StyleProfile = ANIME) -> Inspection:
    return inspect.inspect(motions, profile, LINES)


def test_組み込みの作風はどれも仮で_アニメ調は揺れを許し_写実はばたつきと浮きを抑える() -> None:
    assert set(inspect.STYLES) == {"anime", "realistic"}
    assert {found.state for found in inspect.STYLES.values()} == {State.PROVISIONAL}
    assert all(name == found.name for name, found in inspect.STYLES.items())
    for measure in (Measure.SWING, Measure.FLUTTER, Measure.LIFT):
        assert ANIME.limits[measure] > REALISTIC.limits[measure]
    for measure in (Measure.PENETRATION, Measure.SHARE):
        assert ANIME.limits[measure] < REALISTIC.limits[measure]
    assert inspect.style("anime") is ANIME
    with pytest.raises(Rejected, match="作風 toon が無い。直し方: 次のどれかを書く: anime, realistic"):
        inspect.style("toon")


def test_全部が線の中なら合格_同じ動きでも作風で合否が変わる() -> None:
    assert judged(motion(), motion("hop")).verdict is Verdict.PASS
    lively = motion(changes={Measure.SWING: 0.5})
    assert judged(lively).verdict is Verdict.PASS
    assert judged(lively, profile=REALISTIC).verdict is Verdict.FAIL
    sunk = motion(changes={Measure.PENETRATION: 0.006})
    assert judged(sunk).verdict is Verdict.FAIL
    assert judged(sunk, profile=REALISTIC).verdict is Verdict.PASS


@pytest.mark.parametrize("measure", list(Measure))
def test_どの指標も_線を超えれば不合格_線ちょうどは合格(measure: Measure) -> None:
    limit = inspect.limits(ANIME, LINES)[measure]
    assert judged(motion(changes={measure: limit})).verdict is Verdict.PASS
    found = judged(motion(changes={measure: limit * 1.5 + 0.0001}))
    assert found.verdict is Verdict.FAIL
    assert found.worst is not None
    assert found.worst[1].measure is measure


def test_層1の線は台帳から_層3の線は作風から取る() -> None:
    found = inspect.limits(ANIME, LINES)
    assert list(found) == list(Measure)
    assert found[Measure.STRETCH] == LINES.value("L1.stretch_rel")
    assert found[Measure.REACH] == LINES.value("L1.swing_ratio")
    assert found[Measure.SPEED] == LINES.value("L1.speed_heights")
    assert (found[Measure.NONFINITE], found[Measure.SWING]) == (0.0, ANIME.limits[Measure.SWING])


def test_測れない指標があれば計測不成立_不合格があれば不合格を先に取る() -> None:
    lost = motion(changes={Measure.FLUTTER: None})
    bad = motion("hop", {Measure.LIFT: 1.0})
    assert judged(motion(), lost).verdict is Verdict.UNMEASURED
    assert judged(lost, bad).verdict is Verdict.FAIL
    assert judged(motion(changes={Measure.FLUTTER: None, Measure.LIFT: 1.0})).verdict is Verdict.FAIL
    nothing = judged(Motion("spin", 10.0, ()))
    assert (nothing.verdict, nothing.worst) == (Verdict.UNMEASURED, None)
    assert "最悪: 測れた値が無い" in inspect.report(nothing)
    with pytest.raises(Rejected, match="動きが1つも無い。直し方: "):
        judged()


def test_最悪は線との比で選び_同じ指標は部位の中の最大を取る() -> None:
    first = motion(changes={Measure.PENETRATION: 0.010})
    second = motion("hop", {Measure.LIFT: 0.2})
    more = replace(second, readings=(*second.readings, Reading(Measure.LIFT, 0.3, 7, 9, "後ろ髪")))
    found = judged(first, more)
    assert found.worst is not None
    where, check = found.worst
    assert (where.motion.name, check.measure, check.excess) == ("hop", Measure.LIFT, pytest.approx(6.0))
    assert check.reading is not None
    assert (check.reading.part, check.reading.first_tick, check.reading.last_tick) == ("後ろ髪", 7, 9)
    still = judged(motion(changes=dict.fromkeys(Measure, 0.0))).worst
    assert still is not None
    assert still[1].measure is not Measure.NONFINITE


def test_報告は合否と最悪の刻みと_超えた指標と仮の状態を書く() -> None:
    changes: dict[Measure, float | None] = {Measure.PENETRATION: 0.0123, Measure.SHARE: 0.02, Measure.FLUTTER: None}
    text = inspect.report(judged(motion(), motion("a|b", changes)))
    lines = text.splitlines()
    assert lines[0] == "# 検品: FAIL"
    assert lines[2] == "最悪: a|b の刻み 4(0.40 秒)、前髪 の貫通の深さ 12.3 mm(線 5 mm)"
    assert lines[7] == (
        "| a/b | FAIL | 貫通の深さ | 12.3 mm | 5 mm | 4(0.40 秒) | 前髪 | 貫通の深さ、貫通の面積 × 時間 | ばたつき |"
    )
    assert lines[6].startswith("| spin | PASS | 層① 発散の変位 | 0.5 倍 | 2.01 倍 | 2(0.20 秒) | 前髪 | — | — |")
    assert "作風: anime(provisional)。" in lines[9]
    ranged = replace(motion(), readings=(Reading(Measure.FLUTTER, 0.1, 10, 14, "前髪"),))
    assert "刻み 10〜14(1.00 秒)" in inspect.report(judged(ranged))


def test_JSONは全部の指標と最悪を書き_無限大はnullにする() -> None:
    found = judged(motion(changes={Measure.SPEED: math.inf, Measure.LIFT: None}))
    raw = inspect.as_json(found)
    assert jsonvalue.parse(jsonvalue.canonical(raw)) == raw
    assert (raw["schema"], raw["verdict"]) == ("yurecheck.inspection/1.0.0", "FAIL")
    assert raw["profile"] == {"name": "anime", "state": "provisional", "basis": ANIME.basis}
    assert raw["worst"] == {
        "motion": "spin",
        "measure": "speed_heights",
        "verdict": "FAIL",
        "limit": 25.0,
        "value": None,
        "first_tick": 3,
        "last_tick": 3,
        "part": "前髪",
    }
    checks = {check["measure"]: check for check in jsonvalue.tables(jsonvalue.tables(raw, "motions")[0], "checks")}
    assert set(checks) == set(Measure)
    assert (checks["lift_ratio"]["verdict"], checks["lift_ratio"]["value"]) == ("UNMEASURED", None)
    assert (checks["swing_ratio"]["verdict"], checks["swing_ratio"]["value"]) == ("PASS", 0.1)
    empty = inspect.as_json(judged(Motion("spin", 10.0, ())))
    assert empty["worst"] is None


@pytest.mark.parametrize(("value", "first", "last"), [(math.nan, 0, 0), (-0.1, 0, 0), (0.1, -1, 0), (0.1, 3, 2)])
def test_読めない値と刻みは拒む(value: float, first: int, last: int) -> None:
    with pytest.raises(Rejected, match="直し方: "):
        Reading(Measure.LIFT, value, first, last, "前髪")


CUSTOM: dict[str, Json] = {
    "schema": "yurecheck.style/1.0.0",
    "name": "うちの作風",
    "state": "frozen",
    "basis": "20 体を人が見て決めた",
    "limits": {
        "penetration_m": 0,
        "penetration_share": 0.5,
        "lift_ratio": 0.1,
        "flutter_ratio": 0.2,
        "swing_ratio": 0.7,
    },
}


def test_作風はJSONのファイルから読める(tmp_path: Path) -> None:
    path = tmp_path / "style.json"
    path.write_text(json.dumps(CUSTOM), encoding="utf-8")
    found = inspect.load(path)
    assert (found.name, found.state, found.limits[Measure.SWING]) == ("うちの作風", State.FROZEN, 0.7)
    assert judged(motion(), profile=found).verdict is Verdict.FAIL
    assert judged(motion(changes={Measure.PENETRATION: 0.0}), profile=found).verdict is Verdict.PASS
    with pytest.raises(Rejected, match="作風のファイルを読めない"):
        inspect.load(tmp_path / "無い.json")


LIMITS: dict[str, Json] = {measure.value: 0.1 for measure in inspect.STYLED}


@pytest.mark.parametrize(
    ("change", "why"),
    [
        ({"schema": "yurecheck.style/2"}, "形が決まりと違う"),
        ({"more": 1}, "形が決まりと違う"),
        ({"state": "final"}, "作風の状態 final が無い"),
        ({"name": ""}, "名前か根拠が空"),
        ({"basis": ""}, "名前か根拠が空"),
        ({"basis": 3}, "文字列でない"),
        ({"limits": {"swing_ratio": 0.1}}, "線が決まりと違う"),
        ({"limits": {**LIMITS, "stretch_ratio": 1.0}}, "知らない線がある: stretch_ratio"),
        ({"limits": {**LIMITS, "swing_ratio": "0.1"}}, "数でない"),
        ({"limits": {**LIMITS, "swing_ratio": True}}, "数でない"),
        ({"limits": {**LIMITS, "swing_ratio": -0.1}}, "0 以上の有限の数"),
    ],
)
def test_決まりに合わない作風は拒む(change: dict[str, Json], why: str) -> None:
    with pytest.raises(Rejected, match=why):
        inspect.profile(jsonvalue.canonical({**CUSTOM, **change}))
    with pytest.raises(Rejected, match="JSON として読めない"):
        inspect.profile("{")


def test_READMEの作風の例は_そのまま読める() -> None:
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    example = text.split("```json\n")[1].split("```")[0]
    assert inspect.profile(example).limits == ANIME.limits


def imported(path: Path) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found |= {entry.name for entry in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            found |= {node.module, *(f"{node.module}.{entry.name}" for entry in node.names)}
    return {name for name in found if name.split(".")[0] in ("yurecheck", "numpy")}


def reached(start: str) -> set[str]:
    seen: set[str] = set()
    waiting = {start}
    while waiting:
        name = waiting.pop()
        seen.add(name)
        path = CORE / f"{name.replace('.', '/')}.py"
        if path.is_file():
            waiting |= imported(path) - seen
    return seen


def test_判定の層は例外なしで物差しに届かず_探索と報告で届くのは前からある2つだけ() -> None:
    names = {
        f"yurecheck.{layer}.{path.stem}"
        for layer in ("judge", "search", "report")
        for path in (CORE / "yurecheck" / layer).glob("*.py")
    }
    assert {"yurecheck.judge.inspect", "yurecheck.search.sensitivity", "yurecheck.report.repro"} <= names
    found = {name for name in names if any(one.startswith("yurecheck.ruler") for one in reached(name))}
    judging = {name for name in names if name.startswith("yurecheck.judge.")}
    assert "yurecheck.judge.deform" in judging
    assert found & judging == set()
    assert found == {"yurecheck.report.demo", "yurecheck.report.sample"}
    assert not [name for name in names if "numpy" in imported(CORE / f"{name.replace('.', '/')}.py")]
