import ast
import math
from dataclasses import replace
from pathlib import Path

import pytest
from yurecheck.experiment.ledger import (
    Axis,
    Condition,
    Config,
    Cross,
    Engine,
    Entry,
    Familiarity,
    Forces,
    Instrument,
    Ledger,
    Mode,
    Origin,
    Runtime,
    Subject,
)
from yurecheck.judge.standards import Tool
from yurecheck.report import compare
from yurecheck.report.result import Result, Values
from yurecheck.trace.manifest import Rejected
from yurecheck.trace.verdict import Outcome, Status

UNITY = Runtime(Engine.UNITY, "6000", "player", "none", "c")
UNREAL = Runtime(Engine.UNREAL, "5.8", "game", "none", "c")
BASE = Condition(
    Subject("体", "1" * 64, Familiarity.KNOWN),
    Subject("歩き", "2" * 64, Familiarity.KNOWN),
    Config(Origin.DEFAULT, "3" * 64),
    UNITY,
    Instrument(Tool.UNIVRM, "1", "cpu"),
    Mode.P,
    60,
)
FIXED = replace(BASE, config=Config(Origin.YURECHECK, "4" * 64))
NEW_BODY = Subject("未知の体", "5" * 64, Familiarity.UNSEEN)
NEW_MOTION = Subject("未知の動き", "6" * 64, Familiarity.UNSEEN)


def result(
    condition: Condition,
    penetration: float | None = 0.001,
    status: Status = Status.ESTABLISHED,
    breakage: Outcome = Outcome.PASS,
    official: Outcome = Outcome.PASS,
) -> Result:
    return Result(condition.execution_id, status, breakage, official, Values(penetration_m=penetration, swing_m=0.1))


def across(tool: Tool, runtime: Runtime, cross: Cross, condition: Condition = BASE) -> Entry:
    return Entry(
        Axis.E_CROSS_ENGINE, replace(condition, runtime=runtime, instrument=Instrument(tool, "1", "cpu")), cross
    )


def section(text: str, title: str) -> str:
    level = title.split(" ", 1)[0]
    rest = text.split(f"{title}", 1)[1]
    return rest.split(f"\n{level} ", 1)[0]


def rows(text: str) -> dict[str, list[str]]:
    cells = [[cell.strip() for cell in line.strip("|").split(" | ")] for line in text.splitlines() if line[:1] == "|"]
    return {row[0]: row[1:] for row in cells}


def test_AからEまで同じ見出しと同じ指標の列で出す() -> None:
    text = compare.report(Ledger((Entry(Axis.A_BEFORE_AFTER, BASE),)), [result(BASE)])
    titles = [line for line in text.splitlines() if line.startswith("## ")]
    assert [title[:6] for title in titles[1:]] == [f"## 軸 {name}" for name in "ABCDE"]
    assert text.count("この台帳に、この軸の行は無い。") == 4
    whole = Ledger(
        (
            Entry(Axis.A_BEFORE_AFTER, BASE),
            Entry(Axis.B_PROVENANCE, BASE),
            Entry(Axis.C_UNSEEN, replace(BASE, fps=30)),
            Entry(Axis.D_TOOLS_IN_ENGINE, BASE),
            across(Tool.UNIVRM, UNITY, Cross.E2_EXISTING_PAIR),
        )
    )
    columns = (
        "完了 | 計測不成立 | 破綻(層①) | 層② 不合格 | 貫通の深さ mm | 貫通の割合 % | ばたつき mm | 揺れ mm | 浮き mm "
        "| 収まり 秒 | 負荷 ms |"
    )
    assert compare.report(whole, [result(BASE)]).count(columns) == 5


