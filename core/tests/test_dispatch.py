import hashlib
import json
import math
import sys
from collections.abc import Mapping, Sequence
from dataclasses import replace
from functools import cache
from pathlib import Path

import pytest
from yurecheck.assets import avatar, casing, clips, gltf, patch, variants, vrm
from yurecheck.assets.census import Counts
from yurecheck.assets.clips import Clip
from yurecheck.assets.swinging import Tick
from yurecheck.engine import denting, dispatch, job, overrides, preview
from yurecheck.engine.dispatch import Observation, Order, Plan, Sample, Target
from yurecheck.experiment.ledger import HOMES, Axis, Cross, Engine, Familiarity, Ledger, Origin
from yurecheck.ext import arrays, jsonvalue
from yurecheck.ext.jsonvalue import Json
from yurecheck.judge import standards, thresholds
from yurecheck.judge.thresholds import Thresholds
from yurecheck.ruler.bone import Joint, Rigid
from yurecheck.ruler.rot import IDENTITY
from yurecheck.synthetic import dress, humanoid, runner
from yurecheck.trace import store, summary
from yurecheck.trace.manifest import Rejected
from yurecheck.trace.store import Recording
from yurecheck.trace.tags import Tag
from yurecheck.trace.verdict import Outcome, Status

PLAIN = dress.glb(0.25, 0.5, 0.4)
UNITY = Target("unity", "univrm")
LEDGER = thresholds.load()
LINES = Thresholds({**LEDGER.entries, denting.SPACING: replace(LEDGER.entries[denting.SPACING], value=0.03)})
ROOT = humanoid.CHAIN[0]


def sprung(changes: Mapping[str, Json]) -> bytes:
    text = dict(reversed(gltf.chunks(PLAIN)))[vrm.JSON_CHUNK].decode("utf-8")
    return patch.packed(PLAIN, patch.rewritten(text, {**patch.springs(PLAIN), **changes}))


def collided() -> bytes:
    (spring,) = jsonvalue.tables(patch.springs(PLAIN), "springs")
    return sprung(
        {
            "colliders": [
                {"node": 1, "shape": {"sphere": {"offset": [0.0, 0.2, 0.0], "radius": 0.1}}},
                {"node": 0, "shape": {"sphere": {"radius": 0.05}}},
            ],
            "colliderGroups": [{"colliders": [0, 1]}],
            "springs": [{**spring, "colliderGroups": [0]}],
        }
    )


def order(motion: str = "head_turn", target: Target = UNITY, variant: str = "default") -> Order:
    return Order(target, motion, variant, fps=25, seconds=3.0)


def emitted(directory: Path, wanted: Order, data: bytes = PLAIN) -> Plan:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "a.vrm"
    path.write_bytes(data)
    return dispatch.emit(path, directory / "work", wanted)


@cache
def prepared(variant: str = "default", tool: str = "univrm") -> Plan:
    trial = variants.applied(avatar.load(PLAIN), variant)
    return dispatch.prepare(PLAIN, trial, clips.clip(trial, "head_turn", 25, 3.0), Target("unity", tool))


@cache
def answered(tool: str = "univrm") -> Recording:
    plan = prepared("default", tool)
    return runner.recorded(plan.found, runner.parsed(job.text(plan.job)))


def altered(found: Recording, name: str, frame: int, column: int, shift: float) -> Recording:
    values = arrays.floats(found.arrays[name])
    values[frame, column] += shift
    loaded = {**found.arrays, name: values}
    return replace(found, arrays=loaded, summary=summary.count(kept(loaded), found.ticks))


def kept(loaded: Mapping[str, arrays.Values]) -> Mapping[str, arrays.Values]:
    return {
        name: arrays.view(arrays.block(values, "<f4")) if name in ("bones/pos", "bones/rot") else values
        for name, values in loaded.items()
    }


def seen(directory: Path, found: Recording, tool: str = "univrm") -> Observation:
    store.write(directory, found)
    return dispatch.collect(directory, prepared("default", tool), lines=LINES)


def codes(found: Observation) -> set[str]:
    return {finding.code for finding in found.findings}


def test_書き出した仕事は_受け口の読む場所にあり_形式の決まりと同じ文になる(tmp_path: Path) -> None:
    plan = emitted(tmp_path, order())
    work = tmp_path / "work"
    text = (work / "job.txt").read_text(encoding="utf-8")
    assert text == job.text(plan.job)
    assert text.startswith("yurecheck.job/1.1.0\n")
    assert [path.name for path in (work / "jobs").iterdir()] == [f"{plan.name}.job"]
    assert (work / "jobs" / f"{plan.name}.job").read_bytes() == (work / "job.txt").read_bytes()
    assert (work / "assets" / plan.job.asset_file).read_bytes() == PLAIN
    assert plan.job.asset_sha256 == hashlib.sha256(PLAIN).hexdigest()
    assert (plan.job.tool, plan.job.dt_num, plan.job.dt_den) == (job.Tool.UNIVRM, 1, 25)
    assert plan.name == plan.run_id[:16]
    whole = jsonvalue.member({"a": jsonvalue.parse((work / "dispatch.json").read_text(encoding="utf-8"))}, "a")
    assert (whole["run_id"], whole["engine"], whole["tool"]) == (plan.run_id, "unity", "univrm")
    assert whole["frame_tags"] == [int(mark) for mark in clips.marked(25, 3.0)]
    base = jsonvalue.member(whole, "manifest")
    assert jsonvalue.member(base, "tick")["frames"] == 75
    assert jsonvalue.member(base, "receiver") == {"name": "yurecheck-unity"}
    assert jsonvalue.member(base, "asset")["height_m"] == pytest.approx(0.75)
    assert jsonvalue.member(base, "counts")["parts"] == 1


