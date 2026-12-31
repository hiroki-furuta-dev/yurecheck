import re
import runpy
import shutil
from dataclasses import replace
from pathlib import Path

import pytest
from yurecheck.engine import suite, timing
from yurecheck.judge import thresholds
from yurecheck.report import demo, sample
from yurecheck.report.demo import Seen
from yurecheck.report.result import Values
from yurecheck.synthetic import player
from yurecheck.trace import store
from yurecheck.trace.manifest import Rejected
from yurecheck.trace.store import Trace

NAMES = (
    *(f"univrm-{kind}" for kind in ("sway-0", "sway-1", "sway-2", "stiff", "knob-first", "deform")),
    *(f"univrm-rate-{fps}" for fps in suite.RATES),
    "reference-sway-0",
    "reference-stiff",
)
ORDER = [
    "## 1. 動きを流す",
    "## 2. 最悪のフレームを見る",
    "## 3. 候補の副作用を比べる",
    "## 4. 差分を適用する",
    "## 5. 未知の条件",
    "## 6. 再現",
    "## 比較レポート(軸 A〜E)",
]


def sections(text: str) -> list[str]:
    return re.split(r"^## ", text, flags=re.MULTILINE)


def test_demoは引数なしで同梱の軌跡だけから_決めた順の1枚を出す(capfdbinary: pytest.CaptureFixture[bytes]) -> None:
    assert demo.main([]) == 0
    text = capfdbinary.readouterr().out.decode("utf-8")
    assert [line for line in text.splitlines() if line.startswith("## ")] == ORDER
    _, played, worst, weighed, applied, unseen, again, compared = sections(text)
    assert "エンジンは動かしていない" in played
    assert "91 刻み(1.52 秒、60 fps)" in played
    assert re.search(r"刻み 20\(0\.333 秒、区間 MOVE\)で、体へ 19\.\d mm 食い込む", worst)
    assert "10 刻みごとに測った" in worst
    choices = {line.split(" | ")[0].strip("| "): line.split(" | ")[-1] for line in weighed.splitlines()[4:8]}
    assert [choice.strip(" |") for choice in choices.values()] == ["—", "選ぶ", "外す", ""]
    assert "| stiffness | 0.1 | 1.0 |" in applied
    assert "候補の軌跡とビット一致した" in applied
    assert len([line for line in unseen.splitlines() if "層" not in line and line.startswith("| ")]) == 7
    assert "P07 決定性: 合格" in again
    assert "判定: **回帰なし**" in again
    assert "- 論理の行: 12\n- 新しい実行: 8(再利用 4 行" in compared
    assert "- 実行の完了率: 8/8(100.0%)" in compared
    assert "行なし" not in compared.split("軸 C")[1].split("軸 D")[0]


@pytest.fixture(name="recorded", scope="module")
def written(tmp_path_factory: pytest.TempPathFactory) -> Path:
    directory = tmp_path_factory.mktemp("recorded")
    known = {entry.name: entry for entry in suite.cases()}
    for name in NAMES:
        store.write(
            directory / "run" / "results" / name, player.simulated(known[name].job, player.spring_of(known[name]))
        )
    return directory


def test_demoは結果のフォルダを渡すと_その軌跡から同じ順で出す(
    recorded: Path, capfdbinary: pytest.CaptureFixture[bytes]
) -> None:
    assert demo.main([str(recorded)]) == 0
    text = capfdbinary.readouterr().out.decode("utf-8")
    assert [line for line in text.splitlines() if line.startswith("## ")] == ORDER
    assert "渡されたフォルダの、エンジンが書いた軌跡" in text
    assert "体への食い込みは無い(5 刻みごとに測った)" in text
    assert "| 今の設定 | mesh_body | 体をひねる(60 fps) |" in text
    assert "- 論理の行: 14\n- 新しい実行: 8(再利用 6 行" in text
    assert "Unity × 参照、候補" in text
    assert "fps 120、Unity × UniVRM、元の設定" in text


def loads(text: str) -> dict[str, str]:
    rows = [line.strip("| ").split(" | ") for line in sections(text)[3].splitlines() if line.startswith("| ")]
    place = rows[0].index("負荷 ms")
    return {row[0]: row[place] for row in rows[2:]}


