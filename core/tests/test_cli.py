import re
import runpy
import sys
from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path

import pytest
from yurecheck import cli
from yurecheck.assets import patch
from yurecheck.engine import inspect, preflight, prepare, preview, tuning
from yurecheck.ext import arrays
from yurecheck.rating import serve
from yurecheck.report import demo, diff
from yurecheck.synthetic import dress, scene
from yurecheck.trace import store, summary

ROOT = Path(__file__).resolve().parents[2]
NAMES = ["demo", "inspect", "diff", "preview", "prepare", "tuning", "serve", "patch", "preflight"]


def test_ヘルプは全部のサブコマンドと終了コードを出す(capfd: pytest.CaptureFixture[str]) -> None:
    for flag in ("-h", "--help"):
        assert cli.main([flag]) == 0
        shown = capfd.readouterr().out
        assert re.findall(r"^  ([a-z]+) +\S", shown, re.MULTILINE) == NAMES
        assert re.findall(r"^  (\d)  ", shown, re.MULTILINE) == ["0", "2", "3", "4"]


def test_サブコマンドが無いか知らない名前なら_使える名前を示して4で終わる(capfd: pytest.CaptureFixture[str]) -> None:
    assert (cli.main([]), cli.main(["check"])) == (4, 4)
    first, second = capfd.readouterr().err.splitlines()
    assert first == f"サブコマンドが書かれていない。直し方: 次のどれかを書く: {', '.join(NAMES)}"
    assert second == f"サブコマンド check が無い。直し方: 次のどれかを書く: {', '.join(NAMES)}"


@pytest.mark.parametrize(
    ("name", "module"),
    [
        ("demo", demo),
        ("preview", preview),
        ("prepare", prepare),
        ("tuning", tuning),
        ("serve", serve),
        ("patch", patch),
    ],
)
def test_引数をそのまま渡し_終了コードを決まりに直す(
    name: str, module: object, monkeypatch: pytest.MonkeyPatch
) -> None:
    kept: list[list[str]] = []

    def answering(code: int) -> Callable[[Sequence[str]], int]:
        def main(arguments: Sequence[str]) -> int:
            kept.append(list(arguments))
            return code

        return main

    for code, wanted in ((0, 0), (1, 3), (2, 4)):
        monkeypatch.setattr(module, "main", answering(code))
        assert cli.main([name, "a", "--b"]) == wanted
    assert kept == [["a", "--b"]] * 3


@pytest.mark.parametrize("name", NAMES)
def test_どのサブコマンドもヘルプを出して0で終わる(name: str, capfd: pytest.CaptureFixture[str]) -> None:
    assert cli.main([name, "--help"]) == 0
    found = capfd.readouterr()
    assert "python -m yurecheck" in found.out and found.err == ""