def test_最初の刻みは全部の骨_後の刻みは動いた骨と揺れの骨だけを書く() -> None:
    first, *rest = prepared().job.ticks
    assert set(first.poses) == set(range(len(prepared().found.nodes)))
    assert set(rest[0].poses) == set(humanoid.CHAIN)
    turning = next(tick for tick, mark in zip(rest, prepared().clip.marks[1:], strict=True) if mark is Tag.MOVE)
    assert set(turning.poses) == {avatar.load(PLAIN).humanoid["head"], *humanoid.CHAIN}


def test_同じ条件の仕事は同じ番号と同じファイル_条件が変われば番号も変わる(tmp_path: Path) -> None:
    first, again = (emitted(tmp_path / name, order()) for name in ("a", "b"))
    assert first.run_id == again.run_id
    for name in ("job.txt", "dispatch.json", f"assets/{first.job.asset_file}"):
        assert (tmp_path / "a" / "work" / name).read_bytes() == (tmp_path / "b" / "work" / name).read_bytes()
    assert emitted(tmp_path / "a", order()).run_id == first.run_id
    base = order()
    others = [
        order("spin"),
        order(variant="stiff"),
        order(target=Target("unity", "univrm", 1)),
        order(target=Target("unity", "reference")),
        order(target=Target("unreal", "reference")),
        order(target=Target("unity", "none")),
        order(target=Target("unreal", "kawaii")),
        replace(base, fps=30),
        replace(base, seconds=3.5),
        replace(base, values={"group0.stiffness_scale": 2.0}),
    ]
    made = [emitted(tmp_path / f"c{index}", other).run_id for index, other in enumerate(others)]
    assert len({first.run_id, *made}) == len(others) + 1


def test_区間の印だけが違う動きも_別の番号になる() -> None:
    clip = prepared().clip
    other = replace(clip, marks=(Tag.IDLE,) * len(clip.marks))
    assert dispatch.prepare(PLAIN, prepared().found, other, UNITY).run_id != prepared().run_id


def test_目録の下書きは_道具とエンジンの欄を持つ() -> None:
    found = {
        (engine, tool): dispatch.prepare(PLAIN, prepared().found, prepared().clip, Target(engine, tool)).job
        for engine, tool in (("unity", "none"), ("unreal", "reference"), ("unity", "univrm"), ("unreal", "kawaii"))
    }
    rows = [
        (
            str(one.tool),
            one.sections["tool"]["name"],
            one.sections["tool"]["enabled"],
            one.sections["tool"]["determinism"],
            one.sections["tool"]["cross_engine_comparable"],
        )
        for one in found.values()
    ]
    assert rows == [
        ("off", "none", False, "deterministic", True),
        ("reference", "reference", True, "deterministic", True),
        ("univrm", "univrm", True, "deterministic", False),
        ("kawaii", "kawaii", True, "tolerance", False),
    ]
    assert [one.sections["engine"]["name"] for one in found.values()] == ["unity", "unreal", "unity", "unreal"]
    assert [bool(one.chain) for one in found.values()] == [False, True, False, True]
    reference = found["unreal", "reference"]
    assert [entry.bone for entry in reference.chain] == list(humanoid.CHAIN)
    assert reference.chain[0].joint.stiffness == 0.25


@pytest.mark.parametrize("variant", list(variants.VARIANTS))
def test_変種は_書き出したVRMの揺れの設定に入る(tmp_path: Path, variant: str) -> None:
    data = collided()
    plan = emitted(tmp_path, order(variant=variant), data)
    asset = (tmp_path / "work" / "assets" / plan.job.asset_file).read_bytes()
    wanted = variants.applied(avatar.load(data), variant)
    assert avatar.load(asset).strands == wanted.strands
    assert plan.changed == (variant != "default")
    config = plan.job.sections["config"]
    assert config["origin"] == ("yurecheck" if plan.changed else "default")
    assert jsonvalue.member(config, "requested")["variant"] == variant


