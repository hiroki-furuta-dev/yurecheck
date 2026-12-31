from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path

import pytest
from yurecheck.engine import preflight, station, suite, ue_preflight, ue_station, ue_suite
from yurecheck.engine.preflight import Machine
from yurecheck.engine.suite import Case
from yurecheck.engine.ue_station import UeLayout
from yurecheck.ext import jsonvalue
from yurecheck.judge import thresholds
from yurecheck.synthetic import player
from yurecheck.trace import store
from yurecheck.trace.manifest import Rejected
from yurecheck.trace.verdict import Judgment, Outcome

COMMIT = "a" * 40
LINES = thresholds.load()
GOOD = Judgment("P01 向き", Outcome.PASS, "一致")
BAD = Judgment("P02 単位", Outcome.FAIL, "違う")


def touch(path: Path, text: str = "") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def flowed(directory: Path, entry: Case, render: str = "none") -> None:
    found = player.simulated(entry.job, player.spring_of(entry))
    engine = {**jsonvalue.member(found.header, "engine"), "render": render}
    store.write(directory / "results" / entry.name, replace(found, header={**found.header, "engine": engine}))


@dataclass
class Bench:
    layout: UeLayout
    machine: Machine
    unreal: Path
    broken: str = ""
    playing: bool = False
    commands: list[tuple[str, ...]] = field(default_factory=list[tuple[str, ...]])

    def execute(self, command: Sequence[str]) -> int:
        self.commands.append(tuple(command))
        if self.broken and self.broken in " ".join(command):
            return 3
        if command[1] == "--build":
            for name in (station.LIBRARY, *ue_station.LIBRARIES):
                touch(self.layout.native / "Release" / name, name)
        if self.playing and "-game" in command:
            name = Path(command[-1].removeprefix("-yurecheck=")).name
            batch = next(found for found in ue_suite.batches() if found.name == name)
            for entry in batch.cases:
                flowed(self.layout.results / name, entry, batch.render)
        return 0


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    home, layout = tmp_path / "home", UeLayout(tmp_path / "repo")
    unreal = home / "UE"
    environ = {"UE_ROOT": str(unreal), "ProgramFiles(x86)": str(home / "x86")}
    touch(home / "x86" / preflight.VSWHERE)
    touch(unreal / ue_preflight.EDITOR)
    touch(unreal / ue_preflight.BUILDER)
    touch(layout.project)
    touch(layout.root / "native/include/yurecheck/job.hpp", "job")
    (home / "vs/VC/Tools/MSVC/14.44.35207").mkdir(parents=True)
    for name in ("cmake", "ctest"):
        touch(home / "vs" / preflight.CMAKE / f"{name}.exe")

    def run(arguments: Sequence[str]) -> str | None:
        match arguments[-1]:
            case "--porcelain":
                return ""
            case "HEAD":
                return f"{COMMIT}\n"
            case "installationPath":
                return f"{home / 'vs'}\r\n"
            case _:
                return None if arguments[0] in ("cmake", "ctest") else "tool 1.2.3\n"

    return Bench(layout, Machine("Windows", "10.0.26200", environ, 10**12, run), unreal)


def judging(monkeypatch: pytest.MonkeyPatch, judged: Judgment, compared: Judgment = GOOD) -> list[tuple[Path, Path]]:
    asked: list[tuple[Path, Path]] = []

    def compare(unity: Path, unreal: Path, _: object) -> ue_suite.Comparison:
        asked.append((unity, unreal))
        check = ue_suite.Check(compared)
        return ue_suite.Comparison((ue_suite.Pair("x", check, check),))

    def judge(_directory: Path, _lines: object) -> list[Judgment]:
        return [judged]

    monkeypatch.setattr(ue_suite, "judge", judge)
    monkeypatch.setattr(ue_suite, "compare", compare)
    return asked


