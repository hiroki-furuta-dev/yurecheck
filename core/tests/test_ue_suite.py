import hashlib
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from yurecheck.engine import job, suite, ue_suite
from yurecheck.engine.job import Tool
from yurecheck.engine.suite import Case
from yurecheck.ext import arrays, jsonvalue
from yurecheck.ext.arrays import Values
from yurecheck.judge import thresholds
from yurecheck.synthetic import header, player
from yurecheck.trace import store, summary
from yurecheck.trace.manifest import Rejected
from yurecheck.trace.store import Recording, Trace
from yurecheck.trace.verdict import Finding, Outcome

LINES = thresholds.load()
PICKED = ("off-sway", "reference-sway-0", "reference-struck")
OURS = {entry.name: entry for entry in suite.cases()}
THEIRS = {entry.name: entry for entry in ue_suite.jobs()}


def flowed(directory: Path, entry: Case, render: str = "none") -> None:
    found = player.simulated(entry.job, player.spring_of(entry))
    engine = {**jsonvalue.member(found.header, "engine"), "render": render}
    store.write(directory / "results" / entry.name, replace(found, header={**found.header, "engine": engine}))


@pytest.fixture(scope="module")
def ran(tmp_path_factory: pytest.TempPathFactory) -> Path:
    directory = tmp_path_factory.mktemp("engines")
    for entry in ue_suite.shared():
        flowed(directory / "unity" / "run", entry)
    for batch in ue_suite.prepare(directory / "unreal"):
        for entry in batch.cases:
            flowed(directory / "unreal" / batch.name, entry, batch.render)
    return directory


def traces(directory: Path) -> dict[str, Trace]:
    return {name: store.read(directory / "run" / "results" / name) for name in PICKED}


def test_仕事は道具なしと参照の道具だけで_Unityの同じ名前の仕事と動きも素材も同じ() -> None:
    assert len(THEIRS) == 16
    assert {entry.job.tool for entry in THEIRS.values()} == {Tool.OFF, Tool.REFERENCE}
    assert set(THEIRS) - set(OURS) == {"reference-deform"}
    assert THEIRS["reference-deform"].job.sections["repeat"]["index"] == 0
    assert [mesh.kind for mesh in THEIRS["reference-deform"].job.meshes] == ["body", "spring"]
    for name in set(THEIRS) & set(OURS):
        ours, theirs = OURS[name], THEIRS[name]
        assert replace(theirs.job, sections=ours.job.sections) == ours.job
        assert theirs.asset == ours.asset
        assert theirs.job.sections["run"]["run_id"] != ours.job.sections["run"]["run_id"]


def test_仕事の節はUEの名前と座標を書き_受け口が埋める欄と実行のIDの決まりを守る() -> None:
    for entry in THEIRS.values():
        sections = entry.job.sections
        assert sections["engine"] == {"name": "unreal", "build": "game"}
        assert sections["receiver"] == {"name": "yurecheck-unreal"}
        assert sections["coordinates"]["engine_to_canonical"] == header.ENGINE_TO_CANONICAL["unreal"]
        assert sections["run"]["run_id"] == suite.run_id(entry.job)
        for name, keys in suite.RECEIVED.items():
            assert set(keys).isdisjoint(sections[name])
    repeats = [THEIRS[f"reference-sway-{index}"].job.sections for index in range(3)]
    assert len({str(sections["run"]["run_id"]) for sections in repeats}) == 1
    assert [sections["repeat"]["index"] for sections in repeats] == [0, 1, 2]


def test_書いた仕事は決まった版と行の形で_読み手の欄の数に合う(ran: Path) -> None:
    folders = sorted(path.name for path in (ran / "unreal").iterdir())
    assert folders == ["offscreen", "reversed", "run", "window"]
    assert [len(list((ran / "unreal" / name / "jobs").iterdir())) for name in folders] == [3, 3, 16, 3]
    sizes = {"asset": 3, "tool": 2, "dt": 3, "bone": 3, "joint": 16, "knob": 16, "pose": 9, "mesh": 3, "section": 2}
    for name, entry in THEIRS.items():
        text = (ran / "unreal" / "run" / "jobs" / f"{name}.job").read_text(encoding="utf-8")
        assert text == job.text(entry.job)
        assert text.endswith("\n")
        rows = [row.split(" ") for row in text.splitlines()]
        assert rows[0] == ["yurecheck.job/1.1.0"]
        found = [row for row in rows if row[0] in sizes]
        assert {row[0] for row in found} >= {"asset", "tool", "dt", "bone", "section"}
        assert [row for row in found if len(row) != sizes[row[0]]] == []
        assert sum(row[0] == "tick" for row in rows) == len(entry.job.ticks)
        assert (ran / "unreal" / "run" / "assets" / entry.job.asset_file).read_bytes() == entry.asset