def test_つまみの上書きは_書いた値だけを変えて_VRMに入る(tmp_path: Path) -> None:
    data = collided()
    values = {"group0.stiffness_scale": 2.0, "colliders.radius_scale": 1.2}
    plan = emitted(tmp_path, replace(order(), values=values), data)
    (strand,), (before,) = avatar.load(plan.asset).strands, avatar.load(data).strands
    assert [joint.stiffness for joint in strand.chain.joints] == [0.5, 0.5, 0.5, 0.25]
    assert [joint.drag_force for joint in strand.chain.joints] == [joint.drag_force for joint in before.chain.joints]
    assert [hit.shape.radius for hit in strand.hits] == pytest.approx([0.12, 0.06])
    assert jsonvalue.member(plan.job.sections["config"], "requested") == {"variant": "default", **values}
    named = replace(order(), values={"group0.stiffness_scale": 2.0}, groups=("無い",))
    for bad, why in (
        (replace(order(), values={"group0.stiffness_scale": 9.0}), "範囲 0.25〜4.0 の外"),
        (replace(order(), values={"group0.nothing": 1.0}), "つまみの名前が宣言と違う"),
        (named, "無い に当たる"),
    ):
        with pytest.raises(Rejected, match=why):
            emitted(tmp_path / "bad", bad, data)


def test_書かないつまみは_元の設定のまま() -> None:
    found = avatar.load(PLAIN)
    assert overrides.overridden(found, (), {}) == found


def test_VRMに書けない設定の体は拒む() -> None:
    data = collided()
    found = avatar.load(data)
    (strand,) = found.strands
    shorter = replace(strand.chain, joints=strand.chain.joints[:-1])
    (first, *_), gravity = strand.chain.joints, (0.0, 0.0, 1.0)
    leaning = replace(strand.chain, joints=(replace(first, gravity_dir=gravity), *strand.chain.joints[1:]))
    for strands in (
        (strand, strand),
        (replace(strand, hits=strand.hits[:1]),),
        (replace(strand, chain=shorter),),
        (replace(strand, chain=leaning),),
    ):
        with pytest.raises(Rejected, match=r"渡した揺れの設定にならない。直し方: "):
            dispatch.baked(data, replace(found, strands=strands))
    assert dispatch.baked(data, found) == data


@pytest.mark.parametrize(
    ("engine", "tool", "seed", "why"),
    [
        ("godot", "univrm", 0, "エンジン godot が無い"),
        ("unity", "physx", 0, "道具 physx が無い"),
        ("unity", "kawaii", 0, "道具 kawaii は unity で動かない。直し方: エンジンを unreal"),
        ("unreal", "univrm", 0, "道具 univrm は unreal で動かない。直し方: エンジンを unity"),
        ("unity", "univrm", -1, "種 -1 が負"),
    ],
)
def test_無いエンジンと道具と_動かない組は拒む(engine: str, tool: str, seed: int, why: str) -> None:
    with pytest.raises(Rejected, match=why) as caught:
        Target(engine, tool, seed)
    assert "直し方: " in str(caught.value)


def test_無い動きと変種と_範囲の外のfpsと_無いVRMは拒む(tmp_path: Path) -> None:
    for bad, why in (
        (order("fly"), "動き fly が無い"),
        (order(variant="soft"), "変種 soft が無い"),
        (replace(order(), fps=0), "1秒の刻み 0 が 10〜240 の外"),
        (replace(order(), fps=9), "1秒の刻み 9 が 10〜240 の外"),
        (replace(order(), fps=241), "1秒の刻み 241 が 10〜240 の外"),
        (replace(order(), seconds=2.0), "長さ 2.0 秒では、動きと収まりの区間が残らない"),
    ):
        with pytest.raises(Rejected, match=f"^{why}.*直し方: "):
            emitted(tmp_path, bad)
    assert not (tmp_path / "work").exists()
    for rate in (10, 240):
        dispatch.checked_rate(rate)
    with pytest.raises(Rejected, match=r"VRM のファイルを読めない.*直し方: "):
        dispatch.emit(tmp_path / "無い", tmp_path / "work", order())


def resting(count: int = 2) -> list[Tick]:
    return [Tick([node.rest for node in avatar.load(PLAIN).nodes])] * count


def test_刻みの列をそのまま渡せて_リセットの印も運ぶ(tmp_path: Path) -> None:
    still = resting()
    ticks = [*still, replace(still[0], reset=True)]
    plan = emitted(tmp_path, replace(order(), motion=ticks))
    assert (plan.clip.name, plan.clip.fps, plan.clip.marks) == ("custom", 25, (Tag.MOVE,) * 3)
    assert [tick.reset for tick in plan.job.ticks] == [False, False, True]
    named = Clip("own", 50, tuple(ticks), (Tag.IDLE,) * 3)
    assert emitted(tmp_path / "b", replace(order(), motion=named)).clip == named


def test_模擬の受け口は_リセットの刻みで揺れを始めからやり直す() -> None:
    clip = prepared().clip
    ticks = [*clip.ticks, replace(clip.ticks[0], reset=True)]
    ending = Clip("again", 25, tuple(ticks), (*clip.marks, Tag.IDLE))
    plan = dispatch.prepare(PLAIN, prepared().found, ending, UNITY)
    found = runner.recorded(plan.found, runner.parsed(job.text(plan.job)))
    assert [number for number, tick in enumerate(found.ticks) if tick["reset"]] == [0, 75]
    first, before, last = (arrays.numbers(arrays.frame(found.arrays["bones/pos"], index)) for index in (0, 74, 75))
    assert last == first != before


