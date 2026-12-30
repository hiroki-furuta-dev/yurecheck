import hashlib
import json
import math
from collections.abc import Mapping, Sequence
from dataclasses import replace
from functools import cache
from pathlib import Path

import pytest
from yurecheck.assets import avatar, clips, swinging
from yurecheck.assets.avatar import Avatar, Hit, Node
from yurecheck.assets.swinging import Frame, Tick
from yurecheck.engine import inspect, preview, tuning
from yurecheck.engine.inspect import Played, Stage
from yurecheck.engine.tuning import Sampling
from yurecheck.ext import arrays, jsonvalue
from yurecheck.judge import inspect as judging
from yurecheck.judge import thresholds
from yurecheck.judge.inspect import Measure, Motion, Reading, Verdict
from yurecheck.report import repro
from yurecheck.ruler.bone import Rigid, Sphere
from yurecheck.synthetic import dress
from yurecheck.trace.manifest import Rejected
from yurecheck.trace.tags import Tag
from yurecheck.trace.verdict import Outcome

LINES = thresholds.load()
SOFT = dress.glb(0.25, 0.5, 0.4)
FIRM = dress.glb(4.0, 0.0, 0.9)
FOUND = avatar.load(SOFT)
SHORT = ("--fps", "30", "--seconds", "3")


@cache
def staged(every: int = 1, idle_every: int = 30) -> Stage:
    return inspect.stage(FOUND, Sampling(every, idle_every), LINES)


@cache
def run(motion: str = "head_turn", fps: int = 30) -> Played:
    return inspect.played(FOUND, clips.clip(FOUND, motion, fps, 3.0))


@cache
def measured(motion: str = "head_turn", fps: int = 30) -> Motion:
    return inspect.measured(staged(), run(motion, fps))


def by_measure(found: Motion) -> dict[Measure, Reading]:
    return {reading.measure: reading for reading in found.readings}


def test_値はpreviewの全部の刻みの計測と同じ() -> None:
    shot = preview.take(FOUND, clips.clip(FOUND, "head_turn", 30, 3.0))
    found, sway = by_measure(measured()), preview.sway(shot, LINES)
    dent = preview.measure(shot, 1, 30, LINES).dent
    assert set(found) == set(Measure)
    assert (found[Measure.PENETRATION].value, found[Measure.PENETRATION].first_tick) == (
        pytest.approx(dent.deepest_m),
        dent.frame,
    )
    assert found[Measure.SHARE].value == pytest.approx(dent.share)
    assert found[Measure.SWING].value == pytest.approx(sway.swing_m / shot.length_m)
    assert sway.flutter_m is not None
    assert found[Measure.FLUTTER].value == pytest.approx(sway.flutter_m / shot.length_m)
    ending = replace(shot, **{name: getattr(shot, name)[-1:] for name in ("bodies", "cloths", "rigids", "marks")})
    single = replace(staged(), sampling=Sampling(100, 100))
    lift = preview.measure(ending, 1, 1, LINES).lift
    assert lift is not None
    alone = {reading.measure: reading for reading in inspect.touched(single, run())}
    assert alone[Measure.LIFT].value == pytest.approx(lift.ratio)
    assert alone[Measure.LIFT].first_tick == 89


def test_最悪の刻みは_その値が出た刻みと区間を指す() -> None:
    found = by_measure(measured())
    marks = run().clip.marks
    assert marks[found[Measure.LIFT].first_tick] is Tag.IDLE
    flutter = found[Measure.FLUTTER]
    assert flutter.last_tick - flutter.first_tick + 1 == 15
    assert Tag.MOVE in marks[flutter.first_tick : flutter.last_tick + 1]
    reach = found[Measure.REACH]
    (strand,) = FOUND.strands
    _, _, swing = inspect.seen(staged(), strand, run())
    sizes = arrays.highest(arrays.lengths(swing))
    assert reach.first_tick == sizes.index(max(sizes))
    assert reach.value == pytest.approx(max(sizes) / tuning.reach(strand))
    assert {reading.part for reading in measured().readings} <= {strand.name, tuning.WHOLE}


def test_ばたつきを分けられない細かさでは_測れなかったことにする() -> None:
    found = inspect.measured(staged(10), run("head_turn", 10))
    assert Measure.FLUTTER not in by_measure(found)
    judged = judging.judged(found, judging.limits(judging.STYLES["anime"], LINES))
    assert [check.measure for check in judged.checks if check.reading is None] == [Measure.FLUTTER]


def broken(monkeypatch: pytest.MonkeyPatch, value: float, first: int = 40) -> None:
    whole = swinging.run

    def lost(found: Avatar, ticks: Sequence[Tick], dt: float) -> tuple[Frame, ...]:
        frames = list(whole(found, ticks, dt))
        tip = found.strands[0].bones[-1]
        for tick in range(first, len(frames)):
            placed = list(frames[tick].placed)
            placed[tip] = Rigid((value, 0.0, 0.0), placed[tip].rotation)
            frames[tick] = replace(frames[tick], placed=tuple(placed))
        return tuple(frames)

    monkeypatch.setattr(swinging, "run", lost)


