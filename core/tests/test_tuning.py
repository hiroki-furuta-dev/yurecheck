import dataclasses
import hashlib
import math
import sys
from collections.abc import Mapping, Sequence
from dataclasses import replace
from functools import cache
from pathlib import Path

import pytest
from yurecheck.assets import avatar, casing, clips, swinging
from yurecheck.assets.avatar import Avatar, Hit
from yurecheck.assets.clips import Clip
from yurecheck.engine import denting, preview, tuning
from yurecheck.engine.dispatch import Observation, Scores, Swung, Target
from yurecheck.engine.tuning import Bench, Group, Sampling, Shot, Stage, Tuned
from yurecheck.ext import arrays, jsonvalue
from yurecheck.ext.jsonvalue import Json
from yurecheck.judge import breaking, thresholds
from yurecheck.judge.thresholds import Thresholds
from yurecheck.metrics.lifting import Lift
from yurecheck.metrics.penetration import Dent
from yurecheck.metrics.swaying import Sway
from yurecheck.ruler.bone import Capsule, Joint, Rigid, Sphere
from yurecheck.ruler.rot import IDENTITY
from yurecheck.search import evaluate, knobs, optimize, sensitivity
from yurecheck.search.evaluate import Reading
from yurecheck.search.knobs import Timing
from yurecheck.search.optimize import Plan
from yurecheck.synthetic import dress, runner
from yurecheck.trace.manifest import Rejected
from yurecheck.trace.tags import Tag
from yurecheck.trace.verdict import Judgment, Outcome

DATA = dress.glb(0.25, 0.5, 0.4)
LOADED = avatar.load(DATA)
LEDGER = thresholds.load()


def ruled(changes: Mapping[str, float]) -> Thresholds:
    changed = {name: replace(LEDGER.entries[name], value=value) for name, value in changes.items()}
    return Thresholds({**LEDGER.entries, **changed})


LINES = ruled({denting.SPACING: 0.03})
BALL = Hit(1, Sphere((0.0, 0.2, 0.0), 0.1))
PILL = Hit(2, Capsule((0.0, 0.0, 0.0), (0.0, 0.1, 0.0), 0.08))
OTHER = Hit(0, Sphere((0.0, 0.0, 0.0), 0.05))


def thickened(found: Avatar) -> Avatar:
    (strand,) = found.strands
    joints = tuple(replace(joint, hit_radius=0.02) for joint in strand.chain.joints)
    return replace(
        found, strands=(replace(strand, name="hair", hits=(BALL, PILL), chain=replace(strand.chain, joints=joints)),)
    )


HAIR = thickened(LOADED)
STRAND = HAIR.strands[0]
THREE = replace(
    HAIR,
    strands=(
        STRAND,
        replace(STRAND, name="skirt_a", hits=(BALL, OTHER)),
        replace(STRAND, name="skirt_b", hits=(OTHER,)),
    ),
)
SHORT = Sampling(25, 25)


def joints(found: Avatar, number: int = 0) -> tuple[Joint, ...]:
    return found.strands[number].chain.joints


def opened(text: str) -> Mapping[str, Json]:
    return jsonvalue.member({"whole": jsonvalue.parse(text)}, "whole")


@cache
def staged() -> Stage:
    clip = clips.clip(HAIR, "head_turn", 25, 3.0)
    return tuning.stage(HAIR, tuning.grouped(HAIR), [clip], SHORT, LINES)


@cache
def benched() -> Bench:
    return tuning.bench(staged())


@cache
def searched() -> Tuned:
    return tuning.search(benched(), Plan(8, 1, 3))


def test_名前を書かなければ全部の鎖で1組_書けば名前の一部ごとに1組() -> None:
    assert tuning.grouped(THREE) == (Group("全部の鎖", (0, 1, 2)),)
    assert tuning.grouped(THREE, ["skirt", "hair"]) == (Group("skirt", (1, 2)), Group("hair", (0,)))


def test_長さの無い鎖は組に入れない() -> None:
    dot = replace(STRAND, name="dot", bones=STRAND.bones[:1], chain=replace(STRAND.chain, joints=joints(HAIR)[:1]))
    found = replace(HAIR, strands=(dot, STRAND))
    assert tuning.grouped(found)[0].strands == (1,)
    with pytest.raises(Rejected, match=r"dot に当たる.*直し方: 次の名前の一部を書く: hair$"):
        tuning.grouped(found, ["dot"])


def test_当たらない名前と重なる組は拒む() -> None:
    with pytest.raises(Rejected, match=r"tail に当たる.*直し方: 次の名前の一部を書く: hair, skirt_a, skirt_b$"):
        tuning.grouped(THREE, ["tail"])
    with pytest.raises(Rejected, match=r"2つの組に入る鎖がある: skirt_a。直し方: "):
        tuning.grouped(THREE, ["skirt", "_a"])