def test_流せない刻みは拒む() -> None:
    found, (tick, _) = prepared().found, resting()
    broken = Tick([Rigid((math.nan, 0.0, 0.0), IDENTITY), *tick.poses[1:]])
    bent = Tick([Rigid((0.0, 0.0, 1.0), IDENTITY) if index == ROOT else pose for index, pose in enumerate(tick.poses)])
    for clip, why in (
        (Clip("a", 25, (), ()), "刻みが 0"),
        (Clip("a", 25, (tick,), ()), "区間の印が 0"),
        (Clip("a", 25, (Tick(tick.poses[1:]),), (Tag.MOVE,)), "刻み 0 の姿勢が .* 個で、節の .* 個と違う"),
        (Clip("a", 25, (tick, broken), (Tag.MOVE,) * 2), "刻み 1 に有限でない数"),
        (Clip("a", 25, (tick, bent), (Tag.MOVE,) * 2), "刻み 1 が、揺れの鎖の骨 chain0 を動かしている"),
        (Clip("a", 5, (tick,), (Tag.MOVE,)), "1秒の刻み 5 が"),
    ):
        with pytest.raises(Rejected, match=why):
            dispatch.prepare(PLAIN, found, clip, UNITY)


def test_参照の道具は_当たり判定の無い鎖1本だけを受け付ける(tmp_path: Path) -> None:
    target = Target("unity", "reference")
    data = collided()
    with pytest.raises(Rejected, match=r"^参照の道具は.*当たり判定 2 個.*直し方: "):
        emitted(tmp_path, order(target=target), data)
    assert emitted(tmp_path, order(target=target, variant="no_colliders"), data).job.chain
    (spring,) = jsonvalue.tables(patch.springs(PLAIN), "springs")
    for changed in ({"springs": [spring, spring]}, {"springs": [{**spring, "center": 0}]}):
        with pytest.raises(Rejected, match=r"^参照の道具は"):
            emitted(tmp_path, order(target=target), sprung(changed))


def test_揺れる鎖が無い体と_親の無い鎖は拒む() -> None:
    found = prepared().found
    with pytest.raises(Rejected, match=r"長さのある揺れの鎖が無い。直し方: "):
        dispatch.swinging_strands(replace(found, strands=()), UNITY)
    rootless = replace(found, strands=(replace(found.strands[0], bones=(0,)),))
    with pytest.raises(Rejected, match=r"根元に親が無い。直し方: "):
        dispatch.swinging_strands(rootless, UNITY)
    hanging = replace(found, strands=(replace(found.strands[0], bones=(1,)),))
    assert (found.nodes[1].parent, dispatch.swinging_strands(hanging, UNITY)) == (0, (0,))


def test_1つのフォルダに2つの仕事は置かず_書けない場所は拒む(tmp_path: Path) -> None:
    emitted(tmp_path, order())
    with pytest.raises(Rejected, match=r"別の仕事 .*\.job がある。直し方: "):
        emitted(tmp_path, order("spin"))
    (tmp_path / "file").write_bytes(b"")
    with pytest.raises(Rejected, match=r"仕事を書けない.*直し方: "):
        dispatch.write(prepared(), tmp_path / "file")


def test_流した軌跡から_3つの層をまとめて測る(tmp_path: Path) -> None:
    found = seen(tmp_path, answered())
    assert (found.status, found.findings, found.broken) == (Status.ESTABLISHED, (), Outcome.PASS)
    assert [judgment.name for judgment in found.judgments] == [
        "層① 非有限",
        "層① 骨の伸び",
        "層① 発散の変位(chain)",
        "層① 発散の速さ(chain)",
    ]
    assert found.official is not None
    assert (found.official.tool, found.official.counts) == (
        standards.Tool.UNIVRM,
        Counts(1, 4, 0, 0),
    )
    (strand,) = found.strands
    assert strand.sway is not None
    assert strand.sway.length_m == pytest.approx(0.3)
    assert strand.sway.swing_m > 0.01
    assert strand.sway.flutter_m is not None
    assert strand.settling is not None
    (settling,) = strand.settling
    assert settling.frame == prepared().clip.marks.index(Tag.SETTLE)
    assert found.scores is not None
    assert found.scores.length_m == pytest.approx(0.3)
    assert found.scores.lift is not None
    assert found.scores.lift.ratio == pytest.approx(found.scores.lift.high_m / 0.3)


