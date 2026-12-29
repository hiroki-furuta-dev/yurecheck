import json
import math
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest
from yurecheck.experiment import ledger
from yurecheck.experiment.ledger import (
    Axis,
    Condition,
    Config,
    Cross,
    Engine,
    Entry,
    Familiarity,
    Forces,
    Generation,
    Instrument,
    Ledger,
    Mode,
    Origin,
    Reuse,
    Runtime,
    Subject,
)
from yurecheck.judge.standards import Tool
from yurecheck.trace.manifest import Rejected

UNITY = Runtime(Engine.UNITY, "6000.3.18f1", "player", "none", "c" * 40)
UNREAL = Runtime(Engine.UNREAL, "5.8.0", "game", "none", "c" * 40)
BASE = Condition(
    Subject("体", "1" * 64, Familiarity.KNOWN),
    Subject("歩き", "2" * 64, Familiarity.KNOWN),
    Config(Origin.DEFAULT, "3" * 64),
    UNITY,
    Instrument(Tool.UNIVRM, "0.131.5", "cpu"),
    Mode.P,
    60,
)
MADE = Generation("model-1", "4" * 64, 0.5, 0, 3)
PHYSBONE = Instrument(Tool.PHYSBONE, "3.7", "cpu")


def on(tool: Tool, runtime: Runtime = UNITY, enabled: bool = True) -> Condition:
    return replace(BASE, runtime=runtime, instrument=Instrument(tool, "1", "cpu", enabled))


def test_実行のキーは軸と名前と既知未知と出どころによらない() -> None:
    renamed = replace(
        BASE,
        body=Subject("別名", "1" * 64, Familiarity.UNSEEN),
        motion=Subject("別名", "2" * 64, Familiarity.UNSEEN),
        config=Config(Origin.LLM, "3" * 64, MADE),
    )
    ids = {
        Entry(axis, found).execution_id for axis in (Axis.A_BEFORE_AFTER, Axis.C_UNSEEN) for found in (BASE, renamed)
    }
    assert ids == {BASE.execution_id}
    assert BASE.execution_id == "aa9d4fd5d217287a09a62c6e70240fbc340224e8ae4b9208a39071c041af26ec"


@pytest.mark.parametrize(
    "changed",
    [
        replace(BASE, body=replace(BASE.body, sha256="9" * 64)),
        replace(BASE, motion=replace(BASE.motion, sha256="9" * 64)),
        replace(BASE, config=Config(Origin.DEFAULT, "9" * 64)),
        replace(BASE, runtime=replace(UNITY, version="6000.4")),
        replace(BASE, runtime=replace(UNITY, build="editor")),
        replace(BASE, runtime=replace(UNITY, render="offscreen")),
        replace(BASE, runtime=replace(UNITY, receiver="d" * 40)),
        replace(BASE, instrument=replace(BASE.instrument, tool=Tool.REFERENCE)),
        replace(BASE, instrument=replace(BASE.instrument, version="0.132")),
        replace(BASE, instrument=replace(BASE.instrument, solver="gpu")),
        replace(BASE, instrument=replace(BASE.instrument, enabled=False)),
        replace(BASE, mode=Mode.R),
        replace(BASE, fps=30),
        replace(BASE, forces=Forces(wind=(1.0, 0.0, 0.0))),
        replace(BASE, forces=Forces(gravity=(0.0, -1.6, 0.0))),
        replace(BASE, scale=2.0),
        replace(BASE, speed=1.5),
        replace(BASE, seed=1),
        replace(BASE, repeat=1),
    ],
)
def test_実行の条件が1つでも違えば別の実行になる(changed: Condition) -> None:
    assert changed.execution_id != BASE.execution_id


def test_負の0と整数の書き方で実行のキーは変わらない() -> None:
    same = replace(BASE, forces=Forces((-0.0, -9.81, -0.0), (-0.0, 0.0, 0.0)), scale=1, speed=1)
    assert same.execution_id == BASE.execution_id


