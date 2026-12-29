import math
from collections.abc import Iterable
from dataclasses import replace
from functools import cache
from pathlib import Path

import pytest
from yurecheck.assets import avatar, casing, clips, swinging, variants
from yurecheck.assets.clips import Clip
from yurecheck.engine import filming, preview
from yurecheck.engine.preview import Scores, Take
from yurecheck.ext import arrays
from yurecheck.judge import thresholds
from yurecheck.metrics.lifting import Lift
from yurecheck.metrics.penetration import Dent
from yurecheck.render import drawing, movie
from yurecheck.render.drawing import Image
from yurecheck.ruler import bone
from yurecheck.ruler.bone import Rigid
from yurecheck.synthetic import dress
from yurecheck.trace.manifest import Rejected
from yurecheck.trace.tags import Tag

LINES = thresholds.load()
DATA = dress.glb(0.25, 0.5, 0.4)
FOUND = avatar.load(DATA)
NOTHING = Dent(0.0, 0, 0.0)


@cache
def taken(motion: str, variant: str) -> Take:
    found = variants.applied(FOUND, variant)
    return preview.take(found, clips.clip(found, motion, 10, 5.0))


@pytest.mark.parametrize("motion", clips.MOTIONS)
def test_揺れの設定が違っても_正面と側面と背面の画角は同じ(motion: str) -> None:
    placed = [preview.cameras(taken(motion, variant), NOTHING)[:3] for variant in variants.VARIANTS]
    assert all(cameras == placed[0] for cameras in placed)
    shots = [taken(motion, variant) for variant in ("stiff", "loose")]
    assert arrays.gap(shots[0].cloths, shots[1].cloths)[0] > 1e-3


def test_体の頂点が揺れの骨に少し付いていても画角は変わらない() -> None:
    body = FOUND.worn[0]
    count = arrays.shape(body.weights)[0]
    mixed = replace(
        body,
        joints=arrays.of([[2.0, 21.0, 0.0, 0.0]] * count, "<i8"),
        weights=arrays.of([[0.6, 0.4, 0.0, 0.0]] * count, "<f8"),
    )
    found = replace(FOUND, worn=(mixed, FOUND.worn[1]))
    clip = clips.clip(found, "spin", 10, 5.0)
    shots = [preview.take(variants.applied(found, name), clip) for name in ("stiff", "loose")]
    assert arrays.gap(shots[0].bodies, shots[1].bodies)[0] > 1e-3
    first, second = (preview.cameras(shot, NOTHING)[:3] for shot in shots)
    assert first == second


def test_画角は揺れの無い体の通る範囲の全部を入れる_余白は鎖の長さ() -> None:
    shot = taken("step_stop", "default")
    assert shot.length_m == pytest.approx(0.3)
    whole = drawing.views(shot.bodies, shot.length_m, filming.WIDTH, filming.HEIGHT)
    for camera, wanted in zip(preview.cameras(shot, NOTHING), whole, strict=False):
        assert (camera.toward, camera.width, camera.height) == (wanted.toward, wanted.width, wanted.height)
        assert camera.center == pytest.approx(wanted.center)
        assert camera.tall_m == pytest.approx(wanted.tall_m)


def test_頂点は揺らした姿勢のもの_一次姿勢の面は揺れの無い姿勢のもの() -> None:
    clip = clips.clip(FOUND, "head_turn", 10, 5.0)
    shot = taken("head_turn", "default")
    case, cloth = casing.built(FOUND)
    assert (shot.body.rest, shot.body.triangles) == (case.cover.rest, case.cover.triangles)
    assert (shot.cloth.rest, shot.cloth.triangles, shot.marks, shot.fps) == (
        cloth.rest,
        cloth.triangles,
        clip.marks,
        10,
    )
    frames = swinging.run(FOUND, clip.ticks, 0.1)
    index = clip.marks.index(Tag.SETTLE) - 3
    swung = casing.gathered(FOUND, frames[index].placed)
    still = casing.gathered(FOUND, avatar.world(FOUND, clip.ticks[index].poses))
    assert arrays.same_bits(arrays.frame(shot.bodies, index), casing.followed(case.cover, swung))
    assert arrays.same_bits(arrays.frame(shot.cloths, index), casing.followed(cloth, swung))
    assert arrays.same_bits(arrays.frame(shot.rigids, index), casing.followed(cloth, still))
    assert arrays.gap(shot.rigids, shot.cloths)[0] > 1e-3
    assert arrays.shape(shot.cloths)[0] == len(clip.ticks)


def shoved() -> Take:
    shot = taken("hop", "stiff")
    cloths = shot.rigids.copy()
    cloths[42] += (0.0, -0.3, 0.15)
    cloths[45:48] += (0.0, 0.0, -0.05)
    return replace(shot, cloths=cloths)


