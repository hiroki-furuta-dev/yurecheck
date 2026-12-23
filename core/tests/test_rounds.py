import json
import shutil
from collections.abc import Sequence
from pathlib import Path

import pytest
from yurecheck.engine import rounds, suite
from yurecheck.engine.job import Tool
from yurecheck.engine.rounds import Usage
from yurecheck.ext import jsonvalue
from yurecheck.judge import thresholds
from yurecheck.synthetic import player
from yurecheck.trace import store
from yurecheck.trace.manifest import Rejected
from yurecheck.trace.verdict import Judgment, Outcome

LINES = thresholds.load()
SOAK = 6
PLANNED = rounds.rounds(SOAK)


def shown_as(directory: Path, render: str) -> None:
    path = directory / "manifest.json"
    found = dict(jsonvalue.table(jsonvalue.parse(path.read_text(encoding="utf-8"))) or {})
    found["engine"] = {**jsonvalue.member(found, "engine"), "render": render}
    path.write_text(jsonvalue.canonical(found), encoding="utf-8")


def flowed(directory: Path, found: rounds.Round, plain: Path) -> None:
    for entry in found.cases:
        target = directory / found.name / "results" / entry.name
        shutil.copytree(plain / rounds.original(entry.name), target)
        shown_as(target, found.render)


def steady(count: int) -> str:
    tools = [str(tool) for tool in suite.SPRUNG]
    return "".join(f"{index:03d}-{tools[index % 2]}-sway-0\t0.25\t1000\t2000\n" for index in range(count))


@pytest.fixture(scope="module")
def whole(tmp_path_factory: pytest.TempPathFactory) -> Path:
    directory = tmp_path_factory.mktemp("rounds")
    first, *others = PLANNED
    for entry in first.cases:
        target = directory / "run" / "results" / entry.name
        store.write(target, player.simulated(entry.job, player.spring_of(entry)))
        shown_as(target, "none")
    for found in others:
        flowed(directory, found, directory / "run" / "results")
    (directory / "soak" / rounds.USAGE).write_text(steady(2 * SOAK), encoding="utf-8")
    return directory


def failed(found: Sequence[Judgment]) -> list[str]:
    return [entry.name for entry in found if entry.outcome is not Outcome.PASS]


def test_同じ軌跡を書いた条件どうしは全部合格する(whole: Path) -> None:
    found = rounds.judge(whole, PLANNED, LINES)
    assert failed(found) == []
    assert len(found) == 1 + 25 + 4 + 4
    assert found[-1].detail == "11 本目から最後まで、1 本あたり 0 バイト増えた(線は 1e+06 バイト)"


def test_順か描画で結果が変われば不合格_どの仕事の何が違うかを出す(whole: Path, tmp_path: Path) -> None:
    shutil.copytree(whole, tmp_path / "bad")
    results = tmp_path / "bad" / "reversed" / "results"
    shutil.rmtree(results / "005-reference-sway-0")
    shutil.copytree(results / "000-univrm-reset", results / "005-reference-sway-0")
    with pytest.raises(Rejected, match="005-reference-sway-0 の軌跡が、今の仕事の結果でない"):
        rounds.judge(tmp_path / "bad", PLANNED, LINES)


def test_順を変えて軌跡が違うか読めなければ不合格_どの配列かを出す(whole: Path, tmp_path: Path) -> None:
    shutil.copytree(whole, tmp_path / "bad")
    results = tmp_path / "bad" / "reversed" / "results"
    plain = {entry.name: entry for entry in suite.cases()}["univrm-sway-0"]
    changed = results / "002-univrm-sway-0"
    shutil.rmtree(changed)
    store.write(changed, player.simulated(plain.job, suite.STILL))
    shown_as(changed, "none")
    (results / "000-univrm-reset" / "bones" / "final.npy").unlink()
    found = {entry.name: entry for entry in rounds.judge(tmp_path / "bad", PLANNED, LINES)}["P08 束の順"]
    assert found.outcome is Outcome.FAIL
    assert "6 本のうち 2 本が" in found.detail
    assert "000-univrm-reset: 実行 " in found.detail
    assert "array-missing" in found.detail
    lines, planned = LINES, PLANNED[1]
    read = suite.reader(tmp_path / "bad" / "reversed", planned.cases, lines)
    plain_trace = suite.reader(whole / "run", PLANNED[0].cases, lines)("univrm-sway-0")
    problem = rounds.same_outputs("x", plain_trace, read("002-univrm-sway-0"), "none")
    assert problem == "bones/final, bones/pos, bones/rot が違う"


def test_描画の条件が目録と違えば比べない_同じ条件どうしの一致を描画の確かめと数えない(
    whole: Path, tmp_path: Path
) -> None:
    shutil.copytree(whole, tmp_path / "bad")
    shown_as(tmp_path / "bad" / "window" / "results" / "000-reference-sway-0", "offscreen")
    found = [entry for entry in rounds.judge(tmp_path / "bad", PLANNED, LINES) if entry.outcome is not Outcome.PASS]
    assert [entry.name for entry in found] == ["P09 描画(ウィンドウ)"]
    assert "6 本のうち 1 本が" in found[0].detail
    assert "描画が normal の実行のはずが、目録は offscreen" in found[0].detail