def test_負荷の欄は_timing_jsonのある軌跡だけにCPUのp95を出し_無ければ棒のまま(
    recorded: Path, tmp_path: Path, capfdbinary: pytest.CaptureFixture[bytes]
) -> None:
    assert demo.main([str(recorded)]) == 0
    before = capfdbinary.readouterr().out.decode("utf-8")
    assert set(loads(before).values()) == {"—"}
    shutil.copytree(recorded, tmp_path / "timed")
    steps = ",".join(str(value) for value in range(100, -1, -1))
    (tmp_path / "timed" / "run" / "results" / "univrm-sway-0" / timing.FILE).write_text(
        f'{{"gpu_ms":null,"schema":"{timing.SCHEMA_ID}","step_ms":[{steps}]}}', encoding="utf-8"
    )
    assert demo.main([str(tmp_path / "timed")]) == 0
    after = capfdbinary.readouterr().out.decode("utf-8")
    assert loads(after) == {"今の設定": "95", "候補1 剛性と抗力を上げる": "—"}
    compared = sections(after)[-1]
    assert "負荷 ms" in compared
    assert "| 95 |" in compared
    assert "| 95 |" not in sections(before)[-1]


@pytest.mark.parametrize("data", [b"{", b"\xff", b'{"gpu_ms":null,"schema":"yurecheck.timing/1.0.0","step_ms":[]}'])
def test_壊れたtiming_jsonは_棒にせず_直し方を添えて拒む(
    recorded: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str], data: bytes
) -> None:
    shutil.copytree(recorded, tmp_path / "broken")
    home = tmp_path / "broken" / "run" / "results" / "univrm-sway-0"
    (home / timing.FILE).write_bytes(data)
    with pytest.raises(Rejected, match=r"直し方: "):
        sample.load_ms(home)
    assert demo.main([str(tmp_path / "broken")]) == 1
    written = capsys.readouterr()
    assert written.out == ""
    assert "。直し方: " in written.err


def test_demoは結果の無いフォルダに直し方を返す(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert demo.main([str(tmp_path)]) == 1
    assert "run/results が無い" in (error := capsys.readouterr().err)
    assert "。直し方: " in error


def test_使い方はhelpに出る(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr("sys.argv", ["demo", "--help"])
    with pytest.raises(SystemExit) as stopped:
        runpy.run_path(str(Path(demo.__file__)), run_name="__main__")
    assert stopped.value.code == 0
    assert "結果のフォルダ" in capsys.readouterr().out


def test_計測の成立しない軌跡のdemoは_値を出さずに理由を返す(tmp_path: Path) -> None:
    lines = thresholds.load()
    scenario = sample.synthetic(tmp_path, lines)
    scenario.read(scenario.current.case.name)
    broken = tmp_path / scenario.current.case.name
    (broken / "bones" / "pos.npy").unlink()

    def read(name: str) -> Trace:
        return store.read(tmp_path / name)

    fresh = replace(scenario, read=read)
    seen = demo.seen(scenario.current, fresh, lines)
    assert seen.found.result.values == Values()
    with pytest.raises(Rejected, match=r"今の設定の軌跡を測れない: .*array-missing.*直し方: "):
        demo.established(seen)


def test_揺れの棒は一番高い所を最も長くし_動かない軌跡でも落ちない() -> None:
    assert demo.bars([0.0, 0.5, 1.0]) == "▁▅█"
    assert demo.bars([0.0, 0.0]) == "▁▁"
    assert demo.bars([0.0] * 60 + [1.0]) == "▁" * 30 + "█"


def test_候補は層1に合格し揺れの残るものから_貫通_収まり_ばたつきの順に選ぶ(tmp_path: Path) -> None:
    lines = thresholds.load()
    scenario = sample.synthetic(tmp_path, lines)
    base = demo.seen(scenario.current, replace(scenario, every=90), lines)

    def with_values(values: Values) -> Seen:
        return replace(base, found=replace(base.found, result=replace(base.found.result, values=values)))

    current = with_values(Values(0.02, 0.1, 0.004, 0.1))
    stiff = with_values(Values(0.0, 0.0, 0.0, 0.049, settling_s=0.1))
    deep = with_values(Values(0.01, 0.0, 0.0, 0.1, settling_s=0.1))
    restless = with_values(Values(0.0, 0.0, 0.001, 0.1, unsettled=True))
    good = with_values(Values(0.0, 0.0, 0.002, 0.05, settling_s=0.1))
    rough = with_values(Values(0.0, 0.0, 0.003, 0.1, settling_s=0.1))
    assert demo.picked([stiff, deep, restless, rough, good], current) is good
    assert demo.picked([stiff, deep, restless], current) is restless
    with pytest.raises(Rejected, match=r"条件を満たす候補が無い。直し方: "):
        demo.picked([stiff], current)