def test_つまみは組ごとに作り_コライダーだけ再構築で_元の設定を既定値にする() -> None:
    groups = tuning.grouped(THREE, ["hair", "skirt"])
    space = tuning.space(THREE, groups)
    assert [knob.name for knob in space.knobs] == [
        *(
            f"group{number}.{name}"
            for number in range(2)
            for name in ("stiffness_scale", "drag_force", "gravity_power_scale", "hit_radius_scale")
        ),
        "colliders.radius_scale",
    ]
    assert [knob.name for knob in knobs.layer(space, Timing.REBUILD)] == ["colliders.radius_scale"]
    assert knobs.original(space) == pytest.approx((1.0, 0.4, 1.0, 1.0) * 2 + (1.0,))
    assert [knob.part for knob in space.knobs][3:5] == ["hair", "skirt"]
    assert tuning.applied(THREE, groups, knobs.named(space, knobs.original(space))) == THREE


def test_変えても何も起きないつまみは作らない() -> None:
    bare = avatar.load(dress.glb(0.0, 0.0, 0.4))
    assert [knob.name for knob in tuning.space(bare, tuning.grouped(bare)).knobs] == ["group0.drag_force"]
    *thin, last = (replace(joint, hit_radius=0.0) for joint in joints(HAIR))
    tip = replace(STRAND, chain=replace(STRAND.chain, joints=(*thin, replace(last, hit_radius=0.02))))
    assert "group0.hit_radius_scale" not in {
        knob.name for knob in tuning.space(replace(HAIR, strands=(tip,)), (Group("hair", (0,)),)).knobs
    }
    free = replace(HAIR, strands=(replace(STRAND, hits=()),))
    assert [knob.name.split(".")[1] for knob in tuning.space(free, tuning.grouped(free)).knobs] == [
        "stiffness_scale",
        "drag_force",
        "gravity_power_scale",
    ]


def test_値は組の鎖だけに掛け_末端の関節は変えず_抗力は範囲で止める() -> None:
    first, *rest = joints(HAIR)
    mixed = replace(STRAND, chain=replace(STRAND.chain, joints=(replace(first, drag_force=0.7), *rest)))
    found = replace(THREE, strands=(mixed, *THREE.strands[1:]))
    groups = tuning.grouped(found, ["hair"])
    given = {
        "group0.stiffness_scale": 2.0,
        "group0.drag_force": 0.9,
        "group0.gravity_power_scale": 0.5,
        "group0.hit_radius_scale": 1.5,
        "colliders.radius_scale": 1.1,
    }
    after = tuning.applied(found, groups, given)
    one, two, _, last = joints(after)
    assert (one.stiffness, one.drag_force, one.gravity_power, one.hit_radius) == pytest.approx((0.5, 1.0, 0.25, 0.03))
    assert two.drag_force == pytest.approx(0.4 + 0.9 - 0.5)
    assert last == joints(found)[-1]
    assert tuning.applied(found, groups, {**given, "group0.drag_force": 0.0}).strands[0].chain.joints[
        1
    ].drag_force == pytest.approx(0.0)
    assert [strand.chain for strand in after.strands[1:]] == [strand.chain for strand in found.strands[1:]]
    assert (after.nodes, after.worn, after.humanoid) == (found.nodes, found.worn, found.humanoid)


def test_共有する当たり判定は_組の外の鎖でも同じ大きさにする() -> None:
    groups = tuning.grouped(THREE, ["hair"])
    given = {**knobs.named(tuning.space(THREE, groups), knobs.original(tuning.space(THREE, groups)))}
    after = tuning.applied(THREE, groups, {**given, "colliders.radius_scale": 1.25})
    hits = [[hit.shape.radius for hit in strand.hits] for strand in after.strands]
    assert hits == [pytest.approx([0.125, 0.1]), pytest.approx([0.125, 0.05]), [0.05]]
    assert after.strands[0].hits[1].bone == PILL.bone


def test_宣言と違う名前の値は拒む() -> None:
    with pytest.raises(Rejected, match=r"つまみの名前が宣言と違う: .*group0.drag_force.*直し方: "):
        tuning.applied(HAIR, tuning.grouped(HAIR), {"colliders.radius_scale": 1.0})


def test_負荷の代理は_動く関節ごとに自分と当たり判定の数() -> None:
    assert tuning.load(THREE, tuning.grouped(THREE)) == 3 * 3 + 3 * 3 + 3 * 2
    assert tuning.load(THREE, tuning.grouped(THREE, ["hair"])) == 9