def test_測る刻みと評価殻は_渡したものを使う(tmp_path: Path) -> None:
    store.write(tmp_path, answered())
    plan = prepared()
    assert dispatch.sampled(plan) == Sample((4, 14, 24, 34, 44, 54, 64, 74), (14, 44, 74))
    with pytest.raises(Rejected, match=r"測る間隔 0 が正でない。直し方: "):
        dispatch.sampled(plan, 0)
    case, cloth = casing.built(plan.found)
    only = dispatch.collect(tmp_path, plan, case.cover, cloth, Sample((74,), (30,)), LINES)
    assert only.scores is not None
    assert only.scores.lift is None
    assert only.scores.dent.frame == 74
    assert dispatch.collect(tmp_path, plan, case.cover, cloth, lines=LINES) == seen(tmp_path, answered())
    count = sum(arrays.shape(piece.points)[0] for piece in plan.found.worn)
    for sources, sound in ((((count - 1,),), True), (((count,),), False)):
        cover = replace(cloth, sources=sources)
        if sound:
            assert dispatch.covering("面", cover, cloth, count) == cover
        else:
            with pytest.raises(Rejected, match=r"に無い頂点を指す。直し方: "):
                dispatch.collect(tmp_path, plan, None, cover, lines=LINES)


@pytest.mark.parametrize(("pull", "sunk"), [([0.0, -0.6, 0.8], True), ([0.0, 1.0, 0.0], False)])
def test_貫通と浮きは_プレビューと同じ値になり_渡した面だけを測る(
    tmp_path: Path, pull: list[float], sunk: bool
) -> None:
    (spring,) = jsonvalue.tables(patch.springs(PLAIN), "springs")
    pushed = [{**joint, "gravityPower": 2.0, "gravityDir": pull} for joint in jsonvalue.tables(spring, "joints")]
    data = sprung({"springs": [{**spring, "joints": pushed}]})
    trial = avatar.load(data)
    plan = dispatch.prepare(data, trial, clips.clip(trial, "head_turn", 25, 3.0), UNITY)
    results = dispatch.flow(plan, tmp_path, ("engine",), simulate)
    shot = preview.take(trial, plan.clip)
    looked, idle = (4, 39, 74), (4, 74)
    found = dispatch.collect(results, plan, sample=Sample(looked, idle), lines=LINES).scores
    assert found is not None
    assert found.lift is not None

    def shown(frames: Sequence[int]) -> preview.Scores:
        picks = list(frames)
        marks = tuple(plan.clip.marks[index] for index in picks)
        part = replace(
            shot, bodies=shot.bodies[picks], cloths=shot.cloths[picks], rigids=shot.rigids[picks], marks=marks
        )
        return preview.measure(part, 1, 1, LINES)

    dent, lift = shown(looked).dent, shown(idle).lift
    assert lift is not None
    assert (dent.deepest_m if sunk else lift.high_m) > 0.01
    assert (found.dent.deepest_m, found.dent.share) == pytest.approx((dent.deepest_m, dent.share), abs=1e-5)
    assert found.dent.frame == looked[dent.frame]
    assert (found.lift.high_m, found.lift.ratio) == pytest.approx((lift.high_m, lift.ratio), abs=1e-5)
    _, cloth = casing.built(trial)
    part = replace(cloth, triangles=cloth.triangles[:2])
    smaller = dispatch.collect(results, plan, None, part, Sample(looked, idle), LINES).scores
    assert smaller is not None
    assert smaller.lift is not None
    assert (smaller.dent.deepest_m, smaller.lift.high_m) != (found.dent.deepest_m, found.lift.high_m)


def test_道具を切った軌跡は_層1を適用外にし_揺れは0(tmp_path: Path) -> None:
    found = seen(tmp_path, answered("none"), "none")
    assert (found.status, found.broken, found.official) == (Status.ESTABLISHED, Outcome.NOT_APPLICABLE, None)
    (strand,) = found.strands
    assert strand.sway is not None
    assert strand.sway.swing_m < 1e-6


def test_外の基準の無い道具は_数だけを出す() -> None:
    plan = dispatch.prepare(PLAIN, prepared().found, prepared().clip, Target("unreal", "kawaii"))
    found = dispatch.official(plan)
    assert found is not None
    assert [judgment.outcome for judgment in found.judgments] == [Outcome.NOT_APPLICABLE]


def test_NaNの軌跡は_計測は成立し_層1の不合格になり_層3は測らない(tmp_path: Path) -> None:
    found = seen(tmp_path, altered(answered(), "bones/pos", 40, humanoid.CHAIN[2], math.nan))
    assert (found.status, found.broken) == (Status.ESTABLISHED, Outcome.FAIL)
    assert found.scores is None
    assert [(strand.sway, strand.settling) for strand in found.strands] == [(None, None)]


def test_伸びた骨は_層1の不合格になり_層3も測る(tmp_path: Path) -> None:
    found = seen(tmp_path, altered(answered(), "bones/pos", 40, humanoid.CHAIN[3], 0.05))
    assert (found.status, found.broken) == (Status.ESTABLISHED, Outcome.FAIL)
    assert found.scores is not None