def test_論理の行と新しく走らせる実行を別に数え_どの行を再利用したかを出す() -> None:
    other = replace(BASE, repeat=1)
    found = Ledger(
        (
            Entry(Axis.A_BEFORE_AFTER, BASE),
            Entry(Axis.B_PROVENANCE, BASE),
            Entry(Axis.B_PROVENANCE, other),
            Entry(Axis.D_TOOLS_IN_ENGINE, BASE),
        )
    ).accounts
    assert (found.logical, found.executions) == (4, 2)
    assert found.reuses == (Reuse(1, 0, BASE.execution_id), Reuse(3, 0, BASE.execution_id))


def test_軸どうしの再利用は条件のhashが合うときだけ_前提が崩れたら取り消せる() -> None:
    entries = (Entry(Axis.A_BEFORE_AFTER, BASE), Entry(Axis.B_PROVENANCE, BASE))
    assert len(Ledger(entries).accounts.reuses) == 1
    changed = replace(entries[1], condition=replace(BASE, config=Config(Origin.DEFAULT, "9" * 64)))
    assert Ledger((entries[0], changed)).accounts == ledger.Accounts(2, 2, ())


@pytest.mark.parametrize("cross", list(Cross))
def test_PhysBoneは軸Eのどの種類にも入れない(cross: Cross) -> None:
    condition = replace(BASE, instrument=PHYSBONE)
    assert Entry(Axis.D_TOOLS_IN_ENGINE, condition).condition.instrument.tool is Tool.PHYSBONE
    for enabled in (True, False):
        with pytest.raises(Rejected, match=r"PhysBone を軸 Eの比較.*直し方: "):
            Entry(Axis.E_CROSS_ENGINE, replace(condition, instrument=replace(PHYSBONE, enabled=enabled)), cross)


def test_PhysBoneはUnityの外のエンジンに置けない() -> None:
    with pytest.raises(Rejected, match=r"PhysBone をエンジン unreal.*直し方: "):
        replace(BASE, runtime=UNREAL, instrument=PHYSBONE)


@pytest.mark.parametrize("name", ["PhysBone", "VRC Phys Bone", "vrc_phys-bones", "VRCPhysBone"])
def test_目録の道具名の書き方が違ってもPhysBoneを見分ける(name: str) -> None:
    ledger.guard(name, "unity", Axis.D_TOOLS_IN_ENGINE)
    for engine, axis in (("unity", Axis.E_CROSS_ENGINE), ("unreal", None)):
        with pytest.raises(Rejected, match="J50"):
            ledger.guard(name, engine, axis)
    ledger.guard("univrm", "unreal", Axis.E_CROSS_ENGINE)


def test_台帳のファイルからもPhysBoneを軸Eに持ち込めない() -> None:
    raw = ledger.record(Entry(Axis.D_TOOLS_IN_ENGINE, replace(BASE, instrument=PHYSBONE)))
    with pytest.raises(Rejected, match="PhysBone を軸 E"):
        ledger.entry({**raw, "axis": "E", "cross": "E3"})


