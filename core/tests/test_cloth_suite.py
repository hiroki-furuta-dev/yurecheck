import hashlib
import math
import re
from dataclasses import replace
from pathlib import Path

import pytest
from yurecheck.assets import avatar, skeleton
from yurecheck.assets.rigid import Rigid, affine
from yurecheck.engine import cloth_suite, job, suite
from yurecheck.engine.cloth_suite import Cases, Shots
from yurecheck.engine.job import Tool
from yurecheck.engine.suite import Case
from yurecheck.ext import arrays, jsonvalue
from yurecheck.ext.arrays import Values
from yurecheck.ext.jsonvalue import Json
from yurecheck.judge import deform, thresholds
from yurecheck.metrics.cloth import Norm
from yurecheck.render.drawing import Image
from yurecheck.render.silhouette import DRAWN_BACK, Pair
from yurecheck.ruler.rot import IDENTITY
from yurecheck.synthetic import chain, cloth, scene
from yurecheck.synthetic.header import Engine
from yurecheck.trace import manifest, store, summary
from yurecheck.trace.manifest import Rejected
from yurecheck.trace.store import Recording, Trace
from yurecheck.trace.verdict import Finding, Judgment, Outcome

FRAMES, FPS = 30, 60
LINES = thresholds.load()
SHEET = cloth.sheet()
RESTS = [bone.rest_local for bone in chain.SKELETON.bones]
RENDER, SOLVER = cloth_suite.RENDER, cloth_suite.SOLVER
CHECKS = ("層① 布の非有限(yrcf)", "層① 布の伸び(yrcf)", "J09 粒子と表示の一致(yrcf)")


def hung(engine: Engine = "unity", late: int = 0, iterations: int = 30) -> Recording:
    return cloth.hanging(engine, FRAMES, FPS, SHEET, late=late, iterations=iterations)


def with_arrays(recording: Recording, **meshes: Values | None) -> Recording:
    given = {f"mesh/{kind}/yrcf": values for kind, values in meshes.items()}
    loaded = {name: values for name, values in {**recording.arrays, **given}.items() if values is not None}
    return replace(recording, arrays=loaded, summary=summary.count(loaded, recording.ticks))


def kept(directory: Path, recording: Recording) -> Trace:
    store.write(directory, recording)
    return cloth_suite.read(directory, LINES)


def broken() -> Recording:
    values = arrays.floats(hung().arrays[RENDER])
    values[9, 4, 1] = math.nan
    return with_arrays(hung(), render=values.astype("<f4"))


def outcome(found: tuple[Judgment, ...], name: str) -> Judgment:
    (entry,) = [entry for entry in found if entry.name == name]
    return entry


@pytest.fixture(scope="module")
def ran(tmp_path_factory: pytest.TempPathFactory) -> Path:
    directory = tmp_path_factory.mktemp("cloths")
    store.write(directory / "rigid", cloth.rigid("unity", FRAMES, FPS, SHEET))
    store.write(directory / "hanging", hung())
    store.write(directory / "delayed", hung(late=1))
    store.write(directory / "unity", hung())
    store.write(directory / "unreal", hung("unreal", iterations=20))
    return directory


@pytest.fixture(scope="module")
def cases(ran: Path) -> Cases:
    return cloth_suite.load(ran, LINES)


def test_正常な布の組は全項目合格し負の対照は遅れの刻みを報告する(cases: Cases) -> None:
    found = cloth_suite.judge(cases, LINES)
    assert [entry for entry in found.judgments if entry.outcome is not Outcome.PASS] == []
    assert len(found.judgments) == 8
    assert "表示が粒子より 1 刻み遅れて" in outcome(found.judgments, cloth_suite.CONTROL).detail
    assert found.passed
    assert "合格 8 / 8" in found.report
    assert "2つの布の比較: 合格" in found.report


def test_任意の実行が無くても剛体追従と落下だけで判定する(cases: Cases) -> None:
    found = cloth_suite.judge(Cases(cases.rigid, cases.hanging), LINES)
    assert (found.passed, found.comparison, len(found.judgments)) == (True, None, 7)


def test_1刻み遅れた布を本番の落下に渡せば照合が不合格になる(cases: Cases) -> None:
    assert cases.delayed is not None
    found = cloth_suite.judge(Cases(cases.rigid, cases.delayed), LINES)
    judged = outcome(found.judgments, f"hanging: {CHECKS[2]}")
    assert judged.outcome is Outcome.FAIL
    assert "表示が粒子より 1 刻み遅れて" in judged.detail
    assert not found.passed