def test_壊れた軌跡は_破綻でなく_計測不成立になる(tmp_path: Path) -> None:
    good = answered()
    store.write(tmp_path / "cut", good)
    (tmp_path / "cut" / "bones" / "pos.npy").write_bytes(b"")
    cut = dispatch.collect(tmp_path / "cut", prepared(), lines=LINES)
    none = dispatch.collect(tmp_path / "none", prepared(), lines=LINES)
    moved = seen(tmp_path / "moved", altered(good, "bones/pos", 40, 1, 0.01))
    given = seen(tmp_path / "given", altered(good, "bones/primary", 40, ROOT, 0.01))
    turned = seen(tmp_path / "turned", altered(good, "bones/rot", 40, 1, 0.5))
    assert "array-sha256" in codes(cut)
    assert (codes(none), codes(moved), codes(turned)) == (
        {"trace-unreadable"},
        {"pose-mismatch"},
        {"rotation-length"},
    )
    assert "pose-mismatch" in codes(given)
    for found in (cut, none, moved, given, turned):
        assert (found.status, found.broken) == (Status.NOT_ESTABLISHED, Outcome.NOT_OBSERVED)
        assert (found.judgments, found.scores, found.official) == ((), None, None)
    (finding,) = moved.findings
    assert (finding.where, "刻み 40 の spine" in finding.detail) == ("bones/pos", True)


def test_別の仕事の軌跡と_骨の足りない軌跡は_計測不成立になる(tmp_path: Path) -> None:
    store.write(tmp_path / "other", answered("none"))
    other = dispatch.collect(tmp_path / "other", prepared(), lines=LINES)
    assert codes(other) == {"job-mismatch"}
    assert [finding.detail.split("が仕事と違う")[0] for finding in other.findings] == ["run_id", "道具の有無"]
    good = answered()
    names = ("bones/primary", "bones/final", "bones/pos", "bones/rot")
    fewer = {
        name: arrays.columns(rows, tuple(range(5))) if name in names else rows for name, rows in good.arrays.items()
    }
    small = seen(tmp_path / "small", replace(good, arrays=fewer, summary=summary.count(fewer, good.ticks)))
    assert [(finding.code, finding.where) for finding in small.findings] == [("asset-mismatch", name) for name in names]


def test_動かない骨は_揺れの鎖とその先を除いた骨() -> None:
    fixed = dispatch.fixed_bones(prepared().found)
    assert not set(fixed) & set(humanoid.CHAIN)
    assert len(fixed) == len(prepared().found.nodes) - 4
    found = prepared().found
    cut = replace(found, strands=(replace(found.strands[0], bones=humanoid.CHAIN[:2]),))
    assert dispatch.fixed_bones(cut) == fixed


def test_観測を台帳の行にできる(tmp_path: Path) -> None:
    found = seen(tmp_path, answered())
    row = dispatch.entry(prepared(), found, "合成", Familiarity.KNOWN)
    made = row.condition
    assert (row.axis, row.cross, made.fps, made.seed) == (Axis.D_TOOLS_IN_ENGINE, None, 25, 0)
    assert (made.runtime.engine, made.instrument.tool, made.instrument.enabled) == (
        Engine.UNITY,
        standards.Tool.UNIVRM,
        True,
    )
    assert (made.config.origin, made.body.sha256) == (Origin.DEFAULT, hashlib.sha256(PLAIN).hexdigest())
    assert made.config.sha256 == patch.settings_sha256(PLAIN)
    assert Ledger((row,)).accounts.executions == 1
    off = seen(tmp_path / "off", answered("none"), "none")
    control = dispatch.entry(
        prepared("default", "none"), off, "合成", Familiarity.KNOWN, Axis.E_CROSS_ENGINE, Cross.E0_PRIMARY
    )
    assert not control.condition.instrument.enabled
    stiff = prepared("stiff")
    for plan, given in ((stiff, found), (prepared(), dispatch.collect(tmp_path / "無い", prepared(), lines=LINES))):
        with pytest.raises(Rejected, match=r"計測が成立していないか、別の仕事.*直し方: "):
            dispatch.entry(plan, given, "合成", Familiarity.KNOWN)
    store.write(tmp_path / "stiff", runner.recorded(stiff.found, runner.parsed(job.text(stiff.job))))
    changed = dispatch.collect(tmp_path / "stiff", stiff, lines=LINES)
    assert dispatch.entry(stiff, changed, "合成", Familiarity.KNOWN).condition.config.origin is Origin.YURECHECK


def simulate(command: Sequence[str]) -> None:
    runner.run(Path(command[-1]))


def test_仕事を書いてコマンドを呼び_前の結果を残さない(tmp_path: Path) -> None:
    asked: list[Sequence[str]] = []

    def noted(command: Sequence[str]) -> None:
        asked.append(command)
        simulate(command)

    results = dispatch.flow(prepared(), tmp_path, ("tool", "-x"), noted)
    assert asked == [("tool", "-x", str(tmp_path.resolve()))]
    assert results == tmp_path.resolve() / "results" / prepared().name
    assert dispatch.collect(results, prepared(), lines=LINES).status is Status.ESTABLISHED
    dispatch.flow(prepared(), tmp_path, ("tool",), lambda _: None)
    assert codes(dispatch.collect(results, prepared(), lines=LINES)) == {"trace-unreadable"}


