from dataclasses import replace
from pathlib import Path

import pytest
from yurecheck.assets import shell
from yurecheck.engine import denting, suite
from yurecheck.judge import thresholds
from yurecheck.judge.thresholds import State
from yurecheck.metrics.penetration import Dent
from yurecheck.synthetic import dress, player
from yurecheck.trace import store
from yurecheck.trace.manifest import Rejected
from yurecheck.trace.verdict import Finding

LINES = thresholds.load()
CASES = {entry.name: entry for entry in suite.cases()}
PICKED = tuple(CASES[name] for name in ("off-sway", "univrm-rate-30", "univrm-deform"))


def flow(directory: Path) -> None:
    for entry in PICKED:
        store.write(directory / "run" / "results" / entry.name, player.simulated(entry.job, player.spring_of(entry)))


def test_評価殻は素材の体に蓋をした閉じた外向きの面_素材の面は変えない() -> None:
    body = denting.surface(denting.BODY)
    assert len(shell.shells(body.rest, body.triangles)) == 1
    assert shell.volume(body.rest, body.triangles) == pytest.approx(0.25 * 0.125 * 0.75)
    assert body.rest == tuple(vertex.point for vertex in dress.BODY.vertices)
    assert len(body.triangles) == len(dress.BODY.triangles) + 12


def test_記録した骨から貫通を測って表にする_合否は付けない(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfdbinary: pytest.CaptureFixture[bytes]
) -> None:
    monkeypatch.setattr(suite, "cases", lambda: PICKED)
    assert denting.main([str(tmp_path)]) == 1
    assert "目録を読めない" in capfdbinary.readouterr().err.decode("utf-8")
    flow(tmp_path)
    found = denting.measure(tmp_path, LINES)
    assert list(found) == ["univrm-rate-30", "univrm-deform"]
    assert found["univrm-rate-30"] == Dent(0.0, 0, 0.0)
    bent = found["univrm-deform"]
    assert bent.deepest_m == pytest.approx(0.0561, abs=1e-4)
    assert bent.frame == 29
    assert bent.place is not None
    assert bent.share == pytest.approx(0.0418, abs=1e-4)
    assert denting.main([str(tmp_path)]) == 0
    text = capfdbinary.readouterr().out.decode("utf-8")
    assert "| univrm-rate-30 | 0 | 0 | 0 |\n| univrm-deform | 56.1 | 29 | 4.18 |\n" in text
    assert text.endswith("合否は付けていない。線は、人の良否を集めてから決める\n")


def test_計測不成立の実行の貫通は出さない(tmp_path: Path) -> None:
    flow(tmp_path)
    trace = store.read(tmp_path / "run" / "results" / "univrm-deform")
    broken = replace(trace, findings=(Finding("array-sha256", "bones/pos", "違う"),))
    with pytest.raises(Rejected, match=r"計測不成立\(array-sha256\)。直し方: "):
        denting.dent(broken, denting.BODY, dress.SPRING, LINES)


def test_結果のフォルダを1つだけ受ける(capfd: pytest.CaptureFixture[str]) -> None:
    assert denting.main([]) == 2
    assert capfd.readouterr().err == "使い方: python -m yurecheck.engine.denting <結果のフォルダ>\n"


def test_測る点の間隔と数え始める深さは仮の状態で台帳にある() -> None:
    wanted = {denting.SPACING: 0.005, denting.SLACK: 0.001}
    assert {key: LINES.value(key) for key in wanted} == wanted
    assert {LINES.entries[key].state for key in wanted} == {State.PROVISIONAL}
