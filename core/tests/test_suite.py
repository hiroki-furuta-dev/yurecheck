import hashlib
import math
from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path

import pytest
from yurecheck.assets import skeleton
from yurecheck.engine import dispatch, job, suite
from yurecheck.engine.job import Tool
from yurecheck.ext.jsonvalue import Json
from yurecheck.judge import receiver, thresholds
from yurecheck.synthetic import humanoid, player
from yurecheck.trace import store, summary
from yurecheck.trace.manifest import Rejected
from yurecheck.trace.store import Recording, Trace
from yurecheck.trace.verdict import Judgment, Outcome


@pytest.fixture(scope="module")
def ran(tmp_path_factory: pytest.TempPathFactory) -> Path:
    directory = tmp_path_factory.mktemp("suite")
    suite.write(directory, suite.cases())
    for entry in suite.cases():
        store.write(directory / "results" / entry.name, player.simulated(entry.job, player.spring_of(entry)))
    return directory


def test_物差しで流した仕事は約束の試験に全部合格する_正しい受け口を落とさない(ran: Path) -> None:
    judged = suite.judge(ran, suite.cases(), thresholds.load())
    assert [(entry.name, entry.outcome) for entry in judged if entry.outcome is not Outcome.PASS] == []
    names = ["P01 向き", "P02 単位", "P11 剛体追従"]
    for tool in ("reference", "univrm"):
        names += [f"{tool}: P03 刻み(道具に渡した値)"] * 4
        names += [f"{tool}: {name}" for name in ("P04 静止", "P05 重力", "P06 リセット", "P07 決定性")]
        names += [f"{tool}: {name}" for name in ("P13 遅れ(揺れの鎖)", "P10 つまみの適用値", "P10 つまみの反映の時点")]
    names += ["P12 変形(mesh_body)", "P12 変形(mesh_spring)"]
    assert [entry.name for entry in judged] == names
    assert suite.report(judged).endswith("\n\n合格 27 / 27\n")


def test_仕事と素材は受け口が読む場所に書く_素材の名前は中身のhash(ran: Path) -> None:
    names = {entry.name for entry in suite.cases()}
    assert {path.stem for path in (ran / "jobs").iterdir()} == names
    assert len(names) == 29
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
    assert len({str(sections["run"]["run_id"]) for sections in found.values()}) == 29 - 2 * 2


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
    recording = player.simulated(hang.job, suite.HANGING)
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
    assert len(list((tmp_path / "jobs").iterdir())) == 29
    assert suite.main(["judge", str(tmp_path)]) == 1
    assert "目録を読めない" in capfdbinary.readouterr().err.decode("utf-8")
    assert suite.main(["judge", str(ran)]) == 0
    assert "合格 27 / 27" in capfdbinary.readouterr().out.decode("utf-8")
    assert suite.main(["other", str(ran)]) == 2
    assert suite.main(["judge"]) == 2
    usage = "使い方: python -m yurecheck.engine.suite write|judge <フォルダ> [道具]\n"
    assert capfdbinary.readouterr().err.decode("utf-8") == usage * 2


def test_揺れない鎖は瞬間移動への反応を合格にしない_動かした腰を反応と数えない(tmp_path: Path) -> None:
    struck = next(entry for entry in suite.cases() if entry.name == "reference-struck")
    recording = player.simulated(struck.job, suite.STILL)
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
    recording = player.simulated(struck.job, suite.STILL)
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
    store.write(tmp_path / "off", player.simulated(off.job, suite.SWAYING))
    switched = receiver.reaction(store.read(tmp_path / "off"), humanoid.CHAIN, lines)
    assert switched.outcome is Outcome.NOT_APPLICABLE
    sway = next(entry for entry in suite.cases() if entry.name == "reference-sway-0")
    store.write(tmp_path / "sway", player.simulated(sway.job, suite.SWAYING))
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