@pytest.mark.parametrize(
    ("make", "message"),
    [
        (lambda: replace(BASE, fps=0), "fps が 0"),
        (lambda: replace(BASE, scale=math.nan), "拡大縮小 が nan"),
        (lambda: replace(BASE, speed=-1.0), "動きの速さ が -1.0"),
        (lambda: replace(BASE, repeat=-1), "反復の番号か種が負"),
        (lambda: replace(BASE, seed=-1), "反復の番号か種が負"),
        (lambda: replace(BASE.body, sha256="A" * 64), "SHA-256 でない"),
        (lambda: replace(BASE.body, name=" "), "名前 が空"),
        (lambda: Config(Origin.DEFAULT, "3" * 63), "SHA-256 でない"),
        (lambda: Config(Origin.LLM, "3" * 64), "生成の記録が無い"),
        (lambda: Config(Origin.AUTO, "3" * 64, MADE), "LLM の生成の記録がある"),
        (lambda: replace(MADE, model=""), "モデル版 が空"),
        (lambda: replace(MADE, prompt_sha256=""), "指示文 の hash"),
        (lambda: replace(MADE, temperature=math.inf), "温度 inf"),
        (lambda: replace(MADE, index=3), "番号 3 が、回数 3"),
        (lambda: replace(MADE, index=0, attempts=0), "番号 0 が、回数 0"),
        (lambda: replace(UNITY, version=""), "エンジンの版 が空"),
        (lambda: replace(UNITY, receiver=""), "受け口の commit が空"),
        (lambda: replace(BASE.instrument, version=""), "道具の版 が空"),
        (lambda: replace(BASE.instrument, solver=""), "計算のモード が空"),
        (lambda: Forces(wind=(math.nan, 0.0, 0.0)), "重力か風に有限でない数"),
        (lambda: on(Tool.VRM4U), "VRM4U は unity の道具でない"),
        (lambda: on(Tool.UNIVRM, UNREAL), "UniVRM は unreal の道具でない"),
        (lambda: Entry(Axis.E_CROSS_ENGINE, BASE), "E0〜E5 の種類"),
        (lambda: Entry(Axis.A_BEFORE_AFTER, BASE, Cross.E2_EXISTING_PAIR), "E0〜E5 の種類"),
        (lambda: Entry(Axis.D_TOOLS_IN_ENGINE, on(Tool.UNIVRM, enabled=False)), "道具を切った行が軸 E の外"),
        (lambda: Entry(Axis.E_CROSS_ENGINE, BASE, Cross.E0_PRIMARY), "E0 に unity の UniVRM は入らない"),
        (lambda: Entry(Axis.E_CROSS_ENGINE, BASE, Cross.E1_REFERENCE), "E1 に unity の UniVRM は入らない"),
        (
            lambda: Entry(Axis.E_CROSS_ENGINE, on(Tool.KAWAII_PHYSICS, UNREAL), Cross.E2_EXISTING_PAIR),
            "E2 に unreal の Kawaii Physics は入らない",
        ),
        (
            lambda: Entry(Axis.E_CROSS_ENGINE, on(Tool.UNIVRM, enabled=False), Cross.E2_EXISTING_PAIR),
            "E2 に unity の 道具なし は入らない",
        ),
        (lambda: Ledger(()), "台帳に行が無い"),
        (lambda: Ledger((Entry(Axis.A_BEFORE_AFTER, BASE),) * 2), "2 行目が 1 行目と同じ軸"),
    ],
)
def test_欠けた項目と不正な組み合わせは拒む(make: Callable[[], object], message: str) -> None:
    with pytest.raises(Rejected, match=rf"{message}.*直し方: "):
        make()


def test_軸Eは設計で決めた対の両側を受け入れる() -> None:
    kept = [
        Entry(Axis.E_CROSS_ENGINE, on(tool, runtime, enabled), cross)
        for tool, runtime, enabled, cross in (
            (Tool.UNIVRM, UNITY, False, Cross.E0_PRIMARY),
            (Tool.VRM4U, UNREAL, False, Cross.E0_PRIMARY),
            (Tool.REFERENCE, UNREAL, True, Cross.E1_REFERENCE),
            (Tool.VRM4U, UNREAL, True, Cross.E2_EXISTING_PAIR),
            (Tool.MAGICA_CLOTH_2, UNITY, True, Cross.E3_ACROSS_TOOLS),
            (Tool.CHIFFON, UNREAL, True, Cross.E3_ACROSS_TOOLS),
            (Tool.KAWAII_PHYSICS, UNREAL, True, Cross.E4_MATCHED),
            (Tool.ANIM_DYNAMICS, UNREAL, True, Cross.E5_CORE_PORTABILITY),
        )
    ]
    assert Ledger(tuple(kept)).accounts.logical == 8


@pytest.mark.parametrize("label", ["体", "動き"])
def test_同じ体や動きを既知と未知の両方に置けない(label: str) -> None:
    unseen = (
        replace(BASE, body=replace(BASE.body, familiarity=Familiarity.UNSEEN))
        if label == "体"
        else replace(BASE, motion=replace(BASE.motion, familiarity=Familiarity.UNSEEN))
    )
    with pytest.raises(Rejected, match=rf"^{label} .*既知の行と未知の行の両方.*直し方: "):
        Ledger((Entry(Axis.A_BEFORE_AFTER, BASE), Entry(Axis.C_UNSEEN, unseen)))


