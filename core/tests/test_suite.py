import hashlib
import math
from collections.abc import Mapping, Sequence
from dataclasses import replace
from pathlib import Path

import pytest
from yurecheck.assets import skeleton
from yurecheck.assets.skeleton import Affine
from yurecheck.engine import job, suite
from yurecheck.engine.job import Job, Tool
from yurecheck.engine.suite import Case
from yurecheck.ext import arrays
from yurecheck.ext.jsonvalue import Json
from yurecheck.judge import receiver, thresholds
from yurecheck.ruler import bone, rot
from yurecheck.ruler.bone import Chain, Rigid
from yurecheck.synthetic import header, humanoid, scene
from yurecheck.trace import store, summary
from yurecheck.trace.canonical import Vector
from yurecheck.trace.manifest import Rejected
from yurecheck.trace.store import Recording
from yurecheck.trace.verdict import Judgment, Outcome

PARENTS = [found.parent for found in humanoid.BONES]
HEAD = humanoid.BONES[humanoid.CHAIN[0]].parent


def affine(pose: Rigid) -> Affine:
    axes: tuple[Vector, ...] = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
    columns = [rot.rotate(pose.rotation, axis) for axis in axes]
    return tuple((*(column[row] for column in columns), pose.position[row]) for row in range(3))


def world(found: Sequence[Rigid]) -> list[Rigid]:
    placed: list[Rigid] = []
    for parent, own in zip(PARENTS, found, strict=True):
        above = placed[parent] if parent >= 0 else bone.WORLD
        placed.append(Rigid(bone.to_world(above, own.position), rot.multiply(above.rotation, own.rotation)))
    return placed


def simulated(found: Job, spring: suite.Spring) -> Recording:
    chain = Chain(tuple(entry.joint for entry in suite.chain(spring)))
    poses = [Rigid(suite.offset(index), rot.IDENTITY) for index in range(len(PARENTS))]
    tails: bone.Tails | None = None
    primary: list[list[Affine]] = []
    final: list[list[Affine]] = []
    shown: list[list[Rigid]] = []
    ticks: list[dict[str, Json]] = []
    fps = found.dt_den
    for index, tick in enumerate(found.ticks):
        for place, pose in tick.poses.items():
            poses[place] = pose
        primary.append([affine(pose) for pose in poses])
        if found.tool is not Tool.OFF:
            head = world(poses)[HEAD]
            if tails is None or tick.reset:
                tails = bone.start(chain, head, bone.WORLD)
            tails, moved = bone.step(chain, tails, head, bone.WORLD, (), 1.0 / fps)
            for place, turn in zip(humanoid.CHAIN, moved.rotations, strict=True):
                poses[place] = Rigid(suite.offset(place), turn)
        final.append([affine(pose) for pose in poses])
        shown.append(world(poses))
        ticks.append({**scene.tick_row(index, fps, primary[-1], tick.teleport), "reset": tick.reset or index == 0})
    loaded = {
        "dt": arrays.of([1.0 / fps] * len(ticks), "<f8"),
        "frame_tags": arrays.of([0.0] * len(ticks), "|u1"),
        "bones/primary": arrays.of([scene.nested(found_) for found_ in primary], "<f8"),
        "bones/final": arrays.of([scene.nested(found_) for found_ in final], "<f8"),
        "bones/pos": arrays.of([[list(pose.position) for pose in row] for row in shown], "<f4"),
        "bones/rot": arrays.of([[list(pose.rotation) for pose in row] for row in shown], "<f4"),
    }
    whole = header.header("unity", len(ticks), fps)
    sections: dict[str, Json] = {"schema": "yurecheck.trace/1.0.0"}
    for name, members in found.sections.items():
        given = whole[name]
        assert isinstance(given, Mapping)
        sections[name] = {**members, **{key: given[key] for key in suite.RECEIVED.get(name, ())}}
    return Recording(sections, loaded, ticks, [], summary.count(loaded, ticks))


def spring_of(entry: Case) -> suite.Spring:
    if entry.name.endswith(("still", "struck")):
        return suite.STILL
    return suite.HANGING if entry.name.endswith("hang") else suite.SWAYING


@pytest.fixture(scope="module")
def ran(tmp_path_factory: pytest.TempPathFactory) -> Path:
    directory = tmp_path_factory.mktemp("suite")
    suite.write(directory, suite.cases())
    for entry in suite.cases():
        store.write(directory / "results" / entry.name, simulated(entry.job, spring_of(entry)))
    return directory


