from collections.abc import Sequence
from pathlib import Path

import pytest
from yurecheck.engine import breakage, rounds
from yurecheck.engine.suite import Case
from yurecheck.judge import thresholds
from yurecheck.synthetic import player
from yurecheck.trace import store
from yurecheck.trace.verdict import Outcome


def flow(directory: Path, cases: Sequence[Case]) -> None:
    for entry in cases:
        store.write(directory / "results" / entry.name, player.simulated(entry.job, player.spring_of(entry)))


def test_1回分の結果から層1の表を出す_約束の試験の表とは分ける(
    tmp_path: Path, capfdbinary: pytest.CaptureFixture[bytes]
) -> None:
    planned = {entry.name: entry for entry in rounds.rounds()}
    flow(tmp_path / "run", planned["run"].cases)
    assert breakage.main([str(tmp_path)]) == 1
    assert "目録を読めない" in capfdbinary.readouterr().err.decode("utf-8")
    flow(tmp_path / "reversed", planned["reversed"].cases)
    found = breakage.judge(tmp_path, thresholds.load())
    assert len(found) == 27 * 4 + 2 * 2
    assert {entry.outcome for entry in found} == {Outcome.PASS}
    assert [found[0].name, found[-1].name] == ["reference-still: 層① 非有限", "univrm: 層① 状態の持ち越し"]
    assert breakage.main([str(tmp_path)]) == 0
    text = capfdbinary.readouterr().out.decode("utf-8")
    assert text.endswith("合格 112 / 112\n層① 壊れる: 合格\n")


def test_結果のフォルダを1つだけ受ける(capfd: pytest.CaptureFixture[str]) -> None:
    assert breakage.main([]) == 2
    assert capfd.readouterr().err == "使い方: python -m yurecheck.engine.breakage <結果のフォルダ>\n"