@pytest.mark.parametrize(
    ("wanted", "requested"),
    [
        (order(), {"variant": "default"}),
        (order(variant="stiff"), {"variant": "stiff"}),
        (
            replace(order(), values={"group0.stiffness_scale": 2.0, "colliders.radius_scale": 1.2}),
            {"variant": "default", "group0.stiffness_scale": 2.0, "colliders.radius_scale": 1.2},
        ),
        (
            replace(order(variant="stiff"), groups=("cha",), values={"group0.drag_force": 0.5}),
            {"variant": "stiff", "group0": "cha", "group0.drag_force": 0.5},
        ),
    ],
)
def test_書き出した仕事を流した軌跡は_目録のスキーマを通り_3つの層を測れる(
    tmp_path: Path, wanted: Order, requested: Mapping[str, Json]
) -> None:
    plan = emitted(tmp_path, wanted, collided())
    results = dispatch.flow(plan, tmp_path / "work", ("engine",), simulate)
    found = dispatch.collect(results, plan, lines=LINES)
    assert (found.status, found.findings, found.broken) == (Status.ESTABLISHED, (), Outcome.PASS)
    assert found.manifest is not None
    assert jsonvalue.member(jsonvalue.member(found.manifest.raw, "config"), "requested") == requested
    assert found.official is not None
    assert found.official.counts == Counts(1, 4, 2, 8)
    assert found.scores is not None
    assert found.scores.lift is not None
    (strand,) = found.strands
    assert strand.sway is not None
    assert strand.sway.swing_m > 0.0


def test_コマンドの失敗は_受け口の残した理由を付けて出す(tmp_path: Path) -> None:
    def fail(command: Sequence[str]) -> None:
        (Path(command[-1]) / "failures.txt").write_text("骨 head が 2 本ある", encoding="utf-8")
        raise Rejected("終了コード 1")

    with pytest.raises(Rejected, match=r"を流せない: 終了コード 1\n骨 head が 2 本ある$"):
        dispatch.flow(prepared(), tmp_path, ("tool",), fail)


def test_外部のコマンドを実行し_失敗と時間切れと無いコマンドを拒む(tmp_path: Path) -> None:
    write = "import pathlib, sys; pathlib.Path(sys.argv[1]).write_text('x')"
    dispatch.execute((sys.executable, "-I", "-c", write, str(tmp_path / "made")))
    assert (tmp_path / "made").read_text(encoding="utf-8") == "x"
    with pytest.raises(Rejected, match=r"終了コード 3 で失敗した。直し方: .*\nwhy$"):
        dispatch.execute((sys.executable, "-I", "-c", "import sys; sys.stderr.write('why'); sys.exit(3)"))
    with pytest.raises(Rejected, match=r"最後まで流せない.*直し方: "):
        dispatch.execute((sys.executable, "-I", "-c", "import time; time.sleep(30)"), 0.2)
    with pytest.raises(Rejected, match=r"コマンド yurecheck-none が無い。直し方: "):
        dispatch.execute(("yurecheck-none",))