def test_物差しで流した仕事は約束の試験に全部合格する_正しい受け口を落とさない(ran: Path) -> None:
    judged = suite.judge(ran, suite.cases(), thresholds.load())
    assert [(entry.name, entry.outcome) for entry in judged if entry.outcome is not Outcome.PASS] == []
    names = ["P01 向き", "P02 単位", "P11 剛体追従"]
    for tool in ("reference", "univrm"):
        names += [f"{tool}: P03 刻み(道具に渡した値)"] * 4
        names += [f"{tool}: {name}" for name in ("P04 静止", "P05 重力", "P06 リセット", "P07 決定性")]
        names.append(f"{tool}: P13 遅れ(揺れの鎖)")
    assert [entry.name for entry in judged] == names
    assert suite.report(judged).endswith("\n\n合格 21 / 21\n")


def test_仕事と素材は受け口が読む場所に書く_素材の名前は中身のhash(ran: Path) -> None:
    names = {entry.name for entry in suite.cases()}
    assert {path.stem for path in (ran / "jobs").iterdir()} == names
    assert len(names) == 22
    for path in (ran / "assets").iterdir():
        assert hashlib.sha256(path.read_bytes()).hexdigest() == path.stem
    loaded = next(entry for entry in suite.cases() if entry.name == "loaded")
    assert (ran / "jobs" / "loaded.job").read_text(encoding="utf-8") == job.text(loaded.job)
    assert all(not tick.poses for tick in loaded.job.ticks)


def test_反復は同じ実行のIDで試行の番号だけが違い設定が違えばIDも違う() -> None:
    found = {entry.name: entry.job.sections for entry in suite.cases()}
    repeats = [found[f"univrm-sway-{index}"] for index in range(3)]
    assert len({str(sections["run"]["run_id"]) for sections in repeats}) == 1
    assert [sections["run"]["attempt_id"] for sections in repeats] == ["0001", "0002", "0003"]
    assert [sections["repeat"]["index"] for sections in repeats] == [0, 1, 2]
    assert len({str(sections["run"]["run_id"]) for sections in found.values()}) == 22 - 2 * 2


def test_実行のIDは実行と反復の欄を除いた仕事のhash_反復だけの違いで別の実行にしない() -> None:
    for entry in suite.cases():
        kept = {name: members for name, members in entry.job.sections.items() if name not in ("run", "repeat")}
        text = job.text(replace(entry.job, sections=kept))
        assert entry.job.sections["run"]["run_id"] == hashlib.sha256(text.encode("utf-8")).hexdigest()


def test_重力の判定は鎖の根元から先端までを見る_途中の骨だけで真下と言わない(ran: Path, tmp_path: Path) -> None:
    for path in (ran / "results").iterdir():
        if path.name != "reference-hang":
            (tmp_path / "results").mkdir(exist_ok=True)
            (tmp_path / "results" / path.name).symlink_to(path)
    hang = next(entry for entry in suite.cases() if entry.name == "reference-hang")
    recording = simulated(hang.job, suite.HANGING)
    points = recording.arrays["bones/pos"].copy()
    points[-1, humanoid.CHAIN[0], 2] += 0.1
    loaded = {**recording.arrays, "bones/pos": points}
    bent = Recording(recording.header, loaded, recording.ticks, [], summary.count(loaded, recording.ticks))
    store.write(tmp_path / "results" / "reference-hang", bent)
    judged = {entry.name: entry.outcome for entry in suite.judge(tmp_path, suite.cases(), thresholds.load())}
    assert judged["reference: P05 重力"] is Outcome.FAIL
    assert judged["univrm: P05 重力"] is Outcome.PASS


def test_受け口が埋める欄は仕事に書かない() -> None:
    for entry in suite.cases():
        for name, keys in suite.RECEIVED.items():
            assert set(keys).isdisjoint(entry.job.sections[name])


def test_別の仕事の軌跡は今の結果として判定しない(ran: Path, tmp_path: Path) -> None:
    (tmp_path / "results").mkdir()
    (tmp_path / "results" / "loaded").symlink_to(ran / "results" / "off-sway")
    with pytest.raises(Rejected, match="loaded の軌跡が、今の仕事の結果でない"):
        suite.judge(tmp_path, suite.cases(), thresholds.load())


