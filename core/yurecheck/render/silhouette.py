import math
from collections.abc import Sequence
from dataclasses import dataclass

from yurecheck.ext import masks
from yurecheck.judge.thresholds import Thresholds
from yurecheck.render import drawing
from yurecheck.render.drawing import Image
from yurecheck.trace.manifest import Rejected
from yurecheck.trace.verdict import Judgment, Outcome

LINE = "V.silhouette_iou"
SLACK = 8
SHOWN = 5

type Paint = tuple[int, int, int]

GRAY = round(255.0 * drawing.EMPTY)
DRAWN_BACK: Paint = (GRAY, GRAY, GRAY)


@dataclass(frozen=True)
class Pair:
    tick: int
    shot: Image | bytes
    drawn: Image


@dataclass(frozen=True)
class Overlap:
    each: tuple[tuple[int, float], ...]
    empty: tuple[int, ...]

    @property
    def lowest(self) -> float:
        return min(value for _, value in self.each)

    @property
    def mean(self) -> float:
        return math.fsum(value for _, value in self.each) / len(self.each)


def sized(name: str, image: Image) -> Image:
    if min(image.width, image.height) <= 0 or len(image.pixels) != 3 * image.width * image.height:
        raise Rejected(
            f"{name}が {len(image.pixels)} バイトで、幅 {image.width}・高さ {image.height} の RGB と合わない。"
            "直し方: 1 画素 3 バイトの RGB を、行の詰め物なしで渡す"
        )
    return image


def iou(shot: Image | bytes, drawn: Image, shot_back: Paint, drawn_back: Paint = DRAWN_BACK) -> float | None:
    wanted = sized("軌跡から描いた画像", drawn)
    given = shot if isinstance(shot, Image) else Image(drawn.width, drawn.height, shot)
    found = sized("エンジンの画像", given)
    if (found.width, found.height) != (wanted.width, wanted.height):
        raise Rejected(
            f"画像の大きさが違う(エンジン {found.width}x{found.height}、軌跡 {wanted.width}x{wanted.height})。"
            "直し方: 録画と同じ大きさのカメラで軌跡を描く"
        )
    return masks.overlap(
        masks.foreground(found.pixels, shot_back, SLACK), masks.foreground(wanted.pixels, drawn_back, SLACK)
    )


def overlaps(pairs: Sequence[Pair], shot_back: Paint, drawn_back: Paint = DRAWN_BACK) -> Overlap:
    each: list[tuple[int, float]] = []
    empty: list[int] = []
    for pair in pairs:
        value = iou(pair.shot, pair.drawn, shot_back, drawn_back)
        if value is None:
            empty.append(pair.tick)
        else:
            each.append((pair.tick, value))
    return Overlap(tuple(each), tuple(empty))


def aligned(pairs: Sequence[Pair], shot_back: Paint, lines: Thresholds, drawn_back: Paint = DRAWN_BACK) -> Judgment:
    name = "9.3 画面と軌跡の重なり"
    found = overlaps(pairs, shot_back, drawn_back)
    if not found.each:
        return Judgment(
            name,
            Outcome.NOT_OBSERVED,
            f"{len(pairs)} 刻みのどれにも前景が写っていない。直し方: 揺れものがカメラに入る刻みと、正しい背景の色を渡す",
        )
    line = lines.value(LINE)
    skipped = f"。両方に前景の無い {len(found.empty)} 刻みは数えない" if found.empty else ""
    detail = (
        f"{len(found.each)} 刻みの重なりの割合は、最小 {found.lowest:.4f}、平均 {found.mean:.4f}"
        f"(線は {line:.3g}){skipped}"
    )
    bad = [(tick, value) for tick, value in found.each if value < line]
    if bad:
        shown = "、".join(f"刻み {tick} が {value:.4f}" for tick, value in bad[:SHOWN])
        return Judgment(
            name,
            Outcome.FAIL,
            f"{detail}。線を下回るのは {len(bad)} 刻み({shown})。書き出しの時点や書いた骨が画面とずれている。"
            "直し方: 描画と同じ刻みの骨を書いているか、カメラと背景の色が同じかを確かめる",
        )
    return Judgment(name, Outcome.PASS, detail)