def test_間隔を空けて測っても刻みの番号は元の番号で答える() -> None:
    shot = shoved()
    assert shot.marks[42] is Tag.IDLE
    found = preview.measure(shot, 7, 45, LINES)
    assert found.dent.frame == 42
    assert found.dent.deepest_m > 0.05
    assert (found.every, found.idle_every) == (7, 45)
    assert preview.measure(shot, 5, 45, LINES).dent.deepest_m < 0.001


def test_浮きは一次姿勢の面と比べ_静止の刻みだけで測る() -> None:
    shot = shoved()
    found = preview.measure(shot, 50, 45, LINES).lift
    assert found is not None
    assert found.high_m == pytest.approx(0.05, abs=0.002)
    assert found.ratio == pytest.approx(found.high_m / 0.3)
    still = replace(shot, marks=(Tag.MOVE,) * len(shot.marks))
    assert preview.measure(still, 50, 45, LINES).lift is None


@pytest.mark.parametrize(("every", "idle_every"), [(0, 1), (1, 0)])
def test_正でない間隔は拒む(every: int, idle_every: int) -> None:
    with pytest.raises(Rejected, match="正でない数がある。直し方: "):
        preview.measure(shoved(), every, idle_every, LINES)


def test_間隔1でも測れる() -> None:
    shot = shoved()
    short = replace(
        shot, bodies=shot.bodies[41:44], cloths=shot.cloths[41:44], rigids=shot.rigids[41:44], marks=shot.marks[41:44]
    )
    found = preview.measure(short, 1, 1, LINES)
    assert found.dent.frame == 1
    assert found.lift is not None


def test_報告は値と刻みと区間と_測った間隔を書く() -> None:
    shot = shoved()
    text = preview.report(shot, Scores(Dent(0.0123, 42, 0.25), Lift(0.05, 0.5), 7, 45))
    assert "最も深い食い込み: 12.3 mm(刻み 42、IDLE)" in text
    assert "食い込んだ面積 × 時間: 25 %" in text
    assert "静止の浮き: 50 mm(0.5)" in text
    assert "全 50 刻みのうち、貫通は 7 刻みごと、浮きは 45 刻みごと" in text
    assert "静止の刻みを測っていない" in preview.report(shot, Scores(NOTHING, None, 7, 45))