def test_約束の試験は物差しで流した仕事に全部合格し_描画の印が違えば落ちる(ran: Path, tmp_path: Path) -> None:
    judged = ue_suite.judge(ran / "unreal", LINES)
    assert [(entry.name, entry.detail) for entry in judged if entry.outcome is not Outcome.PASS] == []
    assert len(judged) == 19
    assert {entry.name.removeprefix("reference: ").split(" ")[0] for entry in judged} == {
        f"P{number:02d}" for number in range(1, 14)
    }
    for name in ("run", "reversed", "offscreen", "window"):
        (tmp_path / name).symlink_to(ran / "unreal" / name)
    (tmp_path / "offscreen").unlink()
    for entry in ue_suite.batches()[2].cases:
        flowed(tmp_path / "offscreen", entry)
    failed = [entry.name for entry in ue_suite.judge(tmp_path, LINES) if entry.outcome is not Outcome.PASS]
    assert failed == ["P09 描画(画面なしの描画)"]


def test_同じ動きの両エンジンの軌跡はE0もE1も合格し_差が0の表になる(ran: Path) -> None:
    found = ue_suite.compare_engines(traces(ran / "unity"), traces(ran / "unreal"), LINES)
    assert found.passed
    assert found.report == (
        "| 組 | E0 入力 | 位置の差(mm) | 向きの差(度) | E1 参照 | 位置の差(mm) | 向きの差(度) |\n"
        "|---|---|---|---|---|---|---|\n"
        "| off-sway | 合格 | 0 | 0 | 適用外 | — | — |\n"
        "| reference-sway-0 | 合格 | 0 | 0 | 合格 | 0 | 0 |\n"
        "| reference-struck | 合格 | 0 | 0 | 合格 | 0 | 0 |\n"
        "| 全体の最大 | 合格 3 / 3 | 0 | 0 | 合格 2 / 2 | 0 | 0 |\n"
        "\n"
        "- off-sway: E1 参照の一致: 適用外。両側とも道具を切った実行\n"
        "\n"
        "両エンジンの比較: 合格\n"
    )


def slid(values: Values) -> Values:
    found = values.astype(np.float64)
    found[4, 3, ..., 1, 3] += 2e-4
    return found


def raised(values: Values) -> Values:
    found = values.astype(np.float32)
    found[4, 3, 1] += np.float32(2e-4)
    return found


def spun(values: Values) -> Values:
    found = values.astype(np.float64)
    angle = math.radians(0.1)
    turn = np.array(
        [[math.cos(angle), -math.sin(angle), 0.0], [math.sin(angle), math.cos(angle), 0.0], [0.0, 0.0, 1.0]]
    )
    found[4, 3, :, :3] = np.sum(turn[:, :, None] * found[4, 3, None, :, :3], axis=1)
    return found


def twisted(values: Values) -> Values:
    found = values.astype(np.float32)
    x, y, z, w = arrays.numbers(arrays.frame(arrays.frame(found, 4), 3))
    half = math.radians(0.1) / 2.0
    c, s = math.cos(half), math.sin(half)
    found[4, 3] = [c * x - s * y, c * y + s * x, c * z + s * w, c * w - s * z]
    return found


def changed(directory: Path, entry: Case, array: str, change: Callable[[Values], Values]) -> Trace:
    found = player.simulated(entry.job, player.spring_of(entry))
    loaded: Mapping[str, Values] = {**found.arrays, array: change(found.arrays[array])}
    store.write(directory, Recording(found.header, loaded, found.ticks, [], summary.count(loaded, found.ticks)))
    return store.read(directory)


