import math
from collections.abc import Iterable
from pathlib import Path

import pytest
from yurecheck.engine import breakage, denting, filming, suite
from yurecheck.ext import arrays
from yurecheck.judge import thresholds
from yurecheck.metrics import breaking
from yurecheck.metrics.penetration import Dent
from yurecheck.render import drawing, movie
from yurecheck.render.drawing import Image
from yurecheck.synthetic import dress, humanoid, player
from yurecheck.trace import store
from yurecheck.trace.canonical import FRONT, LEFT, Vector
from yurecheck.trace.manifest import Rejected
from yurecheck.trace.store import Trace

LINES = thresholds.load()
CASES = {entry.name: entry for entry in suite.cases()}
BODY = arrays.of([[[-1.0, 0.0, -1.0], [1.0, 2.0, 1.0]], [[1.0, 0.0, -1.0], [3.0, 2.0, 1.0]]], "<f8")
CLOTH = arrays.of([[[-1.0, 2.0, -3.0], [1.0, 2.0, -5.0]], [[1.0, 2.0, -3.0], [3.0, 2.0, -5.0]]], "<f8")


def flow(directory: Path, name: str) -> Trace:
    entry = CASES[name]
    where = directory / "run" / "results" / name
    store.write(where, player.simulated(entry.job, player.spring_of(entry)))
    return store.read(where)


def pixel(image: Image, across: int, down: int) -> tuple[int, ...]:
    start = 3 * (down * image.width + across)
    return tuple(image.pixels[start : start + 3])


def test_寄りは最も深く食い込んだ点を中心に_その刻みの体の外側から見る() -> None:
    place: Vector = (5.0, 1.5, 0.0)
    camera = filming.closeup(BODY, CLOTH, Dent(0.1, 1, 0.5, place), 0.25)
    assert (camera.toward, camera.center, camera.tall_m) == (LEFT, place, 0.75)


def test_食い込みが無ければ寄りは揺れの面の通る範囲の中心() -> None:
    camera = filming.closeup(BODY, CLOTH, Dent(0.0, 0, 0.0), 0.25)
    assert camera.center == (1.0, 2.0, -4.0)
    assert camera.toward == (0.0, 0.0, -1.0)


def test_寄りの向きは水平_真上の点は正面から見る() -> None:
    assert drawing.outward((1.0, 2.0, 3.0), (4.0, 9.0, 7.0)) == pytest.approx((0.6, 0.0, 0.8))
    assert drawing.outward((1.0, 2.0, 3.0), (1.0, 9.0, 3.0)) == FRONT


def test_揺れの面の番号は体の頂点の後に続く_体の頂点を指さない() -> None:
    skin, hair = filming.parts(denting.BODY, dress.SPRING)
    assert skin.triangles == denting.BODY.triangles
    corners = {corner for triangle in hair.triangles for corner in triangle}
    assert corners == set(range(len(dress.BODY.vertices), len(dress.BODY.vertices) + len(dress.SPRING.vertices)))


def test_頂点の無い面の中心は求めない() -> None:
    with pytest.raises(Rejected, match="頂点が無い"):
        drawing.middle(arrays.rows(BODY, 0, 0))


def test_1刻みを1枚にし_4つの向きを横に並べる_寄りには食い込んだ面が写る(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(filming, "WIDTH", 32)
    monkeypatch.setattr(filming, "HEIGHT", 72)
    trace = flow(tmp_path, "univrm-deform")
    images = list(filming.film(trace, denting.BODY, dress.SPRING, LINES))
    assert len(images) == trace.manifest.frames
    assert {(image.width, image.height) for image in images} == {(128, 72)}
    skin, hair = (color[2] / color[0] for color in (filming.SKIN, filming.HAIR))
    worst = images[denting.dent(trace, denting.BODY, dress.SPRING, LINES).frame]
    for number in range(3):
        colors = [pixel(worst, 32 * number + across, down) for across in range(32) for down in range(72)]
        assert any(math.isclose(blue / red, skin, abs_tol=0.01) for red, _, blue in colors)
        assert pixel(worst, 32 * number, 0) == (237, 237, 237)
    close = [pixel(worst, 96 + across, down) for across in range(14, 18) for down in range(34, 38)]
    assert any(math.isclose(blue / red, wanted, abs_tol=0.02) for red, _, blue in close for wanted in (skin, hair))


def test_準備を使い回して描いた動画は_1枚ずつ準備から描いた絵と同じ(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(filming, "WIDTH", 32)
    monkeypatch.setattr(filming, "HEIGHT", 72)
    trace = flow(tmp_path, "univrm-rate-30")
    body, cloth = denting.BODY, dress.SPRING
    bodies, cloths = denting.worn(trace, body), denting.worn(trace, cloth)
    length = breaking.reach(trace, humanoid.SKELETON, breakage.PART)
    close = filming.closeup(bodies, cloths, denting.dent(trace, body, cloth, LINES), length)
    cameras = (*drawing.views(bodies, length, 32, 72), close)
    wanted = [
        drawing.beside(
            [
                drawing.draw(
                    arrays.join([arrays.frame(bodies, tick), arrays.frame(cloths, tick)]),
                    filming.parts(body, cloth),
                    camera,
                )
                for camera in cameras
            ]
        )
        for tick in range(trace.manifest.frames)
    ]
    assert len({image.pixels for image in wanted}) > 1
    assert list(filming.film(trace, body, cloth, LINES)) == wanted


def test_記録から動画を1本出す_刻みの速さは記録のもの(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    flow(tmp_path, "univrm-rate-30")
    told: list[tuple[int, str, Path]] = []

    def keep(images: Iterable[Image], rate: str, path: Path) -> None:
        told.append((len(list(images)), rate, path))

    monkeypatch.setattr(filming, "WIDTH", 16)
    monkeypatch.setattr(filming, "HEIGHT", 36)
    monkeypatch.setattr(movie, "write", keep)
    assert filming.main([str(tmp_path), "univrm-rate-30", "out.mp4"]) == 0
    assert told == [(suite.SHORT, "30/1", Path("out.mp4"))]


def test_使い方の誤りと無い実行と無い結果は_直し方を出して終わる(
    tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    assert filming.main([]) == 2
    assert "使い方: python -m yurecheck.engine.filming" in capfd.readouterr().err
    assert filming.main([str(tmp_path), "無い", "out.mp4"]) == 1
    assert "実行 無い が無い。直し方: 次のどれかを書く: loaded, off-sway" in capfd.readouterr().err
    assert filming.main([str(tmp_path), "univrm-deform", "out.mp4"]) == 1
    assert "目録を読めない" in capfd.readouterr().err