def generated(index: int, repeat: int = 0) -> Entry:
    config = Config(Origin.LLM, f"{index}" * 64, replace(MADE, index=index))
    return Entry(Axis.B_PROVENANCE, replace(BASE, config=config, repeat=repeat))


def test_LLMの出力は記録した回数分すべてを使い選ばない() -> None:
    whole = tuple(generated(index, repeat) for repeat in range(2) for index in range(3))
    assert Ledger(whole).accounts.executions == 6
    with pytest.raises(Rejected, match=r"3 回の生成のうち、\[1\] 回目の行が無い.*直し方: "):
        Ledger((*whole[:4], whole[5]))


def test_LLMの別の回が同じ設定になった行は_2行と1つの実行に数える() -> None:
    twice = [replace(MADE, index=index, attempts=2) for index in range(2)]
    entries = tuple(
        Entry(Axis.B_PROVENANCE, replace(BASE, config=Config(Origin.LLM, "5" * 64, made))) for made in twice
    )
    assert Ledger(entries).accounts.executions == 1


def whole() -> Ledger:
    windy = replace(BASE, forces=Forces(wind=(0.5, 0.0, -1.0)), scale=1.5, fps=90, repeat=2)
    return Ledger(
        (
            Entry(Axis.A_BEFORE_AFTER, BASE),
            Entry(Axis.C_UNSEEN, windy),
            *(generated(index) for index in range(3)),
            Entry(Axis.E_CROSS_ENGINE, on(Tool.VRM4U, UNREAL), Cross.E2_EXISTING_PAIR),
            Entry(Axis.E_CROSS_ENGINE, on(Tool.UNIVRM, enabled=False), Cross.E0_PRIMARY),
        )
    )


def test_台帳は書いて読むと元に戻る(tmp_path: Path) -> None:
    path = tmp_path / "experiments.json"
    ledger.save(path, whole())
    assert ledger.load(path) == whole()
    assert ledger.text(ledger.load(path)) == path.read_text(encoding="utf-8")
    assert json.loads(path.read_text(encoding="utf-8"))["schema"] == "yurecheck.experiments/1.0.0"


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ('"fps":60', '"fps":30', "1 行目: execution_id が、行の条件から計算した値と違う"),
        ('"seed":0', '"seed":0,"extra":1', "決まりに無い項目"),
        ('"speed":1.0,', "", "必須の項目 speed が無い"),
        ('"fps":60,', "", "fps が整数でない"),
        ('"gravity":[0.0,-9.81,0.0]', '"gravity":[0.0]', "gravity が 3 個の数でない"),
        ('"gravity":[0.0,-9.81,0.0],', "", "gravity が配列でない"),
        (
            '"origin":"default"',
            '"origin":"guess"',
            "決まりに無い。直し方: default、auto、llm、hairdeck、yurecheck のどれか",
        ),
        ('"model":"model-1",', "", "3 行目: model が文字列でない"),
        ('"prompt_sha256":"' + "4" * 64 + '",', "", "prompt_sha256 が文字列でない"),
        ('"attempts":3,', "", "attempts が整数でない"),
        ("experiments/1.0.0", "experiments/9.0.0", "版が対応していない"),
        ('"entries":[', '"entries":[1,', "表でない要素"),
        ('{"schema"', '{"schema', "JSON として読めない"),
    ],
)
def test_欠けた項目や後から変えた条件のある台帳は読まない(old: str, new: str, message: str) -> None:
    text = ledger.text(whole())
    assert old in text
    with pytest.raises(Rejected, match=message) as caught:
        ledger.parse(text.replace(old, new, 1))
    assert "。直し方: " in str(caught.value)


def test_無い台帳のファイルは直し方を付けて拒む(tmp_path: Path) -> None:
    with pytest.raises(Rejected, match=r"台帳を読めない: .*直し方: "):
        ledger.load(tmp_path / "none.json")