def test_動画は4つの向きを並べ_体の後ろに揺れの面を描く(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(filming, "WIDTH", 32)
    monkeypatch.setattr(filming, "HEIGHT", 72)
    shot = taken("step_stop", "default")
    images = list(preview.film(shot, NOTHING))
    assert len(images) == 50
    assert {(image.width, image.height) for image in images} == {(128, 72)}
    skin, hair = (color[2] / color[0] for color in (filming.SKIN, filming.HAIR))
    for number in range(4):
        shades = [
            blue / red
            for row in range(72)
            for red, _, blue in (images[0].pixels[3 * (128 * row + 32 * number + x) :][:3] for x in range(32))
        ]
        near = {
            name
            for name, shade in (("skin", skin), ("hair", hair))
            for s in shades
            if math.isclose(s, shade, abs_tol=0.01)
        }
        assert "hair" in near
        assert "skin" in near or number == 3
    assert images[0] != images[20]


def test_最も長い鎖の長さを部位の長さにする() -> None:
    strand = FOUND.strands[0]
    joints = strand.chain.joints
    short = replace(strand, bones=strand.bones[:2], chain=replace(strand.chain, joints=joints[:2]))
    assert preview.longest(replace(FOUND, strands=(short, strand, short))) == pytest.approx(0.3)


def test_頂点の無い体の範囲は求めない() -> None:
    with pytest.raises(Rejected, match="体の頂点が無い。直し方: "):
        preview.extent(arrays.of([], "<f8"))


def small(monkeypatch: pytest.MonkeyPatch) -> list[tuple[int, str, Path]]:
    told: list[tuple[int, str, Path]] = []
    whole = clips.clip

    def brief(found: avatar.Avatar, name: str) -> Clip:
        return whole(found, name, 10, 3.0)

    def keep(images: Iterable[Image], rate: str, path: Path) -> None:
        told.append((len(list(images)), rate, path))

    monkeypatch.setattr(clips, "clip", brief)
    monkeypatch.setattr(movie, "write", keep)
    monkeypatch.setattr(filming, "WIDTH", 16)
    monkeypatch.setattr(filming, "HEIGHT", 36)
    return told


@pytest.mark.parametrize(("given", "every", "idle_every"), [((), 10, 30), (("5",), 5, 30), (("5", "3"), 5, 3)])
def test_VRMと動きと変種から_値の報告と動画を1本出す(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
    given: tuple[str, ...],
    every: int,
    idle_every: int,
) -> None:
    told = small(monkeypatch)
    path = tmp_path / "a.vrm"
    path.write_bytes(DATA)
    assert preview.main([str(path), "spin", "loose", "out.mp4", *given]) == 0
    assert told == [(30, "10/1", Path("out.mp4"))]
    shown = capfd.readouterr().out
    assert f"貫通は {every} 刻みごと、浮きは {idle_every} 刻みごと" in shown
    assert "最も深い食い込み: " in shown


def test_使い方の誤りと読めないファイルと無い名前は_直し方を出して終わる(
    tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "a.vrm"
    path.write_bytes(DATA)
    for given in ([], ["a", "b", "c"], ["a", "b", "c", "d", "x"], ["a", "b", "c", "d", "1", "2", "3"]):
        assert preview.main(given) == 2
        shown = capfd.readouterr().err
        assert "使い方: python -m yurecheck.engine.preview <VRM のファイル> <動き> <変種> <動画のファイル>" in shown
        assert "変種: default, stiff, loose, no_colliders" in shown
    for given, why in (
        ([str(tmp_path / "無い"), "spin", "loose"], "VRM のファイルを読めない"),
        ([str(path), "jump", "loose"], "動き jump が無い"),
        ([str(path), "spin", "soft"], "変種 soft が無い"),
    ):
        assert preview.main([*given, "out.mp4"]) == 1
        assert why in capfd.readouterr().err


def test_一次姿勢は渡した姿勢のまま_揺れの骨だけが動く() -> None:
    clip = clips.clip(FOUND, "spin", 10, 5.0)
    swaying = set(FOUND.strands[0].bones)
    for tick, frame in zip(clip.ticks, swinging.run(FOUND, clip.ticks, 0.1), strict=True):
        kept: list[tuple[Rigid, Rigid]] = [
            (one, other)
            for index, (one, other) in enumerate(zip(tick.poses, frame.poses, strict=True))
            if index not in swaying
        ]
        assert all(one == other for one, other in kept)


def test_揺れの値は鎖の付け根の骨から見たずれ_体ごとの回転を揺れに数えない() -> None:
    clip = clips.clip(FOUND, "spin", 10, 5.0)
    shot = taken("spin", "default")
    strand = FOUND.strands[0]
    parent = FOUND.nodes[strand.bones[0]].parent
    index = clip.marks.index(Tag.SETTLE) - 3
    placed = swinging.run(FOUND, clip.ticks, 0.1)[index].placed
    still = avatar.world(FOUND, clip.ticks[index].poses)
    wanted = [
        one - other
        for number in strand.bones
        for one, other in zip(
            bone.to_local(still[parent], placed[number].position),
            bone.to_local(still[parent], still[number].position),
            strict=True,
        )
    ]
    assert max(map(abs, wanted)) > 1e-3
    assert arrays.numbers(arrays.frame(shot.swings, index)) == pytest.approx(wanted, abs=1e-12)
    offset: Rigid = Rigid((0.0, 0.0, 0.0), (0.0, 0.6, 0.0, 0.8))
    turned = [[bone.under(offset, pose) for pose in poses] for poses in (still, placed)]
    before, after = (swinging.swings(FOUND, still, placed), swinging.swings(FOUND, *turned))
    for one, other in zip(before, after, strict=True):
        assert one == pytest.approx(other, abs=1e-12)
    root = replace(strand, bones=(0,), chain=replace(strand.chain, joints=strand.chain.joints[:1]))
    assert swinging.swings(replace(FOUND, strands=(root,)), [bone.WORLD], [offset]) == [(0.0, 0.0, 0.0)]
    moved = Rigid((1.0, 2.0, 3.0), offset.rotation)
    assert swinging.swings(replace(FOUND, strands=(root,)), [bone.WORLD], [moved]) == [(1.0, 2.0, 3.0)]


def test_揺れの大きさとばたつきを_動画と同じ刻みから測る() -> None:
    shot = taken("step_stop", "loose")
    steps = [[[0.03, 0.0, 0.0], [0.002 * (-1.0) ** tick, 0.0, 0.0]] for tick in range(60)]
    found = preview.sway(replace(shot, swings=arrays.of(steps, "<f8"), fps=60), LINES)
    assert found.offset_m == pytest.approx(0.03)
    assert found.swing_m == pytest.approx(0.002)
    assert found.flutter_m is not None
    assert found.flutter_m > 0.0015
    assert found.length_m == shot.length_m
    assert preview.sway(shot, LINES).flutter_m is None
    assert preview.sway(shot, LINES).swing_m > preview.sway(taken("step_stop", "stiff"), LINES).swing_m