def test_入口は仕事を書き結果を判定し足りなければ失敗で終わる(
    ran: Path, tmp_path: Path, capfdbinary: pytest.CaptureFixture[bytes]
) -> None:
    assert suite.main(["write", str(tmp_path)]) == 0
    assert len(list((tmp_path / "jobs").iterdir())) == 22
    assert suite.main(["judge", str(tmp_path)]) == 1
    assert "目録を読めない" in capfdbinary.readouterr().err.decode("utf-8")
    assert suite.main(["judge", str(ran)]) == 0
    assert "合格 21 / 21" in capfdbinary.readouterr().out.decode("utf-8")
    assert suite.main(["other", str(ran)]) == 2
    assert suite.main(["judge"]) == 2
    usage = "使い方: python -m yurecheck.engine.suite write|judge <フォルダ>\n"
    assert capfdbinary.readouterr().err.decode("utf-8") == usage * 2


def test_揺れない鎖は瞬間移動への反応を合格にしない_動かした腰を反応と数えない(tmp_path: Path) -> None:
    struck = next(entry for entry in suite.cases() if entry.name == "reference-struck")
    recording = simulated(struck.job, suite.STILL)
    frozen = recording.arrays["bones/primary"]
    loaded = {**recording.arrays, "bones/final": frozen}
    header_ = recording.header
    store.write(tmp_path, Recording(header_, loaded, recording.ticks, [], summary.count(loaded, recording.ticks)))
    found = receiver.reaction(store.read(tmp_path), humanoid.CHAIN, thresholds.load())
    assert found == Judgment(
        "P13 遅れ(揺れの鎖)",
        Outcome.FAIL,
        "瞬間移動の後も鎖が動かない。直し方: 道具が刻みを受け取り、骨に書き戻しているかを確かめる",
    )


def test_鎖の反応が目録の遅れと違うか瞬間移動の前から動いていれば合格にしない(tmp_path: Path) -> None:
    struck = next(entry for entry in suite.cases() if entry.name == "reference-struck")
    recording = simulated(struck.job, suite.STILL)
    lines = thresholds.load()
    late = {**recording.header, "tool": {**struck.job.sections["tool"], **late_tool(recording)}}
    store.write(tmp_path / "late", Recording(late, recording.arrays, recording.ticks, [], recording.summary))
    found = receiver.reaction(store.read(tmp_path / "late"), humanoid.CHAIN, lines)
    assert found.outcome is Outcome.FAIL
    assert found.detail.startswith("鎖の反応は 0 刻み後に出たが、目録の output_delay_ticks は 1。")
    moved = recording.arrays["bones/final"].copy()
    moved[2, humanoid.CHAIN[1], 0, 3] += 1e-3
    loaded = {**recording.arrays, "bones/final": moved}
    early = Recording(recording.header, loaded, recording.ticks, [], summary.count(loaded, recording.ticks))
    store.write(tmp_path / "early", early)
    assert "前から鎖が動いている" in receiver.reaction(store.read(tmp_path / "early"), humanoid.CHAIN, lines).detail
    off = next(entry for entry in suite.cases() if entry.name == "off-sway")
    store.write(tmp_path / "off", simulated(off.job, suite.SWAYING))
    switched = receiver.reaction(store.read(tmp_path / "off"), humanoid.CHAIN, lines)
    assert switched.outcome is Outcome.NOT_APPLICABLE
    sway = next(entry for entry in suite.cases() if entry.name == "reference-sway-0")
    store.write(tmp_path / "sway", simulated(sway.job, suite.SWAYING))
    assert "瞬間移動の刻みが []" in receiver.reaction(store.read(tmp_path / "sway"), humanoid.CHAIN, lines).detail


def late_tool(recording: Recording) -> dict[str, Json]:
    tool = recording.header["tool"]
    assert isinstance(tool, Mapping)
    return {**tool, "output_delay_ticks": 1}


def test_揺れの仕事の姿勢は単位の四元数で1mほどの範囲を動く() -> None:
    for frame in range(suite.FRAMES):
        hips = suite.swaying(frame)[0]
        assert math.hypot(*hips.rotation) == pytest.approx(1.0)
        assert math.dist(hips.position, skeleton.rest_positions(humanoid.SKELETON)[0]) < 1.0


def test_揺れの波は正弦に近く四則だけで作る_OSの三角関数の丸めの違いで仕事の番号を変えない(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    wanted = [found.job.sections["run"]["run_id"] for found in suite.cases()]

    def refused(value: float) -> float:
        raise AssertionError(value)

    monkeypatch.setattr("math.sin", refused)
    monkeypatch.setattr("math.cos", refused)
    assert [found.job.sections["run"]["run_id"] for found in suite.cases()] == wanted
    assert [suite.wave(turns) for turns in (0.0, 0.125, 0.25, 0.5, 0.75, 0.875, 1.0, 1.25)] == [
        0.0,
        0.75,
        1.0,
        0.0,
        -1.0,
        -0.75,
        0.0,
        1.0,
    ]