def test_測る面は組の骨が動かす面だけで_範囲は入った面積の割合() -> None:
    found = staged()
    cloth = casing.built(HAIR)[1]
    assert (found.cloth, found.coverage) == (cloth, (1.0,))
    piece = HAIR.worn[1]
    count = arrays.shape(piece.points)[0]
    shares = [[0.9, 0.1, 0.0, 0.0]] * (count // 2) + [[0.3, 0.7, 0.0, 0.0]] * (count - count // 2)
    bones = arrays.of([[0.0, float(len(piece.bones) - 1), 0.0, 0.0]] * count, "<i8")
    pair = (STRAND.bones[0], HAIR.humanoid["head"])
    mixed = replace(
        piece,
        bones=(*pair, *piece.bones[2:-1], pair[1]),
        joints=bones,
        weights=arrays.of(shares, "<f8"),
    )
    partial = replace(HAIR, worn=(HAIR.worn[0], mixed))
    cover, (coverage,) = tuning.clothing(partial, tuning.grouped(partial))
    assert 0 < len(cover.triangles) < len(cloth.triangles)
    points = casing.vectors(casing.gathered(partial, avatar.world(partial, [node.rest for node in partial.nodes])))
    own = tuning.driven(partial, frozenset(STRAND.bones))
    faces = [
        (tuning.area(points, face) * math.fsum(own[corner] for corner in face), face) for face in tuning.whole(partial)
    ]
    kept = [size for size, face in faces if math.fsum(own[corner] for corner in face) > 1.5]
    assert coverage == pytest.approx(math.fsum(kept) / math.fsum(size for size, _ in faces))
    assert 0.5 < coverage < 0.95


def test_三角形の面積は_置いた場所によらない() -> None:
    points = [(1.0, 2.0, 3.0), (3.0, 2.0, 3.0), (1.0, 5.0, 7.0)]
    for turn in range(3):
        face = (turn, (turn + 1) % 3, (turn + 2) % 3)
        assert tuning.area(points, face) == pytest.approx(5.0)
    skewed = [(1.0, 1.0, 1.0), (2.0, 3.0, 4.0), (4.0, 2.0, 1.0)]
    assert tuning.area(skewed, (0, 1, 2)) == pytest.approx(math.sqrt(115.0) / 2.0)


def test_面の付いていない鎖の組は拒む() -> None:
    bones = tuple(HAIR.humanoid[name] for name in ("leftUpperArm", "leftLowerArm", "leftHand"))
    chain = replace(STRAND.chain, joints=joints(HAIR)[:3])
    found = replace(HAIR, strands=(STRAND, replace(STRAND, name="bare", bones=bones, chain=chain)))
    groups = (Group("hair", (0,)), Group("tip", (1,)))
    with pytest.raises(Rejected, match=r"tip の鎖が動かす面が無く.*直し方: "):
        tuning.clothing(found, groups)


def test_測る刻みは_最後の刻みから間隔ごとに選ぶ() -> None:
    assert tuning.picked(10, 4) == [1, 5, 9]
    assert tuning.picked(3, 1) == [0, 1, 2]
    taken = staged().shots[0]
    assert (taken.looked, taken.idle) == ((24, 49, 74), (24, 74))
    assert arrays.shape(taken.rigids)[0] == 2


def test_間隔と動きと静止の誤りは拒む() -> None:
    for make in ((0, 1), (1, 0)):
        with pytest.raises(Rejected, match=r"正でない数がある。直し方: "):
            Sampling(*make)
    assert Sampling(1, 1).every == 1
    groups, clip = tuning.grouped(HAIR), clips.clip(HAIR, "spin", 25, 3.0)
    ending = replace(clip, ticks=clip.ticks[-13:], marks=clip.marks[-13:])
    assert len(tuning.stage(HAIR, groups, [ending], SHORT, LINES).shots) == 1
    with pytest.raises(Rejected, match=r"動きが1つも無い。直し方: "):
        tuning.stage(HAIR, groups, [], SHORT, LINES)
    brief = replace(clip, ticks=clip.ticks[:12], marks=clip.marks[:12])
    for bad in (replace(clip, fps=12), brief):
        with pytest.raises(Rejected, match=r"ばたつきを測れない。直し方: 毎秒 12 刻みより細かく、0.5 秒以上"):
            tuning.stage(HAIR, groups, [bad], SHORT, LINES)
    with pytest.raises(Rejected, match=r"静止が無い。直し方: "):
        tuning.stage(HAIR, groups, [replace(clip, marks=(Tag.MOVE,) * 75)], SHORT, LINES)


def still(count: int, turn: Sequence[float] = ()) -> list[tuple[Rigid, ...]]:
    ways = turn or (0.0,) * count
    return [
        tuple(Rigid((0.0, 0.0, -0.1 * place + (way if place == 2 else 0.0)), IDENTITY) for place in range(4))
        for way in ways
    ]


CHAIN = replace(STRAND, bones=(0, 1, 2, 3))


def test_揺れは鎖の長さで割った平均からのずれ_速い揺れだけがばたつき() -> None:
    slow = [0.01 * math.sin(math.tau * tick / 60.0) for tick in range(60)]
    fast = [0.01 * math.sin(math.tau * tick / 6.0) for tick in range(60)]
    loose = ruled({breaking.STRETCH_LINE: 10.0})
    one, two = (tuning.moves(CHAIN, -1, still(60, ways), still(60), 60, 1.6, loose) for ways in (slow, fast))
    assert one.swing == pytest.approx(0.01 / math.sqrt(2.0) / 0.3)
    assert two.swing == pytest.approx(one.swing)
    assert two.flutter == pytest.approx(two.swing, rel=0.02)
    assert one.flutter < 0.01 * two.flutter
    assert (one.failures, two.failures) == (0, 0)


@pytest.mark.parametrize(
    ("jump", "lines", "failures"),
    [
        (0.000005, {}, 0),
        (0.0001, {}, 1),
        (0.7, {breaking.SPEED_LINE: 1e9}, 2),
        (0.7, {}, 3),
        (0.7, {breaking.STRETCH_LINE: 1e9}, 2),
        (0.59, {breaking.STRETCH_LINE: 1e9, breaking.SPEED_LINE: 0.59 * 60 / 1.6 * 1.01}, 0),
        (0.59, {breaking.STRETCH_LINE: 1e9, breaking.SPEED_LINE: 0.59 * 60 / 1.6 * 0.99}, 1),
    ],
)
def test_層1の破綻は_伸びと変位と速さを1つずつ数える(jump: float, lines: dict[str, float], failures: int) -> None:
    ways = [0.0] * 30 + [jump] * 30
    given = ruled({breaking.SPEED_LINE: 20.0, **lines})
    assert tuning.moves(CHAIN, -1, still(60, ways), still(60), 60, 1.6, given).failures == failures


def test_揺れは鎖の根元の親から見て測る() -> None:
    half = (0.0, math.sqrt(0.5), 0.0, math.sqrt(0.5))
    clip = clips.clip(HAIR, "spin", 25, 3.0)
    rigid = [avatar.world(HAIR, tick.poses) for tick in clip.ticks]
    parent = HAIR.nodes[STRAND.bones[0]].parent
    assert tuning.moves(STRAND, parent, rigid, rigid, 25, 1.6, LINES).swing == 0.0
    ways = [0.01 * (tick % 2) for tick in range(60)]
    turned = [
        (Rigid(poses[0].position, half if tick % 2 else IDENTITY), *poses[1:]) for tick, poses in enumerate(still(60))
    ]
    level = [0.005] * 60
    seen = tuning.moves(CHAIN, 0, still(60, level), turned, 60, 1.6, LINES)
    assert seen.swing == pytest.approx(0.005 / math.sqrt(2.0) / 0.3)
    assert tuning.moves(CHAIN, -1, still(60, ways), turned, 60, 1.6, LINES).swing == pytest.approx(0.005 / 0.3)


def test_有限でない位置は_候補の失敗にする() -> None:
    with pytest.raises(Rejected, match=r"層① 非有限: 鎖 hair .*直し方: "):
        tuning.moves(CHAIN, -1, still(60, [math.nan] * 60), still(60), 60, 1.6, LINES)


def test_貫通と浮きは_プレビューと同じ道の値になる() -> None:
    found = staged()
    clip = found.shots[0].clip
    pushed = replace(
        HAIR,
        strands=(
            replace(
                STRAND,
                chain=replace(
                    STRAND.chain,
                    joints=tuple(
                        replace(joint, gravity_dir=(0.0, -0.6, 0.8), gravity_power=2.0) for joint in joints(HAIR)
                    ),
                ),
                hits=(),
            ),
        ),
    )
    (reading,) = tuning.observed(found, pushed, found.shots[0])
    shot = preview.take(pushed, clip)
    picks = list(found.shots[0].looked)
    chosen = replace(
        shot,
        bodies=shot.bodies[picks],
        cloths=shot.cloths[picks],
        rigids=shot.rigids[picks],
        marks=tuple(clip.marks[index] for index in picks),
    )
    wanted = preview.measure(chosen, 1, 1, LINES)
    assert wanted.lift is not None
    assert wanted.dent.deepest_m > 0.0
    assert reading.penetration == pytest.approx(max(wanted.dent.deepest_m / 0.3, wanted.dent.share))
    assert reading.lift == pytest.approx(wanted.lift.ratio)
    assert reading.load == pytest.approx(3.0 / 9.0)
    assert reading.coverage == 1.0
    placed = [frame.placed for frame in swinging.run(pushed, clip.ticks, 1.0 / 25)]
    parent = HAIR.nodes[STRAND.bones[0]].parent
    moved = tuning.moves(STRAND, parent, placed, found.shots[0].still, 25, found.height_m, LINES)
    assert (reading.failures, reading.swing, reading.flutter) == (moved.failures, moved.swing, moved.flutter)
    assert found.height_m == pytest.approx(0.75)


def test_評価は元の設定の揺れを1とし_同じ設定は測り直さない(monkeypatch: pytest.MonkeyPatch) -> None:
    given = tuning.bench(staged())
    first = knobs.named(given.space, knobs.original(given.space))
    assert [reading.swing for reading in given.measure(first)] == [1.0]
    assert given.base[0].swing > 0.05
    assert replace(given.measure(first)[0], swing=given.base[0].swing) == given.base[0]
    stiff = {**first, "group0.stiffness_scale": 4.0}
    (firm,) = given.measure(stiff)
    assert 0.0 < firm.swing < 0.9

    def never(*_: Stage | Avatar) -> tuple[Reading, ...]:
        raise AssertionError("測り直した")

    monkeypatch.setattr(tuning, "raw", never)
    assert given.measure(dict(reversed(stiff.items()))) == (firm,)


def test_評価は動きと組の数だけ値を返す() -> None:
    groups = (Group("a", (0,)), Group("b", (0,)))
    played = [clips.clip(HAIR, name, 25, 3.0) for name in ("head_turn", "spin")]
    given = tuning.bench(tuning.stage(HAIR, groups, played, SHORT, LINES))
    assert len(given.base) == 4
    assert given.base[0] == given.base[1] != given.base[2]


def test_元の設定で揺れない組は拒む() -> None:
    clip = clips.clip(HAIR, "head_turn", 25, 3.0)
    frozen: Clip = replace(clip, ticks=(clip.ticks[0],) * 75)
    limp = tuple(replace(joint, gravity_power=0.0) for joint in joints(HAIR))
    calm = replace(HAIR, strands=(replace(STRAND, hits=(), chain=replace(STRAND.chain, joints=limp)),))
    given = tuning.stage(calm, tuning.grouped(calm), [frozen], SHORT, LINES)
    with pytest.raises(Rejected, match=r"動き head_turn で 全部の鎖 がほとんど揺れず.*直し方: "):
        tuning.bench(given)


def test_両方の手法を同じ予算と種で回し_元の設定から始める() -> None:
    found = searched()
    assert list(found.outcomes) == ["NSGA-II", "乱択"]
    ours, theirs = found.outcomes.values()
    assert [len(outcome.trials) for outcome in (ours, theirs)] == [8, 8]
    assert ours.trials[:3] == theirs.trials[:3]
    assert ours.trials[3:] != theirs.trials[3:]
    assert ours.trials[0].setting == knobs.original(found.bench.space)
    assert found.problem.conditions == 1
    assert found.problem.limits == tuning.limits()
    assert ours == optimize.nsga2(found.problem, found.plan)


def test_報告は元と2つの代表を並べ_言い過ぎない() -> None:
    found = searched()
    lines = tuning.report(found).splitlines()
    assert [line.split(" | ")[0] for line in lines[2:5]] == ["| 元の設定", "| NSGA-II", "| 乱択"]
    assert "| 1〜1 |" in lines[2]
    assert lines[2].endswith("| 0 | 満たす |")
    ours = found.outcomes["NSGA-II"]
    assert lines[8] == f"| NSGA-II | 8 | {ours.duplicates} | 0 | 100 % | {len(ours.front)} |"
    drags = next(line for line in lines if line.startswith("| group0.drag_force | 全部の鎖 | 0.4 | "))
    best = found.outcomes["NSGA-II"].best
    assert best is not None
    assert f"| 0.4 | {best.setting[1]:.4g} | " in drags
    assert "動き: head_turn(25 fps、75 刻み)。種 1、予算 8、集団 3" in lines
    assert "「直した」とは言えない" in lines[lines.index("## 感度の説明") - 2]


def test_報告の終わりに_NSGA2の試行から出した感度の説明を付ける() -> None:
    found = searched()
    explained = sensitivity.from_trials(found.bench.space, found.outcomes["NSGA-II"].trials)
    other = sensitivity.from_trials(found.bench.space, found.outcomes["乱択"].trials)
    text = tuning.report(found)
    assert sensitivity.report(explained) != sensitivity.report(other)
    assert text.endswith(sensitivity.report(explained))
    section = text.split("## 感度の説明\n")[1]
    assert "NSGA-II が試した設定から" in section
    assert [line for line in section.splitlines() if line.startswith("### ")] == [
        f"### {name}" for name in sensitivity.METRICS
    ]
    rows = [line for line in section.splitlines() if " | group0.drag_force | 全部の鎖 | " in line]
    assert len(rows) == len(sensitivity.METRICS)
    assert any(not line.endswith("| 未定 |") for line in rows)


def test_表は制約の違反と代表の無い手法を書く() -> None:
    found = searched()
    extreme = tuple(knob.high for knob in found.bench.space.knobs)
    cells = tuning.compared(found, "極端", extreme)
    assert "c4" in cells[-1]
    assert cells[-1].startswith("満たさない(")
    assert cells[-2] == f"{knobs.change_ratio(found.bench.space, extreme).rms:.3g}"
    none = {name: replace(outcome, best=None) for name, outcome in found.outcomes.items()}
    empty = replace(found, outcomes=none)
    lines = tuning.report(empty).splitlines()
    assert lines[3].endswith("| — | 制約を満たす候補が無い |")
    assert {line.count("|") for line in lines[:5]} == {10}
    assert opened(tuning.patches(empty, "a"))["candidates"] == {"NSGA-II": None, "乱択": None}
    assert tuning.row(["a|b", "c"]) == "| a/b | c |"


def test_パッチは変えた関節と当たり判定だけを_VRMの名前で書く() -> None:
    given = benched()
    first = knobs.original(given.space)
    assert tuning.patch(given, first) == {
        "knobs": knobs.named(given.space, first),
        "joints": [],
        "colliders": [],
    }
    found = tuning.patch(given, (2.0, *first[1:4], 1.1))
    rows = jsonvalue.tables(found, "joints")
    assert [(row["spring"], row["joint"], row["node"]) for row in rows] == [
        (0, place, STRAND.bones[place]) for place in range(3)
    ]
    assert rows[0] == {
        "spring": 0,
        "spring_name": "hair",
        "joint": 0,
        "node": STRAND.bones[0],
        "stiffness": 0.5,
        "dragForce": pytest.approx(0.4),
        "gravityPower": 0.5,
        "hitRadius": 0.02,
    }
    ball, pill = jsonvalue.tables(found, "colliders")
    assert ball == {
        "node": 1,
        "humanoid": "spine",
        "shape": "sphere",
        "points": [[0.0, 0.2, 0.0]],
        "radius_before": 0.1,
        "radius": pytest.approx(0.11),
    }
    assert (pill["shape"], pill["points"]) == ("capsule", [[0.0, 0.0, 0.0], [0.0, 0.1, 0.0]])


def test_パッチのJSONは_素材のハッシュと計画と代表の値を持つ() -> None:
    found = searched()
    text = tuning.patches(found, "f" * 64)
    whole = opened(text)
    assert (whole["vrm_sha256"], whole["seed"], whole["budget"], whole["population"]) == ("f" * 64, 1, 8, 3)
    best = found.outcomes["乱択"].best
    assert best is not None
    candidates = jsonvalue.member(whole, "candidates")
    assert jsonvalue.member(candidates, "乱択")["knobs"] == knobs.named(found.bench.space, best.setting)
    assert list(candidates) == ["NSGA-II", "乱択"]


def test_既定の線は_揺れを元の半分から2倍に収め_負荷を増やさない() -> None:
    line = tuning.limits()
    assert (line.min_swing, line.max_swing, line.max_change, line.max_load) == (0.5, 2.0, 0.5, 1.0)
    good = Reading(0, 0.0, 0.0, 1.0, 1.0, 0.0, 1.0)
    for bad, name in ((0.49, "c2"), (2.01, "c5")):
        score = evaluate.gathered([good, replace(good, swing=bad)], evaluate.worst)
        assert evaluate.judged(score, 0.0, line).violated == (name,)


def test_既定の引数と_書いた引数を読む() -> None:
    plain = tuning.options(["a.vrm", "--out", "x"])
    assert (plain.vrm, plain.out, plain.group, plain.motion) == (Path("a.vrm"), Path("x"), [], [])
    assert (plain.budget, plain.population, plain.seed, plain.fps, plain.seconds) == (16, 6, 0, 30, 3.0)
    assert (plain.every, plain.idle_every) == (10, 30)
    given = tuning.options(
        ["a.vrm", "--out", "x", "--group", "a", "--group", "b", "--motion", "hop", "--idle-every", "7", "--seed", "3"]
    )
    assert (given.group, given.motion, given.idle_every, given.seed) == (["a", "b"], ["hop"], 7, 3)
    with pytest.raises(SystemExit):
        tuning.options(["a.vrm"])
    again = tuning.options(["a.vrm", "--out", "x", "--group", "c"])
    assert again.group == ["c"]


def test_コマンドは比較表とパッチを書き_失敗は直し方を出す(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(thresholds, "load", lambda: LINES)
    path, out = tmp_path / "a.vrm", tmp_path / "found" / "one"
    path.write_bytes(DATA)
    common = [str(path), "--out", str(out), "--fps", "25", "--every", "40"]
    assert tuning.main([*common, "--motion", "spin", "--budget", "3", "--population", "2"]) == 0
    shown = capfd.readouterr().out
    assert (out / "report.md").read_text(encoding="utf-8") == shown
    assert "動き: spin(25 fps、75 刻み)。種 0、予算 3、集団 2" in shown
    section = shown.split("## 感度の説明\n")[1]
    assert "試した設定 3 個から計算した(測れずに除いた設定 0 個)" in section
    drags = [line for line in section.splitlines() if "group0.drag_force" in line]
    assert len(drags) == 6
    assert all(line.endswith("| — | — | — | 未定 |") for line in drags)
    whole = opened((out / "patch.json").read_text(encoding="utf-8"))
    assert whole["schema"] == "yurecheck.tuning/1.0.0"
    assert whole["vrm_sha256"] == hashlib.sha256(DATA).hexdigest()
    for given, why in (
        ([*common, "--budget", "3", "--population", "3"], "NSGA-II が1世代も進まず"),
        ([str(tmp_path / "無い"), "--out", str(out)], "VRM のファイルを読めない"),
        ([*common, "--group", "tail"], "tail に当たる"),
        ([str(path), "--out", str(path / "x")], "結果を書けない"),
    ):
        assert tuning.main(given) == 1
        shown = capfd.readouterr().err
        assert why in shown
        assert "直し方: " in shown


def test_動きを書かなければ_2つの動きで測る(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(thresholds, "load", lambda: LINES)
    found = searched()
    kept: list[tuple[Bench, Plan]] = []

    def keep(given: Bench, plan: Plan) -> Tuned:
        kept.append((given, plan))
        return found

    monkeypatch.setattr(tuning, "search", keep)
    tuning.tune(HAIR, tuning.options(["a.vrm", "--out", "x", "--fps", "25", "--every", "40", "--seed", "5"]))
    ((given, plan),) = kept
    assert [shot.clip.name for shot in given.stage.shots] == ["head_turn", "step_stop"]
    assert [shot.looked for shot in given.stage.shots] == [(34, 74)] * 2
    assert plan == Plan(16, 5, 6)


def test_長さの違う列は対にしない() -> None:
    assert tuning.pairs([1, 2], ["a", "b"]) == [(1, "a"), (2, "b")]
    with pytest.raises(ValueError, match="shorter"):
        tuning.pairs([1, 2], ["a"])


def engine_command(command: Sequence[str]) -> None:
    runner.run(Path(command[-1]))


@cache
def plain_stage() -> Stage:
    clip = clips.clip(LOADED, "head_turn", 25, 3.0)
    return tuning.stage(LOADED, tuning.grouped(LOADED), [clip], SHORT, LINES)


def test_軌跡を返す評価器に差し替えられ_既定と同じ計算なら同じ値になる() -> None:
    taken = plain_stage().shots[0]
    asked: list[Avatar] = []

    def player(trial: Avatar, clip: Clip) -> tuning.Placed:
        asked.append(trial)
        return tuning.simulated(trial, clip)

    evaluator = tuning.played(player)
    assert evaluator(plain_stage(), LOADED, taken) == tuning.observed(plain_stage(), LOADED, taken)
    given = tuning.bench(plain_stage(), evaluator)
    values = {**knobs.named(given.space, knobs.original(given.space)), "group0.stiffness_scale": 2.0}
    given.measure(values)
    assert asked[-1] == tuning.applied(LOADED, plain_stage().groups, values)


def test_組の数と違う値を返す評価器は拒む() -> None:
    def silent(*given: Stage | Avatar | Shot) -> list[Reading]:
        assert len(given) == 3
        return []

    with pytest.raises(Rejected, match=r"値が 0 個で、組の 1 個と違う。直し方: "):
        tuning.bench(plain_stage(), silent)


def test_外部のコマンドで流した軌跡の値は_Pythonの計算とそろう(tmp_path: Path) -> None:
    evaluator = tuning.command_evaluator(DATA, ["engine"], tmp_path, Target("unity", "univrm"), engine_command)
    taken = plain_stage().shots[0]
    (own,) = evaluator(plain_stage(), LOADED, taken)
    (wanted,) = tuning.observed(plain_stage(), LOADED, taken)
    assert dataclasses.astuple(own) == pytest.approx(dataclasses.astuple(wanted), abs=1e-5)
    (home,) = tmp_path.iterdir()
    assert list((home / "assets").iterdir()) == []
    assert (home / "job.txt").is_file()
    with pytest.raises(Rejected, match=r"外部のコマンドが空。直し方: "):
        tuning.command_evaluator(DATA, [], tmp_path, Target("unity", "univrm"))


def test_計測不成立と非有限の候補は_別の理由で失敗にする(tmp_path: Path) -> None:
    taken = plain_stage().shots[0]
    silent = tuning.command_evaluator(DATA, ["engine"], tmp_path, Target("unity", "univrm"), lambda _: None)
    with pytest.raises(Rejected, match=r"^計測不成立で、設定の良否ではない: trace-unreadable.*直し方: "):
        silent(plain_stage(), LOADED, taken)
    seen = Observation("a", ())
    with pytest.raises(Rejected, match=r"^層① 非有限.*直し方: "):
        tuning.readings(plain_stage(), LOADED, seen)


def test_観測の値から_組ごとの最悪を集める() -> None:
    strands = (HAIR.strands[0], replace(HAIR.strands[0], name="b"))
    two = replace(staged(), groups=(Group("a", (0,)), Group("ab", (1,))), coverage=(1.0, 0.5))
    bad, good = Judgment("x", Outcome.FAIL, ""), Judgment("x", Outcome.PASS, "")
    first = Swung(0, "a", (bad, good), Sway(0.0, 0.03, 0.003, 0.3), None)
    second = Swung(1, "b", (bad, bad), Sway(0.0, 0.06, 0.006, 0.3), None)
    scores = Scores(Dent(0.03, 0, 0.2), Lift(0.015, 0.05), 0.3)
    seen = Observation("a", (), (good, bad), (first, second), None, scores)
    trial = replace(HAIR, strands=strands)
    one, other = tuning.readings(two, trial, seen)
    assert (one.failures, other.failures) == (2, 3)
    assert (one.swing, other.swing) == pytest.approx((0.1, 0.2))
    assert (one.flutter, other.flutter) == pytest.approx((0.01, 0.02))
    assert (one.penetration, one.lift, one.coverage, other.coverage) == pytest.approx((0.2, 0.05, 1.0, 0.5))
    assert one.load == pytest.approx(18.0 / 9.0)
    whole = replace(two, groups=(Group("all", (0, 1)),), coverage=(1.0,))
    (both,) = tuning.readings(whole, trial, seen)
    assert (both.failures, both.swing, both.flutter) == (4, pytest.approx(0.2), pytest.approx(0.02))
    deep = replace(seen, scores=replace(scores, dent=Dent(0.09, 0, 0.2)))
    assert tuning.readings(two, trial, deep)[0].penetration == pytest.approx(0.3)
    unlifted = replace(seen, scores=replace(scores, lift=None))
    brief = replace(seen, strands=(replace(first, sway=Sway(0.0, 0.03, None, 0.3)), second))
    for broken, why in ((unlifted, "静止の浮きを測れなかった"), (brief, "a のばたつきを測れなかった")):
        with pytest.raises(Rejected, match=f"{why}.*直し方: "):
            tuning.readings(two, trial, broken)


def test_外部のコマンドで_探索と比較表とパッチまで通る(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(thresholds, "load", lambda: LINES)
    monkeypatch.setenv("PYTHONPATH", str(Path(runner.__file__).parents[2]))
    path, out = tmp_path / "a.vrm", tmp_path / "out"
    path.write_bytes(DATA)
    command = f"'{Path(sys.executable).as_posix()}' -m yurecheck.synthetic.runner"
    common = [str(path), "--out", str(out), "--fps", "25", "--every", "40", "--motion", "head_turn"]
    given = [*common, "--budget", "3", "--population", "2", "--runner", command]
    assert tuning.main(given) == 0
    shown = capfd.readouterr().out
    assert "値は、unity の univrm を外部のコマンドで流した軌跡から測った" in shown
    assert "| 元の設定 | " in shown
    whole = opened((out / "patch.json").read_text(encoding="utf-8"))
    assert list(jsonvalue.member(whole, "candidates")) == ["NSGA-II", "乱択"]
    runs = list((out / "runs").iterdir())
    assert len(runs) >= 3
    assert all((home / "results" / home.name / "manifest.json").is_file() for home in runs)
    for extra, why in (
        (["--runner", "'"], "--runner を読めない"),
        (["--runner", ""], "外部のコマンドが空"),
        (["--runner", "yurecheck-none"], "コマンド yurecheck-none が無い"),
        (["--runner", command, "--tool", "kawaii"], "道具 kawaii は unity で動かない"),
    ):
        assert tuning.main([*common, "--budget", "3", "--population", "2", *extra]) == 1
        assert why in capfd.readouterr().err


def test_外部のコマンドを書かなければ_Pythonの計算を使う() -> None:
    plain = tuning.options(["a.vrm", "--out", "x"])
    assert (plain.runner, plain.engine, plain.tool) == (None, "unity", "univrm")
    assert tuning.external(DATA, plain) is tuning.observed