def test_ビルドから判定までを決まった順と引数で流す(
    bench: Bench, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    judging(monkeypatch, GOOD)
    assert ue_station.operate(bench.layout, bench.machine, bench.execute) == 0
    layout, native = bench.layout, str(bench.layout.root / "build/ue-station/native")
    host = layout.root / "engines/ue/host"
    configure, build, check, *targets = bench.commands[:5]
    assert Path(configure[0]).name == "cmake.exe"
    assert configure[1:] == (
        *("-S", str(layout.root / "native"), "-B", native),
        *("-A", "x64", "-T", "v143,version=14.44", "--fresh"),
    )
    assert build[1:] == ("--build", native, "--config", "Release")
    assert Path(check[0]).name == "ctest.exe"
    assert targets == [
        (
            str(bench.unreal / ue_preflight.BUILDER),
            *(name, "Win64", "Development", f"-Project={host / 'YurecheckHost.uproject'}", "-WaitMutex"),
            f"-Log={layout.work / f'build-{name}.log'}",
        )
        for name in ("YurecheckHostEditor", "YurecheckHost")
    ]
    drawing = {
        "run": ("-nullrhi",),
        "reversed": ("-nullrhi",),
        "offscreen": ("-RenderOffscreen",),
        "window": ("-windowed", "-ResX=640", "-ResY=360"),
    }
    assert bench.commands[5:] == [
        (
            *(str(bench.unreal / ue_preflight.EDITOR), str(host / "YurecheckHost.uproject"), "-game"),
            *(*flags, "-unattended", "-nosplash", "-nosound", "-nopause"),
            f"-abslog={layout.work / f'game-{name}.log'}",
            f"-yurecheck={layout.results / name}",
        )
        for name, flags in drawing.items()
    ]
    shown = capsys.readouterr().out
    assert [line for line in shown.splitlines() if line.startswith("== ")][3:6] == [
        "== UE のビルド(YurecheckHostEditor)",
        "== UE のビルド(YurecheckHost)",
        "== 仕事を流す(run)",
    ]
    assert (layout.results / "report.md").read_text(encoding="utf-8") == suite.report([GOOD])
    assert not (layout.results / "compare.md").exists()


def test_ツールセットは指定を優先し_推奨の版が無ければ指定しない(bench: Bench) -> None:
    bench.broken = "-S"
    with pytest.raises(Rejected):
        ue_station.operate(bench.layout, bench.machine, bench.execute, toolset="14.51")
    assert "v145,version=14.51" in bench.commands[-1]
    (bench.unreal.parent / "vs/VC/Tools/MSVC/14.44.35207").rmdir()
    with pytest.raises(Rejected):
        ue_station.operate(bench.layout, bench.machine, bench.execute)
    assert "-T" not in bench.commands[-1]


def test_台にライブラリとヘッダとcommitを置き_古い物を消して仕事を書き直す(bench: Bench) -> None:
    layout = bench.layout
    bench.execute(("cmake", "--build"))
    place = layout.root / "engines/ue/host/Plugins/Yurecheck/Source/ThirdParty/YurecheckNative"
    old = (place / "include/yurecheck/old.hpp", place / "lib/Win64/old.lib", layout.results / "run/results/old/x")
    for path in old:
        touch(path)
    ue_station.prepare(layout, COMMIT)
    assert [path for path in old if path.exists()] == []
    assert (place / "include/yurecheck/job.hpp").read_text(encoding="utf-8") == "job"
    assert sorted(path.name for path in (place / "lib/Win64").iterdir()) == [
        "yurecheck_coordinates.lib",
        "yurecheck_job.lib",
        "yurecheck_reference_tool.lib",
        "yurecheck_refsolver.dll",
        "yurecheck_refsolver.lib",
        "yurecheck_trace.lib",
    ]
    assert (layout.host / "commit.txt").read_text(encoding="utf-8") == f"{COMMIT}\n"
    jobs = {path.name: len(list((path / "jobs").iterdir())) for path in layout.results.iterdir()}
    assert jobs == {found.name: len(found.cases) for found in ue_suite.batches()}


def test_渡した参照のDLLをビルドした物の代わりに置き_無ければ流さない(bench: Bench) -> None:
    layout, given = bench.layout, bench.layout.root / "given.dll"
    with pytest.raises(Rejected, match=r"--solver の DLL が無い。直し方: "):
        ue_station.operate(layout, bench.machine, bench.execute, solver=given)
    assert bench.commands == []
    touch(given, "unity")
    bench.broken = "YurecheckHostEditor"
    with pytest.raises(Rejected):
        ue_station.operate(layout, bench.machine, bench.execute, solver=given)
    placed = layout.third_party / "lib/Win64"
    assert (placed / station.LIBRARY).read_text(encoding="utf-8") == "unity"
    assert (placed / "yurecheck_refsolver.lib").read_text(encoding="utf-8") == "yurecheck_refsolver.lib"


def test_失敗はそこで止めてログの終わりと流せなかった仕事の理由を出す(bench: Bench) -> None:
    layout = bench.layout
    touch(layout.build_log("YurecheckHost"), "error C1083")
    bench.broken = "YurecheckHost Win64"
    with pytest.raises(Rejected, match=r"(?s)「UE のビルド\(YurecheckHost\)」が終了コード 3 で失敗した.*error C1083"):
        ue_station.operate(layout, bench.machine, bench.execute)
    assert "-game" not in bench.commands[-1]
    touch(layout.game_log("run"), "LogYurecheck: 止まった")

    def execute(command: Sequence[str]) -> int:
        if "-game" not in command:
            return 0
        touch(layout.results / "run/failures.txt", "loaded: 骨 head が無い")
        return 1

    with pytest.raises(Rejected, match=r"(?s)「仕事を流す\(run\)」.*LogYurecheck: 止まった.*骨 head が無い"):
        ue_station.operate(layout, bench.machine, execute)


@pytest.mark.parametrize(("judged", "compared", "code"), [(GOOD, GOOD, 0), (BAD, GOOD, 1), (GOOD, BAD, 1)])
def test_Unityの結果を渡せば比較の表も書き_両方の合否を終了コードにする(
    bench: Bench, monkeypatch: pytest.MonkeyPatch, judged: Judgment, compared: Judgment, code: int
) -> None:
    layout, unity = bench.layout, bench.layout.root / "unity"
    layout.results.mkdir(parents=True)
    asked = judging(monkeypatch, judged, compared)
    assert ue_station.concluded(layout, unity, LINES) == code
    assert asked == [(unity, layout.results)]
    assert (layout.results / "report.md").read_text(encoding="utf-8") == suite.report([judged])
    text = (layout.results / "compare.md").read_text(encoding="utf-8")
    assert text.endswith("両エンジンの比較: 合格でない\n" if compared is BAD else "両エンジンの比較: 合格\n")


def test_Unityの結果が無くても約束の試験が落ちれば失敗で終わる(bench: Bench, monkeypatch: pytest.MonkeyPatch) -> None:
    bench.layout.results.mkdir(parents=True)
    asked = judging(monkeypatch, BAD)
    assert ue_station.concluded(bench.layout, None, LINES) == 1
    assert asked == []


def test_物差しで流した軌跡は約束の試験とUnityとの比較の両方に合格する(bench: Bench) -> None:
    unity = bench.layout.root / "unity"
    for entry in ue_suite.shared():
        flowed(unity / "run", entry)
    bench.playing = True
    assert ue_station.operate(bench.layout, bench.machine, bench.execute, unity) == 0
    report = (bench.layout.results / "report.md").read_text(encoding="utf-8")
    assert report.endswith("合格 19 / 19\n")


def test_台かUnityの結果か道具が無いか_commitしていない変更があれば何も流さない(bench: Bench) -> None:
    def dirty(arguments: Sequence[str]) -> str | None:
        return " M x.py\n" if arguments[-1] == "--porcelain" else bench.machine.run(arguments)

    with pytest.raises(Rejected, match="commit していない変更がある"):
        ue_station.operate(bench.layout, replace(bench.machine, run=dirty), bench.execute)
    with pytest.raises(Rejected, match="要る道具が足りない"):
        ue_station.operate(bench.layout, replace(bench.machine, free_bytes=0), bench.execute)
    with pytest.raises(Rejected, match=r"run/results が無い。直し方: "):
        ue_station.operate(bench.layout, bench.machine, bench.execute, bench.layout.root)
    bench.layout.project.unlink()
    with pytest.raises(Rejected, match=r"engines/ue/host/YurecheckHost\.uproject。直し方: "):
        ue_station.operate(bench.layout, bench.machine, bench.execute)
    assert bench.commands == []


def test_入口は引数を渡し_止まった理由を出して失敗で終わる(
    bench: Bench, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(preflight, "this_machine", lambda: bench.machine)
    monkeypatch.setattr(station, "ROOT", bench.layout.root)
    monkeypatch.setattr(station, "execute", bench.execute)
    bench.broken = "-S"
    assert ue_station.main(["--toolset", "14.51"]) == 1
    assert "v145,version=14.51" in bench.commands[-1]
    assert "「DLL のビルドの用意」が終了コード 3 で失敗した" in capsys.readouterr().err
    assert ue_station.main(["--unity-results", str(bench.layout.root)]) == 1
    assert "run/results が無い" in capsys.readouterr().err
    assert ue_station.main(["--solver", str(bench.layout.root / "none.dll")]) == 1
    assert "--solver の DLL が無い" in capsys.readouterr().err