@pytest.mark.parametrize("late", [0, 2])
def test_1刻みの遅れでない対照は不合格_照合の効きを確かめたことにしない(
    late: int, cases: Cases, tmp_path: Path
) -> None:
    found = cloth_suite.judge(replace(cases, delayed=kept(tmp_path, hung(late=late)), pair=None), LINES)
    judged = outcome(found.judgments, cloth_suite.CONTROL)
    assert judged.outcome is Outcome.FAIL
    assert "言い当てなかった" in judged.detail
    assert not found.passed


def test_遅れのほかに座標もずれた対照は不合格(tmp_path: Path) -> None:
    shifted = (arrays.floats(hung(late=1).arrays[RENDER]) + 0.01).astype("<f4")
    trace = kept(tmp_path, with_arrays(hung(), render=shifted))
    assert cloth_suite.control(trace, LINES).outcome is Outcome.FAIL


def test_伸びすぎた布は伸びだけが不合格になる(cases: Cases, tmp_path: Path) -> None:
    loose = kept(tmp_path, hung(iterations=1))
    found = cloth_suite.judge(Cases(cases.rigid, loose), LINES)
    failed = [entry.name for entry in found.judgments if entry.outcome is Outcome.FAIL]
    assert failed == [f"hanging: {CHECKS[1]}"]
    assert not found.passed


def test_根に付いていかない布は伸びが無くても剛体追従で不合格(tmp_path: Path) -> None:
    still = arrays.of([[list(point) for point in SHEET.points]] * FRAMES, "<f4")
    trace = kept(tmp_path, with_arrays(cloth.rigid("unity", FRAMES, FPS, SHEET), render=still))
    found = cloth_suite.rigid(trace, LINES)
    assert [entry.outcome for entry in found] == [Outcome.PASS, Outcome.PASS, Outcome.PASS, Outcome.FAIL]


def test_根の動かない実行では剛体追従を確かめられないので未観測(tmp_path: Path) -> None:
    trace = kept(tmp_path, cloth.rigid("unity", 1, FPS, SHEET))
    found = cloth_suite.follow(trace, LINES)
    assert found.outcome is Outcome.NOT_OBSERVED
    assert "根が大きく動く場面を流す" in found.detail


def test_道具を入れた実行は剛体追従の合格に数えない(cases: Cases) -> None:
    found = cloth_suite.judge(Cases(cases.hanging, cases.hanging), LINES)
    assert outcome(found.judgments, "rigid: P11 剛体追従").outcome is Outcome.NOT_APPLICABLE
    assert not found.passed


@pytest.mark.parametrize("missing", ["solver", "render"])
def test_欠けた配列は未観測で_破綻の不合格と区別する(missing: str, cases: Cases, tmp_path: Path) -> None:
    trace = kept(tmp_path, with_arrays(hung(), **{missing: None}))
    found = cloth_suite.judge(Cases(cases.rigid, trace, trace), LINES)
    for name in (f"hanging: {CHECKS[2]}", cloth_suite.CONTROL):
        judged = outcome(found.judgments, name)
        assert judged.outcome is Outcome.NOT_OBSERVED
        assert f"mesh/{missing}/yrcf が無い" in judged.detail
    assert Outcome.FAIL not in {entry.outcome for entry in found.judgments}
    assert not found.passed


def test_計測不成立の実行は全部未観測で_距離も出さない(cases: Cases) -> None:
    gone = replace(cases.hanging, findings=(Finding("tick-gap", "tick.jsonl:1", "抜け"),))
    assert {entry.outcome for entry in cloth_suite.moving(gone, LINES, 0.01)} == {Outcome.NOT_OBSERVED}
    assert cloth_suite.follow(gone, LINES).outcome is Outcome.NOT_OBSERVED
    found = cloth_suite.compare(cases.hanging, gone, LINES)
    assert (found.chamfers, found.passed) == ((), False)
    assert "| 双方向 Chamfer L1 | 未観測 |" in found.report
    assert "計測不成立(tick-gap)" in found.reason


def test_非有限の布は未観測でなく不合格で_ほかの項目は測らない(cases: Cases, tmp_path: Path) -> None:
    trace = kept(tmp_path, broken())
    found = cloth_suite.judge(Cases(trace, trace, trace), LINES)
    names = ("rigid: " + CHECKS[0], "hanging: " + CHECKS[0], cloth_suite.CONTROL)
    for name in names:
        judged = outcome(found.judgments, name)
        assert judged.outcome is Outcome.FAIL
        assert f"{RENDER} に 1 個" in judged.detail
    assert len(found.judgments) == 4
    compared = cloth_suite.compare(cases.hanging, trace, LINES)
    assert compared.chamfers == ()
    (row,) = [line for line in compared.report.splitlines() if line.startswith(f"| {CHECKS[1]} ")]
    assert "| 合格: " in row
    assert "| 未観測: 頂点に有限でない値があり" in row


