import pytest
from yurecheck.ext import arrays
from yurecheck.judge import thresholds
from yurecheck.render import drawing, silhouette
from yurecheck.render.drawing import Camera, Image, Part
from yurecheck.render.silhouette import Pair
from yurecheck.synthetic import cloth
from yurecheck.trace.manifest import Rejected
from yurecheck.trace.verdict import Outcome

LINES = thresholds.load()
BLACK = (0, 0, 0)
GRAY = silhouette.DRAWN_BACK
SHEET = cloth.sheet()
FRONT_CAMERA = Camera((0.0, 0.0, 1.0), (0.0, 0.95, 0.0), 0.4, 64, 64)
POINTS = arrays.frame(cloth.hanging("unity", 15, 60, SHEET).arrays["mesh/render/yrcf"], 14)


def drawn(shift_m: float = 0.0) -> Image:
    shifted = arrays.floats(POINTS)
    shifted[:, 0] += shift_m
    return drawing.draw(shifted, [Part(SHEET.mesh.triangles, (0.8, 0.2, 0.2))], FRONT_CAMERA)


def strip(first: int, last: int, back: tuple[int, int, int] = BLACK, width: int = 100) -> Image:
    return Image(width, 1, b"".join(bytes((200, 10, 10) if first <= x < last else back) for x in range(width)))


def test_同じ画像の重なりは1で合格する() -> None:
    image = drawn()
    assert silhouette.iou(image, image, GRAY) == 1.0
    found = silhouette.aligned([Pair(3, image, image), Pair(9, image.pixels, image)], GRAY, LINES)
    assert found.outcome is Outcome.PASS
    assert "最小 1.0000、平均 1.0000(線は 0.98)" in found.detail


def test_背景の色が違っても前景の形だけを比べる() -> None:
    assert silhouette.iou(strip(20, 60), strip(20, 60, GRAY), BLACK) == 1.0
    assert silhouette.iou(strip(20, 60), strip(20, 60), BLACK) == pytest.approx(0.4)
    assert silhouette.iou(strip(20, 60), strip(20, 60), BLACK, BLACK) == 1.0


def test_重なりは共通の画素を合わせた画素で割る() -> None:
    assert silhouette.iou(strip(10, 50), strip(20, 60, GRAY), BLACK) == 30 / 50
    assert silhouette.iou(strip(0, 10), strip(50, 60, GRAY), BLACK) == 0.0


def test_背景からの差が小さい画素は前景に数えない() -> None:
    near = Image(3, 1, bytes((8, 8, 8, 9, 0, 0, 0, 0, 9)))
    assert silhouette.iou(near, strip(0, 3, GRAY, 3), BLACK) == pytest.approx(2 / 3)


def test_少しずらした画像は線を下回り刻みを名指しする() -> None:
    image = drawn()
    moved = drawn(0.0125)
    value = silhouette.iou(moved, image, GRAY)
    assert value is not None
    assert 0.5 < value < 0.98
    found = silhouette.aligned([Pair(0, image, image), Pair(30, moved, image)], GRAY, LINES)
    assert found.outcome is Outcome.FAIL
    assert f"線を下回るのは 1 刻み(刻み 30 が {value:.4f})" in found.detail
    assert "書き出しの時点や書いた骨が画面とずれている" in found.detail


def test_最小と平均は刻みごとの値から出し線ちょうどは合格する() -> None:
    pairs = [Pair(0, strip(0, 100), strip(0, 100, GRAY)), Pair(5, strip(0, 98), strip(0, 100, GRAY))]
    found = silhouette.overlaps(pairs, BLACK)
    assert found.each == ((0, 1.0), (5, 0.98))
    assert (found.lowest, found.mean) == (0.98, pytest.approx(0.99))
    assert silhouette.aligned(pairs, BLACK, LINES).outcome is Outcome.PASS
    worse = [*pairs, Pair(6, strip(0, 97), strip(0, 100, GRAY))]
    assert silhouette.aligned(worse, BLACK, LINES).outcome is Outcome.FAIL


def test_大きさの違う画像は拒む() -> None:
    with pytest.raises(Rejected, match=r"画像の大きさが違う\(エンジン 50x1、軌跡 100x1\)。直し方: "):
        silhouette.iou(strip(0, 10, width=50), strip(0, 10), BLACK)


@pytest.mark.parametrize("shot", [b"\x00" * 299, b"", Image(100, 1, b"\x00" * 400), Image(0, 0, b"")])
def test_幅と高さに合わないバイト列は拒む(shot: Image | bytes) -> None:
    with pytest.raises(Rejected, match=r"エンジンの画像が \d+ バイトで.*直し方: 1 画素 3 バイト"):
        silhouette.iou(shot, strip(0, 10), BLACK)


def test_両方に前景が無ければ重なりを決めない_1とも0とも言わない() -> None:
    empty = strip(0, 0, GRAY)
    assert silhouette.iou(strip(0, 0), empty, BLACK) is None
    found = silhouette.aligned([Pair(2, strip(0, 0), empty)], BLACK, LINES)
    assert found.outcome is Outcome.NOT_OBSERVED
    assert "1 刻みのどれにも前景が写っていない" in found.detail
    assert silhouette.aligned([], BLACK, LINES).outcome is Outcome.NOT_OBSERVED


def test_片方だけ前景が無ければ重なりは0で不合格() -> None:
    found = silhouette.aligned([Pair(2, strip(0, 0), strip(5, 9, GRAY))], BLACK, LINES)
    assert found.outcome is Outcome.FAIL


def test_前景の無い刻みは平均に混ぜず数を書く() -> None:
    pairs = [Pair(1, strip(0, 0), strip(0, 0, GRAY)), Pair(2, strip(5, 9), strip(5, 9, GRAY))]
    found = silhouette.overlaps(pairs, BLACK)
    assert (found.each, found.empty) == (((2, 1.0),), (1,))
    judged = silhouette.aligned(pairs, BLACK, LINES)
    assert judged.outcome is Outcome.PASS
    assert "両方に前景の無い 1 刻みは数えない" in judged.detail