def test_検品の終了コードは_合格0と不合格2と計測の不成立3をそのまま返し_ほかは4(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    kept: list[list[str]] = []
    for code, wanted in ((0, 0), (2, 2), (3, 3), (4, 4), (1, 4), (9, 4)):

        def answering(arguments: Sequence[str], found: int = code) -> int:
            kept.append(list(arguments))
            return found

        monkeypatch.setattr(inspect, "main", answering)
        assert cli.main(["inspect", "a.vrm", "--json"]) == wanted
    assert kept == [["a.vrm", "--json"]] * 6


def test_検品は合成のVRMで_0と2と3と4を返す(tmp_path: Path, capfd: pytest.CaptureFixture[str]) -> None:
    firm, soft = tmp_path / "firm.vrm", tmp_path / "soft.vrm"
    firm.write_bytes(dress.glb(4.0, 0.0, 0.9))
    soft.write_bytes(dress.glb(0.02, 0.3, 0.05))
    short = ["--motions", "head_turn", "--fps", "30", "--seconds", "3"]
    assert cli.main(["inspect", str(firm), *short]) == 0
    assert cli.main(["inspect", str(soft), *short]) == 2
    assert re.findall(r"^# 検品: (\w+)$", capfd.readouterr().out, re.MULTILINE) == ["PASS", "FAIL"]
    assert cli.main(["inspect", str(tmp_path / "none.vrm")]) == 3
    assert cli.main(["inspect"]) == 4
    assert cli.main(["inspect", str(firm), "--style", "toon"]) == 4


def test_回帰の比較の終了コードは_0と2と3をそのまま返し_ほかは4(monkeypatch: pytest.MonkeyPatch) -> None:
    kept: list[list[str]] = []
    for code, wanted in ((0, 0), (2, 2), (3, 3), (4, 4), (1, 4), (9, 4)):

        def answering(arguments: Sequence[str], found: int = code) -> int:
            kept.append(list(arguments))
            return found

        monkeypatch.setattr(diff, "main", answering)
        assert cli.main(["diff", "a", "b"]) == wanted
    assert kept == [["a", "b"]] * 6


def test_回帰の比較は合成の軌跡で_0と2と3と4を返す(tmp_path: Path, capfd: pytest.CaptureFixture[str]) -> None:
    plain = scene.recording("unity", 40, 60)
    points = arrays.floats(plain.arrays["bones/pos"])
    points[11, 6, 1] += 0.05
    loaded = {**plain.arrays, "bones/pos": arrays.view(arrays.block(points, "<f4"))}
    before, after = tmp_path / "before", tmp_path / "after"
    store.write(before, plain)
    store.write(after, replace(plain, arrays=loaded, summary=summary.count(loaded, plain.ticks)))
    assert cli.main(["diff", str(before), str(before)]) == 0
    assert cli.main(["diff", str(before), str(after)]) == 2
    assert re.findall(r"^判定: \*\*(.+)\*\*$", capfd.readouterr().out, re.MULTILINE) == ["回帰なし", "回帰あり"]
    assert cli.main(["diff", str(before), str(tmp_path / "none")]) == 3
    (after / "engine_summary.json").write_text("{}", encoding="utf-8")
    assert cli.main(["diff", str(before), str(after)]) == 3
    assert cli.main(["diff", str(before)]) == 4


def test_ヘルプは_2を検品の不合格と回帰ありだけが返すと書く(capfd: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["--help"]) == 0
    assert "  2  品質の未達。inspect の不合格と、diff の回帰ありだけが返す\n" in capfd.readouterr().out


def test_引数の誤りは4_入力の不足は3(tmp_path: Path, capfd: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["patch"]) == 4
    assert cli.main(["preview", "a.vrm"]) == 4
    assert cli.main(["demo", str(tmp_path)]) == 3
    assert "run/results が無い" in capfd.readouterr().err


def test_preflightは足りない物があれば4_引数は取らない(
    monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    for code, wanted in ((0, 0), (1, 4)):
        monkeypatch.setattr(preflight, "main", lambda found=code: found)
        assert cli.main(["preflight"]) == wanted
    assert cli.main(["preflight", "x"]) == 4
    assert "preflight は引数を取らない。直し方: " in capfd.readouterr().err


def test_環境の障害は4で_直し方を示す(monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]) -> None:
    def busy(_: Sequence[str]) -> int:
        raise OSError("ポートが使われている")

    monkeypatch.setattr(serve, "main", busy)
    assert cli.main(["serve"]) == 4
    assert capfd.readouterr().err.startswith("起動か環境の障害: ポートが使われている。直し方: ")


def test_モジュールとして流すと_終了コードで終わる(
    monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "argv", ["yurecheck", "demo"])
    with pytest.raises(SystemExit) as ended:
        runpy.run_module("yurecheck", run_name="__main__")
    assert ended.value.code == 0
    assert capfd.readouterr().out.startswith("# Yurecheck デモ\n")


def test_READMEのサブコマンドとリンクと数は_実物と合う() -> None:
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    written = set(re.findall(r"python -m yurecheck ([a-z]+)", text))
    assert written == set(NAMES)
    links = [found.group(1) for found in re.finditer(r"\]\(([^)]+)\)", text)]
    assert "docs/unity-results.md" in links
    assert [link for link in links if not link.startswith("https://") and not (ROOT / link).exists()] == []
    assert "36 / 36" in text and "合格 36 / 36" in (ROOT / "docs/unity-results.md").read_text(encoding="utf-8")