@pytest.mark.parametrize(
    ("frame", "applied", "timely"),
    [
        (None, "フレーム 0 から違う", "最後まで出ない"),
        (1, "フレーム 0 から違う", "フレーム 1 から出た"),
    ],
)
def test_つまみが捨てられるか遅れて入れば合格にしない(
    ran: Path, tmp_path: Path, frame: int | None, applied: str, timely: str
) -> None:
    known = {entry.name: entry for entry in suite.cases()}

    def traced(name: str) -> Trace:
        return store.read(ran / "results" / name)

    ticks = [
        replace(tick, knobs=suite.knobs(suite.STIFF) if index == frame else {})
        for index, tick in enumerate(known["univrm-knob-first"].job.ticks)
    ]
    late = player.simulated(replace(known["univrm-knob-first"].job, ticks=ticks), suite.SWAYING)
    store.write(tmp_path, late)
    turned, plain = store.read(tmp_path), traced("univrm-sway-0")
    found = receiver.applied(turned, traced("univrm-stiff"), plain)
    assert found.outcome is Outcome.FAIL
    assert applied in found.detail
    when = receiver.timely(turned, plain, suite.RESTART)
    assert when.outcome is Outcome.FAIL
    assert timely in when.detail
    assert receiver.applied(turned, plain, plain).outcome is Outcome.NOT_OBSERVED
    assert receiver.parting(plain, plain) is None
    missing = replace(plain, arrays={})
    assert receiver.applied(missing, plain, plain).detail.endswith("直し方: 受け口の書き出しに足す")
    assert receiver.timely(missing, plain, suite.RESTART).outcome is Outcome.NOT_OBSERVED


def test_変形の仕事は体と揺れの骨を曲げ間引いた刻みで両方のメッシュを読む(ran: Path) -> None:
    found = {entry.name: entry for entry in suite.cases()}["univrm-deform"]
    assert [index for index, tick in enumerate(found.job.ticks) if tick.check] == [0, 10, 20, 30, 40, 50]
    assert (found.job.dt_num, found.job.dt_den) == (1, 60)
    assert [(mesh.kind, mesh.name) for mesh in found.job.meshes] == [("body", "mesh_body"), ("spring", "mesh_spring")]
    trace = store.read(ran / "results" / "univrm-deform")
    checks = sorted(name for name in trace.arrays if name.startswith("check/"))
    assert checks == sorted(f"check/{kind}/{frame}" for kind in ("body", "spring") for frame in range(0, 60, 10))
    for frame in range(suite.FRAMES):
        poses = suite.bending(frame)
        assert set(poses) == {0, 1, 2, 9, *humanoid.CHAIN}
        assert all(math.hypot(*pose.rotation) == pytest.approx(1.0) for pose in poses.values())
    assert [suite.bending(5)[place].rotation[0] for place in (1, 2, 9)] == [
        reach * suite.wave(5 / 60 + 0.125) for reach in (0.25, -0.375, 0.5)
    ]


ADDED = (Tool.MAGICACLOTH2_BONE, Tool.ANIM_DYNAMICS, Tool.KAWAII)


@pytest.mark.parametrize(
    ("tool", "hang", "chained"),
    [(Tool.MAGICACLOTH2_BONE, 300, False), (Tool.ANIM_DYNAMICS, 1200, True), (Tool.KAWAII, 180, True)],
)
def test_追加の道具の一式は_重力の刻みの数と鎖の有無が道具ごとに決まり_両エンジンの比較に入れない(
    tool: Tool, hang: int, chained: bool
) -> None:
    found = {entry.name.removeprefix(f"{tool}-"): entry.job for entry in suite.sprung(tool)}
    plain = {entry.name.removeprefix("univrm-"): entry.job for entry in suite.sprung(Tool.UNIVRM)}
    assert set(found) == set(plain)
    for kind, made in found.items():
        assert len(made.ticks) == (hang if kind == "hang" else len(plain[kind].ticks))
        assert [tick.poses for tick in made.ticks[:10]] == [tick.poses for tick in plain[kind].ticks[:10]]
        assert made.sections["tick"]["frames"] == len(made.ticks)
        assert (made.sections["tool"]["name"], made.sections["tool"]["enabled"]) == (str(tool), True)
        assert made.sections["tool"]["cross_engine_comparable"] is False
        assert plain[kind].sections["tool"]["cross_engine_comparable"] is True
        assert made.sections["run"]["run_id"] == suite.run_id(made)
        assert bool(made.chain) is chained
        assert job.problem(made) is None
    if chained:
        assert found["stiff"].chain == suite.chain(suite.STIFF)
        assert found["hang"].chain == suite.chain(suite.HANGING)