def test_論理の行と実行を分けて数え_再利用の元の軸を書く() -> None:
    entries = (
        Entry(Axis.A_BEFORE_AFTER, BASE),
        Entry(Axis.A_BEFORE_AFTER, FIXED),
        Entry(Axis.B_PROVENANCE, BASE),
        Entry(Axis.B_PROVENANCE, FIXED),
        Entry(Axis.B_PROVENANCE, replace(BASE, config=Config(Origin.AUTO, "7" * 64))),
    )
    text = section(compare.report(Ledger(entries), [result(BASE)]), "## 台帳と完了")
    assert "- 論理の行: 5\n- 新しい実行: 3(再利用 2 行。" in text
    found = rows(text)
    assert found["A"] == ["2", "2", "0", "1/2(50.0%)", "0", "0"]
    assert found["B"] == ["3", "1", "A から 2", "1/3(33.3%)", "0", "0"]
    assert found["E"] == ["0", "0", "0", "0/0(—)", "0", "0"]


def test_未完了があれば分母つきの完了率と注意を必ず出す() -> None:
    many = tuple(Entry(Axis.A_BEFORE_AFTER, replace(BASE, repeat=index)) for index in range(2000))
    results = [result(entry.condition) for entry in many]
    text = compare.report(Ledger(many), results[:-1])
    assert "- 実行の完了率: 1999/2000(99.9%)" in text
    assert "**未完了の実行が 1 件ある。" in text
    whole = compare.report(Ledger(many), results)
    assert "- 実行の完了率: 2000/2000(100.0%)" in whole
    assert "未完了の実行が" not in whole


def test_計測不成立と破綻と公式の不合格を別の列に数え_不成立の値は混ぜない() -> None:
    conditions = [replace(BASE, repeat=index) for index in range(5)]
    results = [
        result(conditions[0], 0.002),
        result(conditions[1], 0.004, official=Outcome.FAIL),
        result(conditions[2], 0.9, Status.NOT_ESTABLISHED, Outcome.NOT_OBSERVED),
        result(conditions[3], None, breakage=Outcome.FAIL),
        result(conditions[4], None, Status.NOT_ESTABLISHED, Outcome.FAIL),
    ]
    text = compare.report(Ledger(tuple(Entry(Axis.D_TOOLS_IN_ENGINE, one) for one in conditions)), results)
    found = rows(section(text, "## 軸 D"))["Unity × UniVRM、元の設定"]
    assert found[:5] == ["5/5(100.0%)", "2", "2", "1", "3 (n=2/5)"]
    assert found[5] == "—"


def test_Aは同じ条件の前後を組にして差の中央値を出し_相手の無い行を数える() -> None:
    befores = [replace(BASE, repeat=index) for index in range(4)]
    afters = [replace(FIXED, repeat=index) for index in range(3)]
    results = [
        *(result(one, depth) for one, depth in zip(befores, (0.01, 0.02, 0.03, 0.9), strict=True)),
        *(result(one, depth) for one, depth in zip(afters[:2], (0.009, 0.013), strict=True)),
    ]
    entries = tuple(Entry(Axis.A_BEFORE_AFTER, one) for one in (*befores, *afters))
    text = section(compare.report(Ledger(entries), results), "## 軸 A")
    assert rows(text)["Unity × UniVRM"][:2] == ["2/3(66.6%)", "-4 (n=2/3)"]
    assert rows(text)["Unity × UniVRM"][4] == "+0 (n=2/3)"
    assert "組になる相手の無い行: 1 行" in text
    assert "「直した」とは書かない" in text


def test_Bは設定の出どころごとに分ける() -> None:
    origins = (Origin.DEFAULT, Origin.AUTO, Origin.HAIRDECK, Origin.YURECHECK)
    entries = tuple(
        Entry(Axis.B_PROVENANCE, replace(BASE, config=Config(origin, f"{index}" * 64)))
        for index, origin in enumerate(origins)
    )
    found = rows(section(compare.report(Ledger(entries), []), "## 軸 B"))
    assert [name for name in found if "UniVRM" in name] == [
        f"{name}、Unity × UniVRM" for name in ("既定", "自動", "HairDeck", "Yurecheck")
    ]