def test_模擬の受け口は_仕事のファイルだけから動き_違う版と素材を拒む(
    tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    given = runner.parsed(job.text(prepared().job))
    assert json.loads(json.dumps(given.sections)) == json.loads(json.dumps(prepared().job.sections))
    assert given.bones == [node.name for node in prepared().found.nodes]
    with pytest.raises(Rejected, match=r"仕事の版が違う: other。直し方: "):
        runner.parsed("other\n")
    with pytest.raises(Rejected, match=r"知らない行がある: odd。直し方: "):
        runner.parsed(f"{job.FORMAT}\nodd 1\n")
    dispatch.write(prepared(), tmp_path)
    assert runner.main([str(tmp_path)]) == 0
    assert dispatch.collect(prepared().results(tmp_path), prepared(), lines=LINES).broken is Outcome.PASS
    (tmp_path / "assets" / prepared().job.asset_file).write_bytes(dress.glb(0.5, 0.5, 0.4))
    assert runner.main([str(tmp_path)]) == 1
    assert "素材が仕事" in capfd.readouterr().err
    assert runner.main([]) == 2


NEW_GEARS = (
    ("magicacloth2_bone", "unity", standards.Tool.MAGICA_CLOTH_2),
    ("magicacloth2_mesh", "unity", standards.Tool.MAGICA_CLOTH_2),
    ("anim_dynamics", "unreal", standards.Tool.ANIM_DYNAMICS),
    ("chaos_cloth", "unreal", standards.Tool.CHAOS_CLOTH),
    ("chiffon", "unreal", standards.Tool.CHIFFON),
    ("physbone", "unity", standards.Tool.PHYSBONE),
)


def planned(tool: str, engine: str, data: bytes = PLAIN, variant: str = "default") -> Plan:
    trial = variants.applied(avatar.load(data), variant)
    return dispatch.prepare(data, trial, prepared().clip, Target(engine, tool))


@pytest.mark.parametrize(("tool", "engine", "judged"), NEW_GEARS)
def test_追加の道具は_動くエンジンでだけ仕事になり_比較に入れない印が付く(
    tool: str, engine: str, judged: standards.Tool
) -> None:
    plan = planned(tool, engine)
    assert (str(plan.job.tool), plan.target.gear.judged) == (tool, judged)
    assert plan.target.gear.homes == HOMES[judged] == {Engine(engine)}
    row = plan.job.sections["tool"]
    assert (row["name"], row["enabled"], row["determinism"], row["cross_engine_comparable"]) == (
        tool,
        True,
        "tolerance",
        False,
    )
    assert job.text(plan.job)
    found = dispatch.official(plan)
    assert found is not None
    assert found.tool is judged
    assert [judgment.outcome for judgment in found.judgments] == [
        Outcome.NOT_OBSERVED if tool == "physbone" else Outcome.NOT_APPLICABLE
    ]
    other = "unity" if engine == "unreal" else "unreal"
    with pytest.raises(Rejected, match=r"PhysBone を.*J50" if tool == "physbone" else f"{tool} は {other} で動かない"):
        Target(other, tool)


def test_PhysBoneの観測は軸Eの行にできない(tmp_path: Path) -> None:
    plan = planned("physbone", "unity")
    store.write(tmp_path, runner.recorded(plan.found, runner.parsed(job.text(plan.job))))
    found = dispatch.collect(tmp_path, plan, lines=LINES)
    assert dispatch.entry(plan, found, "合成", Familiarity.KNOWN).condition.instrument.tool is standards.Tool.PHYSBONE
    with pytest.raises(Rejected, match=r"PhysBone を軸 Eの比較に"):
        dispatch.entry(plan, found, "合成", Familiarity.KNOWN, Axis.E_CROSS_ENGINE, Cross.E3_ACROSS_TOOLS)


OTHERS: Mapping[str, Json] = {
    "stiffness": 0.75,
    "gravityPower": 0.25,
    "gravityDir": [0.0, 0.0, 1.0],
    "dragForce": 0.125,
}


SINGLE_SETTING = (("anim_dynamics", "unreal"), ("kawaii", "unreal"), ("magicacloth2_bone", "unity"))


def uneven(place: int, changes: Mapping[str, Json]) -> bytes:
    (spring,) = jsonvalue.tables(patch.springs(PLAIN), "springs")
    joints = [
        {**joint, **changes} if index == place else joint
        for index, joint in enumerate(jsonvalue.tables(spring, "joints"))
    ]
    return sprung({"springs": [{**spring, "joints": joints}]})


@pytest.mark.parametrize("tool", ["anim_dynamics", "kawaii"])
def test_鎖はAnimDynamicsとKawaiiに_つまみはMagicaClothに_末端まで同じ設定で渡す(tool: str) -> None:
    data = uneven(3, OTHERS)
    chained, magica = planned(tool, "unreal", data).job, planned("magicacloth2_bone", "unity", data).job
    assert [entry.bone for entry in chained.chain] == list(humanoid.CHAIN)
    given = [(one.stiffness, one.gravity_power, one.gravity_dir, one.drag_force) for _, one in knobbed(chained)]
    assert given == [(0.25, 0.5, (0.0, -1.0, 0.0), 0.4)] * 4
    assert [entry.joint.translation for entry in chained.chain] == [
        joint.translation for joint in avatar.load(data).strands[0].chain.joints
    ]
    assert not any(tick.knobs for tick in chained.ticks)
    assert magica.ticks[0].knobs == dict(knobbed(chained))
    assert not any(tick.knobs for tick in magica.ticks[1:])
    assert magica.chain == ()
    plain = planned("reference", "unreal", data).job
    assert [entry.joint.stiffness for entry in plain.chain] == [0.25, 0.25, 0.25, 0.75]


def knobbed(found: job.Job) -> list[tuple[int, Joint]]:
    return [(entry.bone, entry.joint) for entry in found.chain]


@pytest.mark.parametrize("key", list(OTHERS))
def test_鎖の途中で設定が1つでも違えば_1組しか持てない道具は拒む(key: str) -> None:
    for tool, engine in SINGLE_SETTING:
        with pytest.raises(Rejected, match=r"^揺れの鎖 chain の関節ごとに剛性・重力・減衰が違う.*直し方: "):
            planned(tool, engine, uneven(1, {key: OTHERS[key]}))


def test_1組しか持てない道具は_渡せない当たり判定と中心を拒み_鎖1本だけなのはMagicaClothのほか() -> None:
    (spring,) = jsonvalue.tables(patch.springs(PLAIN), "springs")
    for tool, engine in SINGLE_SETTING:
        for data, count in ((collided(), 2), (sprung({"springs": [{**spring, "center": 0}]}), 0)):
            with pytest.raises(Rejected, match=f"^{tool} の受け口は.*当たり判定 {count} 個.*直し方: "):
                planned(tool, engine, data)
        assert planned(tool, engine, collided(), "no_colliders").job.ticks
    twice = replace(prepared().found, strands=prepared().found.strands * 2)
    for tool in ("anim_dynamics", "kawaii"):
        with pytest.raises(Rejected, match=rf"^{tool} は、枝分かれの無い鎖を1本だけ動かす\(鎖 2 本\)。直し方: "):
            dispatch.swinging_strands(twice, Target("unreal", tool))
    assert dispatch.swinging_strands(twice, Target("unity", "magicacloth2_bone")) == (0, 1)
