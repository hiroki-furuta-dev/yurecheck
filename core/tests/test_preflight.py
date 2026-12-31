import json
import subprocess
import sys
from collections.abc import Mapping, Sequence
from dataclasses import replace
from pathlib import Path

import pytest
from yurecheck.engine import preflight
from yurecheck.engine.preflight import Item, Machine, State

SECRET = "somebody"
ANSWERS = {
    "git": "git version 2.51.0.windows.1\n",
    "uv": "uv 0.13.2 (abc 2026-12-01)\n",
    "dotnet": f"6.0.400 [C:\\Users\\{SECRET}\\sdk]\n8.0.134 [C:\\Program Files\\dotnet\\sdk]\n",
    "vswhere.exe": "17.14.36012.1\r\n",
}
FOLDERS = ("ProgramFiles", "ProgramFiles(x86)", "ProgramData", "APPDATA", "LOCALAPPDATA")


def answering(answers: Mapping[str, str]) -> preflight.Run:
    def run(arguments: Sequence[str]) -> str | None:
        return answers.get(Path(arguments[0]).name)

    return run


def touch(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("", encoding="utf-8")


def add_editor(place: Path, version: str, player: bool = True) -> None:
    touch(place / version / "Editor" / "Unity.exe")
    if player:
        (place / version / preflight.MONO_PLAYER).mkdir(parents=True)


@pytest.fixture
def machine(tmp_path: Path) -> Machine:
    home = tmp_path / SECRET
    environ = {name: str(home / name) for name in FOLDERS}
    touch(home / "ProgramFiles(x86)" / preflight.VSWHERE)
    touch(home / "ProgramData" / "Unity" / "Unity_lic.ulf")
    add_editor(home / "ProgramFiles" / "Unity" / "Hub" / "Editor", preflight.UNITY)
    return Machine("Windows", "10.0.26200", environ, 30 * 10**9, answering(ANSWERS))


def states(machine: Machine) -> dict[str, State]:
    return {item.name: item.state for item in preflight.inspect(machine)}


def test_全部そろった機械では足りない物は無い(machine: Machine) -> None:
    items = preflight.inspect(machine)
    assert [(item.name, item.state) for item in items] == [
        ("Windows", State.PRESENT),
        ("git", State.PRESENT),
        ("uv", State.PRESENT),
        (".NET SDK 8 以降", State.PRESENT),
        ("C++ のコンパイラ(MSVC)", State.PRESENT),
        ("Unity 6000.3.18f1", State.PRESENT),
        ("Unity のライセンス", State.UNKNOWN),
        ("空き容量 30 GB 以上", State.PRESENT),
    ]
    assert [item.detail for item in items[:5]] == [
        "10.0.26200",
        "2.51.0",
        "0.13.2",
        "6.0.400, 8.0.134",
        "17.14.36012.1",
    ]
    assert preflight.report(items).endswith("\n\n足りない物は無い\n")


def test_足りない物は途中で止めずに一度に全部出す_入れ直しの往復を減らす() -> None:
    items = preflight.inspect(Machine("Linux", "6.8.0", {}, 30 * 10**9 - 1, answering({})))
    assert [item.name for item in items if item.state is State.MISSING] == [
        "Windows",
        "git",
        "uv",
        ".NET SDK 8 以降",
        "C++ のコンパイラ(MSVC)",
        "Unity 6000.3.18f1",
        "空き容量 30 GB 以上",
    ]
    assert preflight.report(items).splitlines()[-1] == (
        "足りない物: Windows、git、uv、.NET SDK 8 以降、C++ のコンパイラ(MSVC)、Unity 6000.3.18f1、空き容量 30 GB 以上"
    )


def test_結果に利用者の名前とフォルダの場所を出さない_公開のリポジトリに貼れる(machine: Machine) -> None:
    text = preflight.report(preflight.inspect(machine))
    assert SECRET not in text
    assert "\\" not in text
    assert "/" not in text


def test_別の版のUnityだけなら足りないとしある版を並べる(machine: Machine) -> None:
    place = Path(machine.environ["ProgramFiles"]) / "Unity" / "Hub" / "Editor"
    (place / preflight.UNITY).rename(place / "6000.3.24f1")
    add_editor(place, "2022.3.62f2")
    touch(place / SECRET / "Editor" / "Unity.exe")
    (place / "6000.4.1f1").mkdir()
    assert preflight.unity(machine) == Item(
        "Unity 6000.3.18f1",
        State.MISSING,
        "ある版: 2022.3.62f2, 6000.3.24f1。Unity Hub で 6000.3.18f1 を入れる",
    )


def test_UnityHubで変えた置き場のエディタも見つける(machine: Machine, tmp_path: Path) -> None:
    place = tmp_path / "elsewhere"
    add_editor(place, preflight.UNITY)
    setting = tmp_path / "roaming" / "UnityHub" / "secondaryInstallPath.json"
    touch(setting)
    setting.write_text(json.dumps(str(place)), encoding="utf-8")
    moved = replace(machine, environ={"APPDATA": str(tmp_path / "roaming")})
    assert preflight.unity(moved).state is State.PRESENT
    for broken in ('""', "{", "3"):
        setting.write_text(broken, encoding="utf-8")
        assert preflight.unity(moved).state is State.MISSING


def test_Playerの部品が決まった場所に無ければ分からないとする_ある物を足りないと言わない(
    machine: Machine, tmp_path: Path
) -> None:
    place = tmp_path / "bare" / "Unity" / "Hub" / "Editor"
    add_editor(place, preflight.UNITY, player=False)
    bare = replace(machine, environ={"ProgramFiles": str(tmp_path / "bare")})
    assert preflight.unity(bare).state is State.UNKNOWN


def test_ライセンスはファイルがあっても有効とは言わない_期限切れをあると出さない(
    machine: Machine, tmp_path: Path
) -> None:
    assert preflight.license_file(replace(machine, environ={})).state is State.UNKNOWN
    entitlement = tmp_path / "local" / "Unity" / "licenses" / "UnityEntitlementLicense.xml"
    entitlement.mkdir(parents=True)
    assert preflight.license_file(replace(machine, environ={"LOCALAPPDATA": str(tmp_path / "local")})) == Item(
        "Unity のライセンス",
        State.UNKNOWN,
        "ファイルはあるが、期限は見ていない。Unity Hub で期限が切れていないかを確かめる",
    )


def test_Cのコンパイラの部品が無いVisualStudioは足りないとする(machine: Machine) -> None:
    without = replace(machine, run=answering({**ANSWERS, "vswhere.exe": "\r\n"}))
    assert preflight.compiler(without).state is State.MISSING


def test_VisualStudioの場所はvswhereに文字コードを決めて尋ねる(machine: Machine) -> None:
    asked: list[tuple[str, ...]] = []

    def run(arguments: Sequence[str]) -> str | None:
        asked.append(tuple(arguments))
        return "C:/VS/18\r\nC:/VS/17\r\n"

    assert preflight.vs_install(replace(machine, run=run)) == Path("C:/VS/18")
    assert Path(asked[0][0]).name == "vswhere.exe"
    assert asked[0][-3:] == ("-utf8", "-property", "installationPath")
    assert preflight.vs_install(replace(machine, run=answering({"vswhere.exe": "\r\n"}))) is None
    assert preflight.vs_install(replace(machine, environ={}, run=run)) is None


def test_PATHに無いcmakeとctestはVisualStudioに同梱の物を使う(machine: Machine, tmp_path: Path) -> None:
    home = tmp_path / "vs"
    installed = replace(machine, run=answering({"vswhere.exe": f"{home}\r\n"}))
    assert preflight.cmake_tool(installed, "cmake") is None
    for name in ("cmake", "ctest"):
        tool = home / "Common7/IDE/CommonExtensions/Microsoft/CMake/CMake/bin" / f"{name}.exe"
        touch(tool)
        assert preflight.cmake_tool(installed, name) == str(tool)
    known = replace(machine, run=answering({"vswhere.exe": f"{home}\r\n", "cmake": "cmake version 4.1.2\n"}))
    assert preflight.cmake_tool(known, "cmake") == "cmake"
    assert preflight.cmake_tool(replace(machine, environ={}), "cmake") is None


def test_古いSDKだけなら足りないとする(machine: Machine) -> None:
    old = replace(machine, run=answering({"dotnet": "7.0.410 [x]\n"}))
    assert preflight.dotnet(old) == Item(".NET SDK 8 以降", State.MISSING, "ある版: 7.0.410。.NET SDK 8 を入れる")


def test_道具の出力は無い道具と失敗した道具で空にする() -> None:
    assert preflight.output((sys.executable, "-c", "print('1.2')")) == "1.2\n"
    assert preflight.output((sys.executable, "-c", "raise SystemExit(3)")) is None
    assert preflight.output(("yurecheck-no-such-tool", "--version")) is None


def test_道具の出力の改行は_Windowsの道具でも同じ形にそろえる() -> None:
    script = r"import sys; sys.stdout.buffer.write(b'1.2\r\n3.4\r5.6\n\r\n')"
    assert preflight.output((sys.executable, "-I", "-c", script)) == "1.2\n3.4\n5.6\n\n"


def test_確かめは標準の道具だけの1ファイルとして流せる_依存を入れる前に使う(tmp_path: Path) -> None:
    done = subprocess.run(
        (sys.executable, "-I", "-S", preflight.__file__), cwd=tmp_path, capture_output=True, check=False
    )
    text = done.stdout.decode("utf-8")
    assert text.startswith("| 物 | 状態 | 詳しく |\n")
    assert done.returncode == (1 if "| 足りない |" in text else 0)
    assert list(tmp_path.iterdir()) == []