def test_Cは既知と未知の体と動きの2x2で出し_振った条件は混ぜない() -> None:
    cells = {
        "既知の体": (BASE, replace(BASE, motion=NEW_MOTION)),
        "未知の体": (replace(BASE, body=NEW_BODY), replace(BASE, body=NEW_BODY, motion=NEW_MOTION)),
    }
    varied = {
        "fps 30": replace(BASE, fps=30),
        "拡大縮小 2 倍": replace(BASE, scale=2.0),
        "動きの速さ 1.5 倍": replace(BASE, speed=1.5),
        "風 (1.0, 0.0, 0.0)": replace(BASE, forces=Forces(wind=(1.0, 0.0, 0.0))),
        "重力 (0.0, -1.6, 0.0)": replace(BASE, forces=Forces(gravity=(0.0, -1.6, 0.0))),
    }
    conditions = [*(one for row in cells.values() for one in row), *varied.values()]
    results = [result(one, 0.001 * (index + 1)) for index, one in enumerate(conditions)]
    text = section(compare.report(Ledger(tuple(Entry(Axis.C_UNSEEN, one) for one in conditions)), results), "## 軸 C")
    found = rows(text)
    assert found[""] == ["既知の動き", "未知の動き"]
    for name, depths in (("既知の体", (1, 2)), ("未知の体", (3, 4))):
        assert [cell.split("<br>")[0] for cell in found[name]] == ["完了 1/1(100.0%)"] * 2
        for shown, depth in zip(found[name], depths, strict=True):
            assert f"貫通の深さ mm {depth}、" in shown
    for index, name in enumerate(varied):
        assert found[f"{name}、Unity × UniVRM、元の設定"][4] == str(index + 5)


def test_Cの行の無い升は_行なしと書く() -> None:
    text = compare.report(Ledger((Entry(Axis.C_UNSEEN, BASE),)), [result(BASE)])
    found = rows(section(text, "## 軸 C"))
    assert found["既知の体"][1] == "行なし"
    assert found["未知の体"] == ["行なし", "行なし"]


def test_Eの差はエンジンと道具の組として出しエンジン単体の列を作らない() -> None:
    entries = (
        across(Tool.UNIVRM, UNITY, Cross.E2_EXISTING_PAIR),
        across(Tool.VRM4U, UNREAL, Cross.E2_EXISTING_PAIR),
    )
    results = [result(entries[0].condition, 0.001), result(entries[1].condition, 0.004)]
    text = section(compare.report(Ledger(entries), results), "## 軸 E")
    assert text.splitlines()[0] == " エンジンと道具の組の差"
    assert "エンジン単体の効果とは読めない(J24)" in text
    assert "### E2 既存の対(エンジンと道具の組の差)" in text
    names = [name for name in rows(text) if "Unity" in name or "UE" in name]
    assert names == [
        "Unity × UniVRM、元の設定",
        "UE × VRM4U、元の設定",
        "Unity × UniVRM、元の設定 → UE × VRM4U、元の設定",
    ]
    assert rows(text)[names[2]][:2] == ["1/1(100.0%)", "+3"]
    assert text.count("行なし") == 5


def test_E3は既定と直した後の2点を別々の組にし_設計に無い道具の組は作らない() -> None:
    cross = Cross.E3_ACROSS_TOOLS
    entries = tuple(
        across(tool, runtime, cross, condition)
        for condition in (BASE, FIXED)
        for tool, runtime in (
            (Tool.UNIVRM, UNITY),
            (Tool.KAWAII_PHYSICS, UNREAL),
            (Tool.CHAOS_CLOTH, UNREAL),
        )
    )
    text = section(compare.report(Ledger(entries), []), "## 軸 E")
    assert [name for name in rows(text) if "→" in name] == [
        "Unity × UniVRM、元の設定 → UE × Kawaii Physics、元の設定",
        "Unity × UniVRM、候補 → UE × Kawaii Physics、候補",
    ]
    assert "組になる相手の無い行: 2 行" in text


def test_E4は源を_行き先の既定と合わせた後の両方と比べる() -> None:
    cross = Cross.E4_MATCHED
    entries = (
        across(Tool.UNIVRM, UNITY, cross),
        across(Tool.KAWAII_PHYSICS, UNREAL, cross),
        across(Tool.KAWAII_PHYSICS, UNREAL, cross, FIXED),
    )
    text = section(compare.report(Ledger(entries), []), "## 軸 E")
    assert [name.split(" → ")[1] for name in rows(text) if "→" in name] == [
        "UE × Kawaii Physics、元の設定",
        "UE × Kawaii Physics、候補",
    ]