def test_MagicaClothの仕事は_どれも最初の刻みに自分のつまみを持ち_途中のつまみは刻み30だけ() -> None:
    wanted = {"still": suite.STILL, "struck": suite.STILL, "hang": suite.HANGING}
    wanted |= {"stiff": suite.STIFF, "knob-first": suite.STIFF}
    for entry in suite.sprung(Tool.MAGICACLOTH2_BONE):
        kind = entry.name.removeprefix("magicacloth2_bone-")
        given = {index: tick.knobs for index, tick in enumerate(entry.job.ticks) if tick.knobs}
        later = {suite.RESTART: suite.knobs(suite.STIFF)} if kind == "knob-later" else {}
        assert given == {0: suite.knobs(wanted.get(kind, suite.SWAYING)), **later}
    for tool in (Tool.ANIM_DYNAMICS, Tool.KAWAII):
        told = {entry.name.removeprefix(f"{tool}-") for entry in suite.sprung(tool) if entry.job.ticks[0].knobs}
        assert told == {"knob-first"}


def test_試験の表のエンジンは_dispatchの道具の動くエンジンと同じ() -> None:
    gears = {gear.word: {str(home) for home in gear.homes} for gear in dispatch.GEARS.values()}
    assert {tool: set(trial.engines) for tool, trial in suite.TRIALS.items()} == {
        tool: gears[tool] for tool in (Tool.REFERENCE, Tool.UNIVRM, *ADDED)
    }


def test_試験に無い道具と_そのエンジンで動かない道具の一式は作らない() -> None:
    for tool in set(Tool) - set(suite.TRIALS):
        with pytest.raises(Rejected, match=f"^揺れの骨の約束の試験に無い道具: {tool}。直し方: "):
            suite.sprung(tool)
    with pytest.raises(Rejected, match=r"^道具 anim_dynamics は unity で動かない。直し方: unreal の一式"):
        suite.tool_jobs(Tool.ANIM_DYNAMICS)
    with pytest.raises(Rejected, match=r"^道具 univrm は unreal で動かない"):
        suite.tool_jobs(Tool.UNIVRM, "unreal")


def test_入口は追加の道具1つの仕事だけを書いて判定する(
    tmp_path: Path, capfdbinary: pytest.CaptureFixture[bytes]
) -> None:
    tool = Tool.MAGICACLOTH2_BONE
    assert suite.main(["write", str(tmp_path), "magicacloth2_bone"]) == 0
    assert {path.stem for path in (tmp_path / "jobs").iterdir()} == {entry.name for entry in suite.sprung(tool)}
    assert suite.main(["judge", str(tmp_path), "magicacloth2_bone"]) == 1
    assert "目録を読めない" in capfdbinary.readouterr().err.decode("utf-8")
    for entry in suite.tool_jobs(tool):
        store.write(tmp_path / "results" / entry.name, player.simulated(entry.job, player.spring_of(entry)))
    assert suite.main(["judge", str(tmp_path), "magicacloth2_bone"]) == 0
    shown = capfdbinary.readouterr().out.decode("utf-8")
    assert "| magicacloth2_bone: P05 重力 | 合格 |" in shown
    assert shown.endswith("合格 11 / 11\n")
    for word, problem in (("magica", "知らない道具: magica。直し方: "), ("kawaii", "道具 kawaii は unity で動かない")):
        assert suite.main(["write", str(tmp_path / "bad"), word]) == 1
        assert problem in capfdbinary.readouterr().err.decode("utf-8")
    assert not (tmp_path / "bad").exists()