@pytest.mark.parametrize(
    ("array", "change", "side", "row"),
    [
        ("bones/primary", slid, "E0 入力の一致", "| 全体の最大 | 合格 2 / 3 | 0.2 | 0 | 合格 2 / 2 | 0 | 0 |"),
        ("bones/primary", spun, "E0 入力の一致", "| 全体の最大 | 合格 2 / 3 | 0 | 0.1 | 合格 2 / 2 | 0 | 0 |"),
        ("bones/pos", raised, "E1 参照の一致", "| 全体の最大 | 合格 3 / 3 | 0 | 0 | 合格 1 / 2 | 0.2 | 0 |"),
        ("bones/rot", twisted, "E1 参照の一致", "| 全体の最大 | 合格 3 / 3 | 0 | 0 | 合格 1 / 2 | 0 | 0.1 |"),
    ],
)
def test_片側の位置か向きがわずかにずれた組だけが_当てはまる判定で落ちる(
    ran: Path, tmp_path: Path, array: str, change: Callable[[Values], Values], side: str, row: str
) -> None:
    name = "reference-sway-0"
    unreal = {**traces(ran / "unreal"), name: changed(tmp_path, THEIRS[name], array, change)}
    found = ue_suite.compare_engines(traces(ran / "unity"), unreal, LINES)
    assert not found.passed
    assert row in found.report.splitlines()
    reasons = [line for line in found.report.splitlines() if ": 不合格。" in line]
    assert len(reasons) == 1
    assert reasons[0].startswith(f"- {name}: {side}: 不合格。フレーム 4 で")
    assert found.report.endswith("両エンジンの比較: 合格でない\n")


def test_計測不成立の組は差を出さず_全体を合格にしない(ran: Path) -> None:
    unreal = traces(ran / "unreal")
    unreal["off-sway"] = replace(unreal["off-sway"], findings=(Finding("tick-gap", "tick.jsonl", "抜け"),))
    found = ue_suite.compare_engines(traces(ran / "unity"), unreal, LINES)
    assert not found.passed
    assert "| off-sway | 未観測 | — | — | 適用外 | — | — |" in found.report
    assert "| 全体の最大 | 合格 2 / 3 | 0 | 0 | 合格 2 / 2 | 0 | 0 |" in found.report


def test_片側だけ道具を切った組は_E1を適用外にせず未観測にする(ran: Path) -> None:
    unity, unreal = traces(ran / "unity"), traces(ran / "unreal")
    name = "reference-sway-0"
    off = replace(unreal[name].manifest, tool_enabled=False, reference_library_sha256=None)
    unreal[name] = replace(unreal[name], manifest=off)
    for first in (unity, {**unity, name: replace(unity[name], manifest=replace(off, engine_name="unity"))}):
        found = ue_suite.compare_engines(first, unreal, LINES)
        wanted = "未観測" if first is unity else "適用外"
        assert f"| {name} | 合格 | 0 | 0 | {wanted} | — | — |" in found.report


def test_参照の道具の組が1つも無い比較は合格にしない(ran: Path) -> None:
    unity, unreal = ({"off-sway": traces(ran / side)["off-sway"]} for side in ("unity", "unreal"))
    found = ue_suite.compare_engines(unity, unreal, LINES)
    assert not found.passed
    assert "| 全体の最大 | 合格 1 / 1 | 0 | 0 | 合格 0 / 0 | — | — |" in found.report


def test_対にならない軌跡と側の取り違えは比べずに断る(ran: Path) -> None:
    unity, unreal = traces(ran / "unity"), traces(ran / "unreal")
    fewer = {name: trace for name, trace in unreal.items() if name != "off-sway"}
    with pytest.raises(Rejected, match=r"片側だけの実行: off-sway"):
        ue_suite.compare_engines(unity, fewer, LINES)
    with pytest.raises(Rejected, match="軌跡が1本も無い"):
        ue_suite.compare_engines({}, {}, LINES)
    with pytest.raises(Rejected, match="unity の側の off-sway が、unreal の軌跡"):
        ue_suite.compare_engines(unreal, unity, LINES)
    with pytest.raises(Rejected, match="unreal の側の off-sway が、unity の軌跡"):
        ue_suite.compare_engines(unity, unity, LINES)