def test_Eは入力の条件が違う行を組にしない() -> None:
    entries = (
        across(Tool.UNIVRM, UNITY, Cross.E2_EXISTING_PAIR),
        across(Tool.VRM4U, UNREAL, Cross.E2_EXISTING_PAIR, replace(BASE, mode=Mode.R)),
    )
    text = section(compare.report(Ledger(entries), []), "## 軸 E")
    assert "両側のそろった組が無い" in text
    assert "組になる相手の無い行: 2 行" in text


def test_E5は両エンジンの判定の数だけを出し_値の差は出さない() -> None:
    entries = tuple(across(Tool.REFERENCE, runtime, Cross.E5_CORE_PORTABILITY) for runtime in (UNITY, UNREAL))
    text = section(compare.report(Ledger(entries), []), "## 軸 E")
    assert "UE × 参照、元の設定" in rows(text)
    assert "同じ Python の核" in text
    assert "差(後 − 前)" not in text


def test_収まらなかった実行は時間に混ぜず_数で出す() -> None:
    other = replace(BASE, repeat=1)
    results = [
        replace(result(BASE), values=Values(settling_s=0.25)),
        replace(result(other), values=Values(unsettled=True)),
    ]
    text = compare.report(Ledger(tuple(Entry(Axis.D_TOOLS_IN_ENGINE, one) for one in (BASE, other))), results)
    assert rows(section(text, "## 軸 D"))["Unity × UniVRM、元の設定"][9] == "0.25 (n=1/2)、収まらず 1"


def test_台帳に無い結果と重なった結果は拒む() -> None:
    found = Ledger((Entry(Axis.A_BEFORE_AFTER, BASE),))
    with pytest.raises(Rejected, match=r"台帳に無い実行の結果.*直し方: "):
        compare.report(found, [result(FIXED)])
    with pytest.raises(Rejected, match=r"同じ実行の結果が2つ.*直し方: "):
        compare.report(found, [result(BASE), result(BASE)])


def test_測った値は負と有限でない数と1を超える割合を拒む() -> None:
    assert Values(penetration_share=1.0, load_ms=0.0).penetration_share == 1.0
    for bad in (-0.1, math.nan, math.inf):
        with pytest.raises(Rejected, match=r"load_ms が .*直し方: "):
            Values(load_ms=bad)
    with pytest.raises(Rejected, match=r"割合が 1 を超える.*直し方: "):
        Values(penetration_share=1.01)
    with pytest.raises(Rejected, match=r"収まらなかった実行.*直し方: "):
        Values(settling_s=0.1, unsettled=True)


def test_計測不成立の実行を層1の合格にできない() -> None:
    with pytest.raises(Rejected, match=r"計測不成立の実行が、層①で合格.*直し方: "):
        result(BASE, status=Status.NOT_ESTABLISHED)


CORE = Path(__file__).resolve().parents[1]


def imported(path: Path) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found |= {entry.name for entry in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            found |= {node.module, *(f"{node.module}.{entry.name}" for entry in node.names)}
    return {name for name in found if name.startswith("yurecheck.")}


def test_台帳と集計の本体は参照の計算とエンジンの層を読み込まない() -> None:
    seen: set[str] = set()
    waiting = {"yurecheck.experiment.ledger", "yurecheck.report.compare", "yurecheck.report.diff"}
    while waiting:
        name = waiting.pop()
        seen.add(name)
        path = CORE / f"{name.replace('.', '/')}.py"
        if path.is_file():
            waiting |= imported(path) - seen
    assert {"yurecheck.experiment.ledger", "yurecheck.report.compare", "yurecheck.report.diff"} <= seen
    assert not [name for name in seen if name.startswith(("yurecheck.ruler", "yurecheck.engine"))]