def test_比較表は両側の判定と両向きの距離をmmで並べる(cases: Cases) -> None:
    assert cases.pair is not None
    found = cloth_suite.compare(*cases.pair, LINES)
    assert [chamfer.norm for chamfer in found.chamfers] == [Norm.L1, Norm.L2]
    assert all(chamfer.length_m == pytest.approx(0.2) for chamfer in found.chamfers)
    assert all(0.0 < chamfer.mean_m <= chamfer.most_m for chamfer in found.chamfers)
    lines = found.report.splitlines()
    assert lines[0] == "| 項目 | 左 | 右 |"
    assert [line.split(" | ")[0].removeprefix("| ") for line in lines[2:5]] == list(CHECKS)
    for chamfer, line in zip(found.chamfers, lines[8:10], strict=True):
        assert line == (
            f"| 双方向 Chamfer {chamfer.norm.name} | {chamfer.mean_m * 1000:.3g} | {chamfer.most_m * 1000:.3g} | "
            f"{chamfer.frame} | {chamfer.mean_ratio:.3g} |"
        )


def test_同じ布の比較は距離が0になり_平行移動した布は動かした量になる(cases: Cases, tmp_path: Path) -> None:
    same = cloth_suite.compare(cases.hanging, cases.hanging, LINES)
    assert [chamfer.most_m for chamfer in same.chamfers] == [0.0, 0.0]
    moved = {kind: arrays.floats(hung().arrays[f"mesh/{kind}/yrcf"]) for kind in ("solver", "render")}
    for values in moved.values():
        values[:, :, 0] += 0.001
    trace = kept(tmp_path, with_arrays(hung(), **{kind: values.astype("<f4") for kind, values in moved.items()}))
    found = cloth_suite.compare(cases.hanging, trace, LINES)
    assert [chamfer.mean_m for chamfer in found.chamfers] == pytest.approx([0.001, 0.001], abs=1e-6)


@pytest.mark.parametrize(("frames", "fps"), [(FRAMES - 1, FPS), (FRAMES, 30)])
def test_刻みの数か長さの違う布は比べない(frames: int, fps: int, cases: Cases, tmp_path: Path) -> None:
    other = kept(tmp_path, cloth.hanging("unity", frames, fps, SHEET))
    with pytest.raises(Rejected, match=r"刻みの数か長さが違う.*直し方: 同じ仕事"):
        cloth_suite.compare(cases.hanging, other, LINES)


def test_画面の画像を渡せば軌跡との重なりも判定する(cases: Cases) -> None:
    half = Image(2, 1, bytes((255, 0, 0, *DRAWN_BACK)))
    other = Image(2, 1, bytes((*DRAWN_BACK, 255, 0, 0)))
    for shot, wanted in ((half, Outcome.PASS), (other, Outcome.FAIL)):
        shots = Shots((Pair(0, shot, half),), DRAWN_BACK)
        found = cloth_suite.judge(Cases(cases.rigid, cases.hanging, shots=shots), LINES)
        assert outcome(found.judgments, "9.3 画面と軌跡の重なり").outcome is wanted
        assert found.passed is (wanted is Outcome.PASS)