def test_入口は仕事を書き_判定と比較の合否を終了コードで返す(
    ran: Path, tmp_path: Path, capfdbinary: pytest.CaptureFixture[bytes]
) -> None:
    assert ue_suite.main(["write", str(tmp_path)]) == 0
    assert len(list((tmp_path / "run" / "jobs").iterdir())) == 16
    assert ue_suite.main(["judge", str(tmp_path)]) == 1
    assert "目録を読めない" in capfdbinary.readouterr().err.decode("utf-8")
    assert ue_suite.main(["judge", str(ran / "unreal")]) == 0
    assert "合格 19 / 19" in capfdbinary.readouterr().out.decode("utf-8")
    assert ue_suite.main(["compare", str(ran / "unity"), str(ran / "unreal")]) == 0
    assert "| 全体の最大 | 合格 15 / 15 | 0 | 0 | 合格 13 / 13 | 0 | 0 |" in capfdbinary.readouterr().out.decode(
        "utf-8"
    )
    assert ue_suite.main(["compare", str(ran / "unreal"), str(ran / "unity")]) == 1
    assert "今の仕事の結果でない" in capfdbinary.readouterr().err.decode("utf-8")
    assert ue_suite.main(["compare", str(ran)]) == 2
    assert capfdbinary.readouterr().err.decode("utf-8") == ue_suite.USAGE


def test_比較が合格でなければ_表を出して1で終わる(
    ran: Path, tmp_path: Path, capfdbinary: pytest.CaptureFixture[bytes]
) -> None:
    name = "reference-sway-0"
    results = tmp_path / "run" / "results"
    results.mkdir(parents=True)
    for path in (ran / "unreal" / "run" / "results").iterdir():
        if path.name != name:
            (results / path.name).symlink_to(path)
    changed(results / name, THEIRS[name], "bones/primary", slid)
    assert ue_suite.main(["compare", str(ran / "unity"), str(tmp_path)]) == 1
    assert capfdbinary.readouterr().out.decode("utf-8").endswith("両エンジンの比較: 合格でない\n")


def digest(entries: Sequence[Case]) -> str:
    rows = [f"{entry.name}\n{job.text(entry.job)}" for entry in entries]
    return hashlib.sha256("".join(rows).encode("utf-8")).hexdigest()


@pytest.mark.parametrize(("tool", "hang"), [(Tool.ANIM_DYNAMICS, 1200), (Tool.KAWAII, 180)])
def test_UEの道具の一式を書いて判定でき_同梱の結果を作った仕事は1バイトも変わらない(
    tmp_path: Path, tool: Tool, hang: int, capfdbinary: pytest.CaptureFixture[bytes]
) -> None:
    found = ue_suite.tool_jobs(tool)
    assert [entry.name for entry in found] == [entry.name for entry in suite.sprung(tool)]
    assert [entry.job.chain for entry in found] == [suite.chain(player.spring_of(entry)) for entry in found]
    (hung,) = [entry.job for entry in found if entry.name == f"{tool}-hang"]
    assert (len(hung.ticks), hung.sections["tick"]["frames"]) == (hang, hang)
    for entry in found:
        assert entry.job.sections["engine"] == {"name": "unreal", "build": "game"}
        assert entry.job.sections["tool"]["cross_engine_comparable"] is False
        assert entry.job.sections["run"]["run_id"] == suite.run_id(entry.job)
    assert ue_suite.main(["write", str(tmp_path), str(tool)]) == 0
    assert {path.stem for path in (tmp_path / "jobs").iterdir()} == {entry.name for entry in found}
    for entry in found:
        flowed(tmp_path, entry)
    assert ue_suite.main(["judge", str(tmp_path), str(tool)]) == 0
    assert capfdbinary.readouterr().out.decode("utf-8").endswith("合格 11 / 11\n")
    (tmp_path / "results" / f"{tool}-hang" / "manifest.json").unlink()
    assert ue_suite.main(["judge", str(tmp_path), str(tool)]) == 1
    assert ue_suite.main(["write", str(tmp_path / "bad"), "univrm"]) == 1
    assert "道具 univrm は unreal で動かない" in capfdbinary.readouterr().err.decode("utf-8")
    assert digest(suite.cases()) == "6ff7b4fd7b7783c8fdafd11a87f49451f780e81d98a32f4f6dcafd442d50119d"
    assert digest(ue_suite.jobs()) == "1e148e87dcbfcb6c81b71da366bfac01b8359c376555085893b56410fc5099cb"
    assert (
        digest([entry for batch in ue_suite.batches() for entry in batch.cases])
        == "70fcf3195e2a847a50d40e74dc5c96ccc7e8fd267153e7c2bd8b8bfbf1a52b0b"
    )
