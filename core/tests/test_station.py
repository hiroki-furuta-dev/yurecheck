import io
import sys
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path

import pytest
from yurecheck.engine import preflight, rounds, station, suite
from yurecheck.engine.preflight import Machine
from yurecheck.engine.station import Layout, Step
from yurecheck.trace.manifest import Rejected
from yurecheck.trace.verdict import Judgment, Outcome

COMMIT = "a" * 40
ANSWERS = {
    "git": "git version 2.51.0.windows.1\n",
    "uv": "uv 0.13.2\n",
    "dotnet": "8.0.134 [sdk]\n",
    "vswhere.exe": "17.14.36012.1\r\n",
}


def touch(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("", encoding="utf-8")


@dataclass
class Bench:
    layout: Layout
    machine: Machine
    broken: str = ""
    commands: list[tuple[str, ...]] = field(default_factory=list[tuple[str, ...]])

    def execute(self, command: Sequence[str]) -> int:
        self.commands.append(tuple(command))
        if self.broken and self.broken in " ".join(command):
            return 3
        if command[:2] == ("cmake", "--build"):
            touch(self.layout.work / "native" / "Release" / station.LIBRARY)
        if command[0] == "dotnet":
            touch(self.layout.work / "trace" / station.MANAGED)
        return 0


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    home = tmp_path / "home"
    environ = {name: str(home / name) for name in ("ProgramFiles", "ProgramFiles(x86)")}
    touch(home / "ProgramFiles(x86)" / preflight.VSWHERE)
    touch(home / "ProgramFiles" / "Unity" / "Hub" / "Editor" / preflight.UNITY / "Editor" / "Unity.exe")

    def run(arguments: Sequence[str]) -> str | None:
        if arguments[-1] == "--porcelain":
            return ""
        if arguments[-1] == "HEAD":
            return f"{COMMIT}\n"
        return ANSWERS.get(Path(arguments[0]).name)

    return Bench(Layout(tmp_path / "repo"), Machine("Windows", "10.0.26200", environ, 10**12, run))


def names(commands: Sequence[Sequence[str]]) -> list[str]:
    return [Path(command[0]).name for command in commands]


def test_DLLを試験ベクトルと照合してからUnityをビルドし仕事を流す(
    bench: Bench, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(Rejected, match="目録を読めない"):
        station.operate(bench.layout, bench.machine, bench.execute)
    assert names(bench.commands) == ["cmake", "cmake", "ctest", "dotnet", "Unity.exe", *["yurecheck.exe"] * 5]
    build, flow, _, offscreen, window, soak = bench.commands[-6:]
    assert build[build.index("-projectPath") + 1] == str(bench.layout.host)
    assert build[build.index("-executeMethod") + 1] == "Yurecheck.Unity.Builder.Build"
    assert build[build.index("-yurecheckPlayer") + 1] == flow[0]
    assert flow[flow.index("-yurecheck") + 1] == str(bench.layout.results / "run")
    assert soak[soak.index("-yurecheck") + 1] == str(bench.layout.results / "soak")
    assert "-batchmode" in offscreen
    assert "-nographics" not in offscreen
    assert "-batchmode" not in window
    assert window[window.index("-screen-fullscreen") + 1] == "0"
    commit = bench.layout.host / "Assets" / "StreamingAssets" / "commit.txt"
    assert commit.read_text(encoding="utf-8") == f"{COMMIT}\n"
    assert "-quit" not in build
    assert build[build.index("-logFile") + 1] == str(bench.layout.work / "editor.log")
    assert flow[flow.index("-logFile") + 1] == str(bench.layout.work / "player-run.log")
    assert capsys.readouterr().out.splitlines() == [
        "== 仕事の番号の照合",
        "29 本とも、別の機械で記録した番号と同じ",
        "== DLL のビルドの用意",
        "== DLL のビルド",
        "== DLL の試験ベクトルとの照合",
        "== Yurecheck.Trace のビルド",
        "== Unity の Player のビルド",
        "== 仕事を流す(run)",
        "== 仕事を流す(reversed)",
        "== 仕事を流す(offscreen)",
        "== 仕事を流す(window)",
        "== 仕事を流す(soak)",
    ]
    assert {"-batchmode", "-nographics"} <= set(build) & set(flow)


def test_PATHにcmakeが無ければVisualStudioに同梱のcmakeとctestで流す(bench: Bench, tmp_path: Path) -> None:
    home = tmp_path / "vs"
    for name in ("cmake", "ctest"):
        touch(home / preflight.CMAKE / f"{name}.exe")

    def run(arguments: Sequence[str]) -> str | None:
        return f"{home}\r\n" if arguments[-1] == "installationPath" else bench.machine.run(arguments)

    bench.broken = "ctest"
    with pytest.raises(Rejected, match="照合"):
        station.operate(bench.layout, replace(bench.machine, run=run), bench.execute)
    assert [command[0] for command in bench.commands] == [
        str(home / preflight.CMAKE / name) for name in ("cmake.exe", "cmake.exe", "ctest.exe")
    ]


def test_台のプロジェクトにDLLとcommitとUnityの版を置き仕事を書き直す(bench: Bench) -> None:
    touch(bench.layout.results / "run" / "results" / "old" / "manifest.json")
    touch(bench.layout.work / "native" / "Release" / station.LIBRARY)
    touch(bench.layout.work / "trace" / station.MANAGED)
    station.prepare(bench.layout, COMMIT)
    assets = bench.layout.host / "Assets"
    assert (assets / "Plugins" / "x86_64" / "yurecheck_refsolver.dll").is_file()
    assert (assets / "Plugins" / "Yurecheck.Trace.dll").is_file()
    assert (assets / "Resources").is_dir()
    assert (assets / "StreamingAssets" / "commit.txt").read_text(encoding="utf-8") == f"{COMMIT}\n"
    version = bench.layout.host / "ProjectSettings" / "ProjectVersion.txt"
    assert version.read_text(encoding="utf-8") == "m_EditorVersion: 6000.3.18f1\n"
    assert not (bench.layout.results / "run" / "results").exists()
    assert len(list((bench.layout.results / "run" / "jobs").iterdir())) == len(suite.cases())
    assert sorted(found.name for found in bench.layout.results.iterdir()) == sorted(
        found.name for found in rounds.rounds()
    )


def test_途中の失敗はそこで止めて名前とログの終わりを出す(bench: Bench) -> None:
    bench.broken = "ctest"
    with pytest.raises(Rejected, match="「DLL の試験ベクトルとの照合」が終了コード 3 で失敗した"):
        station.operate(bench.layout, bench.machine, bench.execute)
    assert names(bench.commands)[-1] == "ctest"
    log = bench.layout.editor_log
    touch(log)
    log.write_text("\n".join(f"行{index}" for index in range(50)), encoding="utf-8")
    text = station.tail(Step("x", (), log))
    assert text.splitlines()[1:3] == ["ログの最後の 40 行(editor.log):", "行10"]
    assert text.endswith("行49")
    assert station.tail(Step("x", ())) == ""


def test_流せなかった仕事の理由を失敗の文に添える(bench: Bench) -> None:
    def execute(command: Sequence[str]) -> int:
        code = bench.execute(command)
        if Path(command[0]).name == "yurecheck.exe":
            (bench.layout.results / "run" / "failures.txt").write_text("loaded: 骨 head が 0 本ある", encoding="utf-8")
            return 1
        return code

    with pytest.raises(Rejected, match=r"(?s)「仕事を流す\(run\)」が終了コード 1 で失敗した.*骨 head が 0 本ある"):
        station.operate(bench.layout, bench.machine, execute)


def test_道具が足りないかcommitしていない変更があれば何も流さない(bench: Bench) -> None:
    with pytest.raises(Rejected, match="要る道具が足りない"):
        station.operate(bench.layout, replace(bench.machine, free_bytes=0), bench.execute)

    def dirty(arguments: Sequence[str]) -> str | None:
        return " M core/x.py\n" if arguments[-1] == "--porcelain" else bench.machine.run(arguments)

    with pytest.raises(Rejected, match="commit していない変更がある"):
        station.operate(bench.layout, replace(bench.machine, run=dirty), bench.execute)

    def outside(arguments: Sequence[str]) -> str | None:
        return None if arguments[0] == "git" and arguments[1] == "-C" else bench.machine.run(arguments)

    with pytest.raises(Rejected, match="git の状態を読めない"):
        station.operate(bench.layout, replace(bench.machine, run=outside), bench.execute)
    assert bench.commands == []


def test_判定の表を画面とファイルに出し1つでも合格でなければ失敗で終わる(
    bench: Bench, capsys: pytest.CaptureFixture[str]
) -> None:
    bench.layout.results.mkdir(parents=True)
    good = Judgment("P01 向き", Outcome.PASS, "一致")
    assert station.concluded(bench.layout, [good]) == 0
    text = capsys.readouterr().out
    assert text.endswith("合格 1 / 1\n")
    assert (bench.layout.results / "report.md").read_text(encoding="utf-8") == text
    assert station.concluded(bench.layout, [good, Judgment("P02 単位", Outcome.NOT_OBSERVED, "無い")]) == 1


def test_入口は止まった理由を出して失敗で終わる(
    bench: Bench, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(preflight, "this_machine", lambda: replace(bench.machine, free_bytes=0))
    assert station.main() == 1
    assert capsys.readouterr().err.startswith("要る道具が足りない。直し方: ")


def test_入口は機械の文字コードに依らずUTF8で1行ずつ出す_子の出力と順が入れ替わらない(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    raw = io.BytesIO()
    monkeypatch.setattr(preflight, "this_machine", lambda: replace(bench.machine, free_bytes=0))
    monkeypatch.setattr(sys, "stderr", io.TextIOWrapper(raw, encoding="cp932"))
    assert station.main() == 1
    assert raw.getvalue().decode("utf-8").startswith("要る道具が足りない。直し方: ")


def test_道具の呼び出しは終了コードをそのまま返し無い道具は失敗にする() -> None:
    assert station.execute((sys.executable, "-c", "raise SystemExit(5)")) == 5
    assert station.execute(("yurecheck-no-such-tool",)) == 127
