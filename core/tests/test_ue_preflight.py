import json
from collections.abc import Mapping, Sequence
from dataclasses import replace
from pathlib import Path

import pytest
from yurecheck.engine import preflight, ue_preflight
from yurecheck.engine.preflight import Item, Machine, State

SECRET = "somebody"


def touch(path: Path, text: str = "") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def add_engine(root: Path, minor: int | None = 8) -> None:
    touch(root / "Engine/Binaries/Win64/UnrealEditor-Cmd.exe")
    touch(root / "Engine/Binaries/DotNET/UnrealBuildTool/UnrealBuildTool.exe")
    if minor is not None:
        stamp = {"MajorVersion": 5, "MinorVersion": minor, "PatchVersion": 0}
        touch(root / "Engine/Build/Build.version", json.dumps(stamp))


def answering(home: Path, answers: Mapping[str, str]) -> preflight.Run:
    def run(arguments: Sequence[str]) -> str | None:
        if arguments[-1] == "installationPath":
            return f"{home / 'vs'}\r\n"
        return answers.get(Path(arguments[0]).name)

    return run


ANSWERS = {
    "git": "git version 2.51.0.windows.1\n",
    "uv": "uv 0.13.2\n",
    "cmake.exe": "cmake version 4.1.2-msvc1\n",
    "ctest.exe": "ctest version 4.1.2-msvc1\n",
    "vswhere.exe": "18.1.11304.174\r\n",
}


@pytest.fixture
def home(tmp_path: Path) -> Path:
    return tmp_path / SECRET


@pytest.fixture
def machine(home: Path) -> Machine:
    environ = {name: str(home / name) for name in ("ProgramFiles", "ProgramFiles(x86)")}
    touch(home / "ProgramFiles(x86)" / preflight.VSWHERE)
    for name in ("cmake", "ctest"):
        touch(home / "vs" / preflight.CMAKE / f"{name}.exe")
    for version in ("14.51.36231", "14.44.35207"):
        (home / "vs/VC/Tools/MSVC" / version).mkdir(parents=True)
    add_engine(home / "ProgramFiles/Epic Games/UE_5.8")
    return Machine("Windows", "10.0.26200", environ, 30 * 10**9, answering(home, ANSWERS))


def test_全部そろった機械では足りない物は無く場所も名前も出さない(machine: Machine) -> None:
    items = ue_preflight.inspect(machine)
    assert items == (
        Item("Windows", State.PRESENT, "10.0.26200"),
        Item("git", State.PRESENT, "2.51.0"),
        Item("uv", State.PRESENT, "0.13.2"),
        Item("cmake", State.PRESENT, "4.1.2(Visual Studio に同梱)"),
        Item("ctest", State.PRESENT, "4.1.2(Visual Studio に同梱)"),
        Item("C++ のコンパイラ(MSVC)", State.PRESENT, "18.1.11304.174。ツールセット: 14.44.35207, 14.51.36231"),
        Item("Unreal Engine 5.8", State.PRESENT, "5.8.0。エディタと UnrealBuildTool"),
        Item("空き容量 30 GB 以上", State.PRESENT, "30 GB"),
    )
    assert SECRET not in preflight.report(items)


def test_足りない物は途中で止めずに一度に全部出す() -> None:
    bare = Machine("Linux", "6.8.0", {}, 30 * 10**9 - 1, answering(Path("none"), {}))
    items = ue_preflight.inspect(bare)
    assert [item.name for item in items if item.state is State.MISSING] == [item.name for item in items]
    assert len(items) == 8


def test_PATHのcmakeがあればそれを使い_同梱とは書かない(machine: Machine, home: Path) -> None:
    known = replace(machine, run=answering(home, {**ANSWERS, "cmake": "cmake version 3.31.0\n"}))
    assert ue_preflight.bundled(known, "cmake") == Item("cmake", State.PRESENT, "3.31.0")


def test_同梱のcmakeが版を答えなければ足りないとする(machine: Machine, home: Path) -> None:
    broken = replace(machine, run=answering(home, {"vswhere.exe": "18.1"}))
    assert ue_preflight.bundled(broken, "ctest").state is State.MISSING


def test_推奨のツールセットが無ければコンパイラの詳細に書く(machine: Machine, home: Path) -> None:
    assert ue_preflight.recommended(machine) == "14.44"
    (home / "vs/VC/Tools/MSVC/14.44.35207").rmdir()
    (home / "vs/VC/Tools/MSVC" / SECRET).mkdir()
    found = ue_preflight.compiler(machine)
    assert found.state is State.PRESENT
    assert "ツールセット: 14.51.36231。UE 5.8 の推奨の 14.44 系が見つからない" in found.detail
    assert ue_preflight.recommended(machine) is None


def test_UEが無ければ入れ方を出す(machine: Machine, tmp_path: Path) -> None:
    how = "Epic Games Launcher で 5.8 を入れるか、UE_ROOT に UE のフォルダを書く"
    assert ue_preflight.unreal(replace(machine, environ={})) == Item("Unreal Engine 5.8", State.MISSING, how)
    empty = replace(machine, environ={"UE_ROOT": str(tmp_path / "empty")})
    assert ue_preflight.unreal(empty).detail == (f"UE_ROOT: UnrealEditor-Cmd.exe、UnrealBuildTool.exe が無い。{how}")


def test_UE_ROOTのUEを既定の場所より先に使い_使えなければ既定の場所を見る(machine: Machine, tmp_path: Path) -> None:
    own = tmp_path / "own"
    chosen = replace(machine, environ={**machine.environ, "UE_ROOT": str(own)})
    default = ue_preflight.engine(machine)
    assert default is not None
    assert ue_preflight.engine(chosen) == default
    add_engine(own)
    found = ue_preflight.engine(chosen)
    assert found is not None
    assert found.editor == own / "Engine/Binaries/Win64/UnrealEditor-Cmd.exe"
    assert found.builder == own / "Engine/Binaries/DotNET/UnrealBuildTool/UnrealBuildTool.exe"


def test_別の版のUEは足りないとし_版の読めないUEは分からないとする(machine: Machine, tmp_path: Path) -> None:
    own = tmp_path / "own"
    alone = replace(machine, environ={"UE_ROOT": str(own)})
    add_engine(own, 7)
    old = ue_preflight.unreal(alone)
    assert old.state is State.MISSING
    assert old.detail.startswith("UE_ROOT: 版が 5.7.0。")
    for broken in ("{", '{"MajorVersion": 5}'):
        touch(own / ue_preflight.STAMP, broken)
        assert ue_preflight.unreal(alone).state is State.UNKNOWN


def test_UnrealBuildToolの無いUEは足りないとする(machine: Machine) -> None:
    found = ue_preflight.engine(machine)
    assert found is not None
    found.builder.unlink()
    lost = ue_preflight.unreal(machine)
    assert lost.state is State.MISSING
    assert lost.detail.startswith("既定の場所: UnrealBuildTool.exe が無い。")


def test_入口は足りない物があれば1で_無ければ0で終わる(
    machine: Machine, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(preflight, "this_machine", lambda: machine)
    assert ue_preflight.main() == 0
    assert capsys.readouterr().out.endswith("足りない物は無い\n")
    monkeypatch.setattr(preflight, "this_machine", lambda: replace(machine, environ={}))
    assert ue_preflight.main() == 1
    assert "足りない物: cmake、ctest、C++ のコンパイラ(MSVC)、Unreal Engine 5.8\n" in capsys.readouterr().out