def test_入口は合格で0_不合格と読めない入力で1_使い方の誤りで2(
    ran: Path, tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    assert cloth_suite.main(["judge", str(ran)]) == 0
    assert "合格 8 / 8" in capfd.readouterr().out
    assert cloth_suite.main(["compare", str(ran / "hanging"), str(ran / "unreal")]) == 0
    assert "| 双方向 Chamfer L2 |" in capfd.readouterr().out
    assert cloth_suite.main(["compare", str(ran / "hanging"), str(ran / "delayed")]) == 1
    assert "1 刻み遅れて" in capfd.readouterr().out
    assert cloth_suite.main(["judge", str(tmp_path)]) == 1
    assert "目録を読めない" in capfd.readouterr().err
    assert cloth_suite.main(["judge"]) == 2
    assert "使い方: " in capfd.readouterr().err


def test_両エンジンの組は両側がそろい名前とエンジンが合う時だけ読む(tmp_path: Path) -> None:
    store.write(tmp_path / "unity", hung())
    with pytest.raises(Rejected, match="両エンジンの組が unity だけ"):
        cloth_suite.engines(tmp_path, LINES)
    store.write(tmp_path / "unreal", hung())
    with pytest.raises(Rejected, match="unreal のフォルダに unity の軌跡がある"):
        cloth_suite.engines(tmp_path, LINES)


RIG = manifest.SCHEMAS.parent / "engines/ue/host/Plugins/Yurecheck/Source/Yurecheck/Private/ChaosClothRig.cpp"
PAIRS = [("unreal", Tool.CHAOS_CLOTH), ("unity", Tool.UNITY_CLOTH), ("unity", Tool.MAGICACLOTH2_MESH)]


def flowed(entry: Case, engine: Engine) -> Recording:
    made = cloth.hanging(engine, len(entry.job.ticks), entry.job.dt_den, SHEET)
    loaded = dict(made.arrays)
    poses = [
        [tick.poses[0], *(Rigid((row[0][3], row[1][3], row[2][3]), IDENTITY) for row in RESTS[1:])]
        for tick in entry.job.ticks
    ]
    nested = arrays.of([scene.nested([affine(pose) for pose in row]) for row in poses], "<f8")
    places = [
        [list(p) for p in skeleton.positions(skeleton.world(chain.PARENTS, [affine(q) for q in row]))] for row in poses
    ]
    loaded |= {"bones/primary": nested, "bones/final": nested, "bones/pos": arrays.of(places, "<f4")}
    if entry.job.tool is Tool.OFF:
        loaded = {name: values for name, values in loaded.items() if not name.startswith("mesh/")}
        for frame, row in enumerate(places):
            turned = [Rigid((x, y, z), IDENTITY) for x, y, z in row]
            loaded[f"check/body/{frame}"] = arrays.of(
                arrays.triples(deform.skinned(SHEET.mesh, chain.SKELETON, turned)), "<f4"
            )
    sections: dict[str, Json] = {"schema": made.header["schema"]}
    for name, members in entry.job.sections.items():
        given = jsonvalue.member(made.header, name)
        sections[name] = {**members, **{key: given[key] for key in suite.RECEIVED.get(name, ())}}
    ticks = [scene.tick_row(frame, entry.job.dt_den, [affine(pose) for pose in row]) for frame, row in enumerate(poses)]
    return Recording(sections, loaded, ticks, [], summary.count(loaded, ticks))


@pytest.mark.parametrize(("engine", "tool"), PAIRS)
def test_書いた布の仕事を流した軌跡は_そのまま布の判定に通る(
    engine: Engine, tool: Tool, tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    assert cloth_suite.main(["write", engine, str(tool), str(tmp_path)]) == 0
    found = {entry.name: entry for entry in cloth_suite.cases(engine, tool)}
    assert [(name, entry.job.tool) for name, entry in found.items()] == [("rigid", Tool.OFF), ("hanging", tool)]
    for name, entry in found.items():
        made = entry.job
        assert (tmp_path / "jobs" / f"{name}.job").read_text(encoding="utf-8") == job.text(made)
        asset = (tmp_path / "assets" / made.asset_file).read_bytes()
        assert hashlib.sha256(asset).hexdigest() == made.asset_sha256 == made.sections["asset"]["sha256"]
        assert made.sections["engine"]["name"] == engine
        assert made.sections["run"]["run_id"] == suite.run_id(made)
        assert made.sections["counts"]["cloth_vertices"] == 20
        assert made.sections["asset"]["id"] == chain.SKELETON.asset_id
        assert (made.dt_num, made.dt_den, len(made.ticks), made.chain) == (1, 60, 60, ())
        assert [(bone.name, bone.parent) for bone in made.bones] == [
            (bone.name, bone.parent) for bone in chain.SKELETON.bones
        ]
        assert not any(tick.knobs for tick in made.ticks)
        store.write(tmp_path / "results" / name, flowed(entry, engine))
    assert cloth_suite.main(["judge", str(tmp_path / "results")]) == 0
    assert "合格 7 / 7" in capfd.readouterr().out


def test_布の仕事の素材は_受け口が名前で引く骨と布を持つVRMで_骨も布も合成の布と同じ場所にある() -> None:
    rigid, hanging = cloth_suite.cases("unreal", Tool.CHAOS_CLOTH)
    assert rigid.asset == hanging.asset
    found = avatar.load(rigid.asset)
    nodes = {node.name: node for node in found.nodes}
    for bone in chain.SKELETON.bones:
        assert affine(nodes[bone.name].rest) == bone.rest_local
        above = nodes[bone.name].parent
        assert (found.nodes[above].name if above >= 0 else None) == (
            chain.SKELETON.bones[bone.parent].name if bone.parent >= 0 else None
        )
    (strand,) = found.strands
    assert {(joint.stiffness, joint.gravity_power, joint.drag_force) for joint in strand.chain.joints} == {
        (1.0, 0.0, 0.4)
    }
    assert [found.nodes[index].name for index in strand.bones] == ["chain0", "chain1", "chain2"]
    swayed = [tick.poses[0].position for tick in rigid.job.ticks]
    assert swayed == [(0.05 * suite.wave(frame / 60), 1.0, 0.0) for frame in range(60)]
    (worn,) = found.worn
    assert (worn.mesh, "yrcf" in nodes) == ("yrcf", True)
    assert arrays.numbers(worn.points) == pytest.approx([axis for point in SHEET.points for axis in point])
    assert list(arrays.numbers(worn.joints)) == [0, 1, 2, 3] * len(SHEET.points)
    assert list(arrays.numbers(worn.weights)) == [1, 0, 0, 0] * len(SHEET.points)
    assert list(arrays.numbers(worn.triangles)) == [corner for face in SHEET.mesh.triangles for corner in face]
    assert set(hanging.job.ticks[0].poses) == {0}
    assert affine(hanging.job.ticks[0].poses[0]) == chain.SKELETON.bones[0].rest_local


def test_ChaosClothRigの布の定数は_合成の布と同じ() -> None:
    text = RIG.read_text(encoding="utf-8")
    written = {str(found[1]): str(found[2]) for found in re.finditer(r"constexpr [^=;]*?(\w+) = ([^;]+);", text)}
    assert written["CLOTH"] == f'"{cloth.ID}"' == '"yrcf"'
    across, down = int(written["ACROSS"]), int(written["DOWN"])
    assert cloth.sheet(across, down, float(written["SPACING_M"])) == cloth_suite.SHEET
    assert float(written["HEIGHT_M"]) == cloth.HEIGHT_M == chain.SKELETON.bones[0].rest_local[1][3]
    assert float(written["GRAVITY_CM"]) == pytest.approx(cloth.GRAVITY[1] * 100.0)
    assert "index == 0 || index == ACROSS - 1 ? 0.0F : LOOSE_CM" in text
    assert cloth_suite.SHEET.pins == (0, across - 1)
    (entry,) = [entry for entry in cloth_suite.cases("unreal", Tool.CHAOS_CLOTH) if entry.name == "hanging"]
    assert entry.job.sections["counts"]["cloth_vertices"] == across * down


def test_動かないエンジンと道具の組の布の仕事は書かない(tmp_path: Path, capfd: pytest.CaptureFixture[str]) -> None:
    for engine, word, problem in (
        ("unity", "chaos_cloth", "布の約束の試験に無い組: unity chaos_cloth。直し方: "),
        ("unreal", "magicacloth2_mesh", "布の約束の試験に無い組: unreal magicacloth2_mesh。"),
        ("unity", "off", "布の約束の試験に無い組: unity off。"),
        ("unity", "silk", "知らない道具: silk。直し方: "),
    ):
        assert cloth_suite.main(["write", engine, word, str(tmp_path / "bad")]) == 1
        assert problem in capfd.readouterr().err
    assert not (tmp_path / "bad").exists()


def test_読み戻した布の頂点は_道具を切って全部の刻みがそろう時だけ表示の布に数える(tmp_path: Path) -> None:
    rigid, hanging = cloth_suite.cases("unity", Tool.UNITY_CLOTH)
    good = flowed(rigid, "unity")
    assert RENDER in kept(tmp_path / "good", good).arrays
    gone = {name: values for name, values in good.arrays.items() if name != "check/body/59"}
    short = replace(good, arrays=gone, summary=summary.count(gone, good.ticks))
    assert RENDER not in kept(tmp_path / "short", short).arrays
    checks = {name: values for name, values in good.arrays.items() if name.startswith("check/")}
    made = flowed(hanging, "unity")
    drawn = {**good.arrays, RENDER: made.arrays[RENDER]}
    both = kept(tmp_path / "both", replace(good, arrays=drawn, summary=summary.count(drawn, good.ticks)))
    assert arrays.same_bits(both.arrays[RENDER], made.arrays[RENDER])
    bare = {name: values for name, values in {**made.arrays, **checks}.items() if name != RENDER}
    tooled = replace(made, arrays=bare, summary=summary.count(bare, made.ticks))
    assert RENDER not in kept(tmp_path / "tooled", tooled).arrays