def test_非有限は層1の不合格で_作風の指標は測らず_再現には欠けとして残す(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    broken(monkeypatch, math.nan)
    path = tmp_path / "a.vrm"
    path.write_bytes(SOFT)
    given = [str(path), *SHORT, "--motions", "spin", "--json", "--repro", str(tmp_path / "out")]
    assert inspect.main(given) == 2
    raw = jsonvalue.table(jsonvalue.parse(capfd.readouterr().out))
    assert raw is not None
    worst = jsonvalue.member(raw, "worst")
    assert (worst["measure"], worst["first_tick"], worst["last_tick"]) == ("nonfinite", 40, 89)
    verdicts = {
        check["measure"]: check["verdict"] for check in jsonvalue.tables(jsonvalue.tables(raw, "motions")[0], "checks")
    }
    assert (verdicts["nonfinite"], verdicts["swing_ratio"]) == ("FAIL", "UNMEASURED")
    case = repro.read(tmp_path / "out" / "spin.json")
    assert (case.start_tick, case.end_tick) == (10, 89)
    assert [place for place, row in enumerate(case.observed) if row[-1] is None] == list(range(30, 80))


def test_遠くへ飛んだ鎖は層1の不合格(monkeypatch: pytest.MonkeyPatch) -> None:
    broken(monkeypatch, 5.0)
    found = inspect.measured(staged(30), inspect.played(FOUND, clips.clip(FOUND, "head_turn", 30, 3.0)))
    judged = judging.judged(found, judging.limits(judging.STYLES["anime"], LINES))
    failed = {check.measure for check in judged.checks if check.outcome is not Outcome.PASS}
    assert {Measure.STRETCH, Measure.REACH, Measure.SPEED} <= failed
    assert by_measure(found)[Measure.SPEED].first_tick == 40


def written(tmp_path: Path, data: bytes) -> str:
    path = tmp_path / "a.vrm"
    path.write_bytes(data)
    return str(path)


def test_不合格なら2で_動きごとの最小の再現を書く(tmp_path: Path, capfd: pytest.CaptureFixture[str]) -> None:
    path, out = written(tmp_path, SOFT), tmp_path / "out"
    assert inspect.main([path, *SHORT, "--every", "1", "--repro", str(out)]) == 2
    shown = capfd.readouterr()
    assert shown.out.startswith("# 検品: FAIL\n")
    assert "作風: anime(provisional)" in shown.out
    failed = [line.split("|")[1].strip() for line in shown.out.splitlines() if "| FAIL |" in line]
    assert sorted(found.name for found in out.iterdir()) == sorted(f"{name}.json" for name in failed)
    assert [line.split(": ")[0] for line in shown.err.splitlines()] == ["再現を書いた"] * len(failed)
    case = repro.read(out / f"{failed[0]}.json")
    assert case.source == f"vrm:{hashlib.sha256(SOFT).hexdigest()}"
    names = [entry.bone.name for entry in case.bones]
    assert names == ["hips", "spine", "head", "chain0", "chain1", "chain2", "chain3"]
    assert case.end_tick - case.start_tick + 1 < case.source_ticks == 90
    assert str(tmp_path) not in (out / f"{failed[0]}.json").read_text(encoding="utf-8")


def replayed(case: repro.ReproCase) -> tuple[Frame, ...]:
    numbers = {entry.index: place for place, entry in enumerate(case.bones)}
    (strand,) = FOUND.strands
    nodes = tuple(
        Node(entry.bone.name, numbers.get(entry.bone.parent, -1), FOUND.nodes[entry.index].rest) for entry in case.bones
    )
    small = Avatar(nodes, (replace(strand, bones=tuple(numbers[index] for index in strand.bones)),), ())
    poses = run("step_stop").poses[case.start_tick : case.end_tick + 1]
    return swinging.run(small, [Tick([row[entry.index] for entry in case.bones]) for row in poses], case.dt[0])


def test_切り出した骨と刻みだけで流し直しても_壊れた刻みの位置が戻る() -> None:
    given = staged()
    judged = judging.judged(measured("step_stop"), judging.limits(judging.STYLES["anime"], LINES))
    case = inspect.reproduced(given, run("step_stop"), judged, "0" * 64)
    assert case is not None
    assert case.start_tick > 0 or case.end_tick < 89
    frames = replayed(case)
    place = case.failure.first_tick - case.start_tick
    for own, seen in zip(frames[place].placed, case.observed[place], strict=True):
        assert seen is not None
        assert own.position == pytest.approx(seen, abs=0.002)


def test_当たり判定の骨と中心を_再現の骨と設定に残す() -> None:
    (strand,) = FOUND.strands
    ball = Hit(FOUND.humanoid["leftFoot"], Sphere((0.0, 0.1, 0.0), 0.05))
    dressed = replace(FOUND, strands=(replace(strand, hits=(ball,), center=FOUND.humanoid["leftHand"]),))
    given = inspect.stage(dressed, Sampling(30, 30), LINES)
    played = inspect.played(dressed, clips.clip(dressed, "spin", 30, 3.0))
    reading = Reading(Measure.PENETRATION, 1.0, 45, 45, strand.name, strand.bones)
    limits = judging.limits(judging.STYLES["anime"], LINES)
    case = inspect.reproduced(given, played, judging.judged(Motion("spin", 30.0, (reading,)), limits), "0" * 64)
    assert case is not None
    names = {entry.bone.name for entry in case.bones}
    assert {"left_foot", "left_upper_leg", "left_hand"} <= names
    assert "right_foot" not in names
    kept = case.settings["strands"]
    assert isinstance(kept, Sequence)
    (one,) = kept
    assert isinstance(one, Mapping)
    assert one["colliders"] == [{"node": ball.bone, "points": [[0.0, 0.1, 0.0]], "radius": 0.05}]
    calm = judging.judged(Motion("spin", 30.0, (replace(reading, value=0.0),)), limits)
    assert calm.verdict is Verdict.UNMEASURED
    assert inspect.reproduced(given, played, calm, "0" * 64) is None


def test_食い込んだ所に近い鎖を部位にする() -> None:
    (strand,) = FOUND.strands
    far = replace(strand, name="far", bones=(FOUND.humanoid["leftFoot"],))
    given = replace(staged(), strands=(far, replace(strand, name="near")))
    placed = run().placed[0]
    tip = placed[strand.bones[-1]].position
    assert inspect.nearest(given, placed, tip).name == "near"
    assert inspect.nearest(given, placed, placed[far.bones[0]].position).name == "far"


def loosened(tmp_path: Path, limit: float) -> str:
    path = tmp_path / "style.json"
    limits = {measure.value: limit for measure in judging.STYLED}
    raw = {"schema": judging.PROFILE_SCHEMA, "name": "緩い", "state": "provisional", "basis": "試験", "limits": limits}
    path.write_text(json.dumps(raw), encoding="utf-8")
    return str(path)


def test_合格なら0_作風と線のファイルで合否が変わる(tmp_path: Path, capfd: pytest.CaptureFixture[str]) -> None:
    firm = written(tmp_path, FIRM)
    out = tmp_path / "out"
    assert inspect.main([firm, *SHORT, "--motions", "head_turn", "head_turn", "--repro", str(out)]) == 0
    text = capfd.readouterr().out
    assert text.startswith("# 検品: PASS\n") and text.count("| head_turn |") == 1
    assert not out.exists()
    assert inspect.main([firm, *SHORT, "--motions", "head_turn", "--style", "realistic"]) == 2
    assert "作風: realistic(provisional)" in capfd.readouterr().out
    assert inspect.main([firm, *SHORT, "--motions", "head_turn", "--profile", loosened(tmp_path, 0.0)]) == 2
    assert inspect.main([firm, *SHORT, "--motions", "head_turn", "--profile", loosened(tmp_path, 9.0)]) == 0
    assert "作風: 緩い(provisional)" in capfd.readouterr().out


def test_計測の不成立と入力の不正は3(tmp_path: Path, capfd: pytest.CaptureFixture[str]) -> None:
    firm = written(tmp_path, FIRM)
    assert inspect.main([firm, "--motions", "head_turn", "--fps", "10", "--seconds", "3"]) == 3
    assert capfd.readouterr().out.startswith("# 検品: UNMEASURED\n")
    bad = tmp_path / "bad.vrm"
    bad.write_bytes(b"glTF")
    for given in (
        [str(tmp_path / "無い.vrm")],
        [str(bad)],
        [firm, "--every", "0"],
        [firm, "--fps", "0"],
        [firm, "--profile", str(tmp_path / "無い.json")],
    ):
        assert inspect.main(given) == 3
        found = capfd.readouterr()
        assert "直し方: " in found.err and found.out == ""


def test_引数の誤りと書けない場所は4(tmp_path: Path, capfd: pytest.CaptureFixture[str]) -> None:
    for given in ([], ["a.vrm", "--motions", "jump"], ["a.vrm", "--style", "anime", "--profile", "b"]):
        with pytest.raises(SystemExit) as ended:
            inspect.main(given)
        assert ended.value.code == 4
        assert "python -m yurecheck inspect" in capfd.readouterr().err
    soft = written(tmp_path, SOFT)
    given = [soft, *SHORT, "--motions", "step_stop", "--profile", loosened(tmp_path, 0.0), "--repro", soft]
    assert inspect.main(given) == 4
    assert "結果を書けない: " in capfd.readouterr().err


def test_揺れの鎖の無い体は拒む() -> None:
    with pytest.raises(Rejected, match="直し方: "):
        inspect.stage(replace(FOUND, strands=()), Sampling(), LINES)