def test_条件ごとに順と描画と本数を変えて同じ仕事を流す() -> None:
    plain, backward, offscreen, window, soak = rounds.rounds()
    assert [entry.name for entry in backward.cases[:2]] == ["000-univrm-reset", "001-univrm-hang"]
    assert [entry.name for entry in offscreen.cases[:2]] == ["000-reference-sway-0", "001-reference-hang"]
    assert offscreen.cases == window.cases
    assert len(soak.cases) == 100
    assert sorted(entry.name for entry in soak.cases) == [entry.name for entry in soak.cases]
    known = {entry.name: entry.job for entry in plain.cases}
    assert all(known[rounds.original(entry.name)] == entry.job for entry in (*backward.cases, *soak.cases))


def test_仕事の番号は記録した番号と同じ_別の機械で結果を判定し直せる(tmp_path: Path) -> None:
    assert rounds.same_ids() == Judgment("仕事の番号", Outcome.PASS, "28 本とも、別の機械で記録した番号と同じ")
    other = {**rounds.run_ids(), "loaded": "0" * 64}
    path = tmp_path / "ids.json"
    path.write_text(json.dumps(other), encoding="utf-8")
    found = rounds.same_ids(path)
    assert found.outcome is Outcome.FAIL
    assert found.detail.startswith("1 本の番号が、記録した番号と違う: loaded。")


def used(sizes: Sequence[int]) -> list[Usage]:
    return [Usage(f"{index:03d}-univrm-sway-0", 0.5, size, size) for index, size in enumerate(sizes)]


def test_メモリは始めの増えを除いて1本あたりの増えを線と比べる() -> None:
    warm = [*range(0, 10_000_000, 1_000_000), *[10_000_000] * 10]
    warm[0] = 1
    assert rounds.growth("x", warm, LINES).outcome is Outcome.PASS
    leaking = [2_000_000 * (index + 1) for index in range(20)]
    found = rounds.growth("x", leaking, LINES)
    assert found.outcome is Outcome.FAIL
    assert found.detail.startswith("11 本目から最後まで、1 本あたり 2e+06 バイト増えた(線は 1e+06 バイト)")
    assert rounds.growth("x", [1_000_000 * (index + 1) for index in range(20)], LINES).outcome is Outcome.PASS


@pytest.mark.parametrize("sizes", [[0] * 20, [5] * 10])
def test_メモリの量が取れないか本数が足りなければ未観測_0を増えなしと読まない(sizes: list[int]) -> None:
    assert rounds.growth("x", sizes, LINES).outcome is Outcome.NOT_OBSERVED


def test_時間は中央値と95パーセント点を出し線と比べる() -> None:
    seconds = [float(index + 1) for index in range(20)]
    found = rounds.pace(Tool.UNIVRM, [Usage("x", value, 1, 1) for value in seconds], LINES)
    assert found.outcome is Outcome.FAIL
    assert found.detail.startswith("20 本の中央値 10 秒、95 % 点 19 秒(線は 12 秒)")
    assert rounds.pace(Tool.UNIVRM, used([1] * 4), LINES).outcome is Outcome.PASS
    assert rounds.ranked([3.0, 1.0, 2.0], 0.5) == 2.0


def test_時間とメモリの記録が壊れていれば判定しない(tmp_path: Path) -> None:
    path = tmp_path / "usage.tsv"
    path.write_text("000-univrm-sway-0\t0.5\t10\t20\n", encoding="utf-8")
    assert rounds.usage(path) == (Usage("000-univrm-sway-0", 0.5, 10, 20),)
    path.write_text("000-univrm-sway-0\t0.5\n", encoding="utf-8")
    with pytest.raises(Rejected, match="時間とメモリの記録を読めない"):
        rounds.usage(path)
    with pytest.raises(Rejected, match="時間とメモリの記録を読めない"):
        rounds.usage(tmp_path / "none.tsv")


def test_入口は番号を書き直し結果を判定し使い方が違えば知らせる(
    whole: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(rounds, "RUN_IDS", tmp_path / "ids.json")
    monkeypatch.setattr(rounds, "rounds", lambda: PLANNED)
    assert rounds.main(["ids"]) == 0
    assert rounds.same_ids(tmp_path / "ids.json").outcome is Outcome.PASS
    assert rounds.main(["judge", str(whole)]) == 0
    assert capsys.readouterr().out.endswith("合格 34 / 34\n")
    assert rounds.main(["judge", str(tmp_path / "none")]) == 1
    assert "目録を読めない" in capsys.readouterr().err
    assert rounds.main([]) == 2
    assert capsys.readouterr().err.startswith("使い方: ")


def test_時間は道具ごとに分けて数えメモリは全部の並びで数える() -> None:
    found = [
        Usage(f"{index:03d}-{tool}-sway-0", seconds, 1000 + index, 5000)
        for index, (tool, seconds) in enumerate([("reference", 1.0), ("univrm", 3.0)] * 10)
    ]
    judged = rounds.soaked(found, LINES)
    assert [entry.name for entry in judged] == [
        "reference: 賭けD 1実行の時間",
        "univrm: 賭けD 1実行の時間",
        "賭けD メモリ(C# の管理)",
        "賭けD メモリ(Unity の確保)",
    ]
    assert judged[0].detail.startswith("10 本の中央値 1 秒、95 % 点 1 秒")
    assert judged[1].detail.startswith("10 本の中央値 3 秒、95 % 点 3 秒")
    assert "1 本あたり 1 バイト増えた" in judged[2].detail
    assert "1 本あたり 0 バイト増えた" in judged[3].detail
