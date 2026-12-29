import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import Enum

from yurecheck.trace.manifest import Rejected

Setting = tuple[float, ...]

WORD = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|[0-9]+")
FRAMES_PER_SECOND = re.compile(r"fps", re.IGNORECASE)
LETTER = re.compile(r"[A-Za-z]")
GRID_SLACK = 1e-9


class Timing(Enum):
    NEXT_TICK = "next_tick"
    REBUILD = "rebuild"


class Frozen(Enum):
    BLEND = "駆動姿勢との混ぜ方"
    GRAVITY = "重力の向き"
    WEIGHTS = "ウェイトとピン"
    MOTION = "動き"
    SHELL = "評価殻"
    FPS = "fps"


PHRASES: Mapping[Frozen, tuple[str, ...]] = {
    Frozen.BLEND: ("blend", "pose ratio", "pose weight"),
    Frozen.GRAVITY: ("gravity dir", "gravity direction", "gravity vector", "gravity x", "gravity y", "gravity z"),
    Frozen.WEIGHTS: ("weight", "weights", "pin", "pins", "pinned"),
    Frozen.MOTION: ("animation", "clip", "motion speed", "motion clip", "motion name"),
    Frozen.SHELL: ("shell",),
    Frozen.FPS: ("fps", "frame rate", "framerate", "time step", "timestep", "delta time", "dt"),
}


def frozen(name: str) -> Frozen | None:
    words = " ".join(["", *WORD.findall(FRAMES_PER_SECOND.sub("_fps_", name)), ""]).lower()
    for kind, phrases in PHRASES.items():
        if any(f" {phrase} " in words or f" {phrase.replace(' ', '')} " in words for phrase in phrases):
            return kind
    return Frozen.MOTION if words.endswith(" motion ") else None


@dataclass(frozen=True)
class Knob:
    name: str
    low: float
    high: float
    unit: str
    default: float
    part: str
    timing: Timing
    step: float | None
    readback: str

    def __post_init__(self) -> None:
        for label, text in (("名前", self.name), ("読み戻し名", self.readback)):
            if not text.isascii() or LETTER.search(text) is None:
                raise Rejected(f"つまみの{label} {text!r} が英数字の名前でない。直し方: 道具の項目名を英数字で書く")
            kind = frozen(text)
            if kind is not None:
                raise Rejected(
                    f"つまみの{label} {text} は、探索で変えてはいけない項目({kind.value})に当たる。"
                    "直し方: この項目をつまみから外し、元の設定のまま固定する"
                )
        if not self.unit or not self.part:
            raise Rejected(f"つまみ {self.name} の単位か対象部位が空。直し方: 単位(無次元は 1)と部位の名前を書く")
        if not all(math.isfinite(value) for value in (self.low, self.high, self.high - self.low, self.default)):
            raise Rejected(f"つまみ {self.name} の範囲か既定値が有限でない。直し方: 有限の数を書く")
        if not self.low < self.high:
            raise Rejected(
                f"つまみ {self.name} の範囲 {self.low}〜{self.high} に幅が無い。直し方: low を high より小さくする"
            )
        if not self.low <= self.default <= self.high:
            raise Rejected(
                f"つまみ {self.name} の既定値 {self.default} が範囲 {self.low}〜{self.high} の外。"
                "直し方: 元の設定の値を既定値にし、それを含む範囲を書く"
            )
        if self.step is None:
            return
        if not 0.0 < self.step <= self.high - self.low:
            raise Rejected(
                f"つまみ {self.name} の刻み幅 {self.step} が、0 より大きく範囲の幅以下でない。"
                "直し方: 範囲の幅以下の正の数にする。連続なら None にする"
            )
        place = (self.default - self.low) / self.step
        if abs(place - round(place)) > GRID_SLACK * max(1.0, place):
            raise Rejected(
                f"つまみ {self.name} の既定値 {self.default} が、low から刻み幅 {self.step} ごとの値に無い。"
                "直し方: 元の設定の値が刻みに乗るように、low か刻み幅を変える"
            )


def grid(knob: Knob) -> tuple[float, int] | None:
    if knob.step is None:
        return None
    return knob.step, math.floor((knob.high - knob.low) / knob.step * (1.0 + GRID_SLACK)) + 1


def at(knob: Knob, step: float, index: int) -> float:
    if index == round((knob.default - knob.low) / step):
        return knob.default
    return min(knob.high, knob.low + index * step)


def effective(knob: Knob, value: float) -> float:
    if not knob.low <= value <= knob.high:
        raise Rejected(
            f"つまみ {knob.name} の値 {value} が範囲 {knob.low}〜{knob.high} の外。直し方: 範囲の中の有限の数を渡す"
        )
    found = grid(knob)
    if found is None:
        return value
    step, count = found
    return at(knob, step, min(count - 1, round((value - knob.low) / step)))


@dataclass(frozen=True)
class Space:
    knobs: tuple[Knob, ...]

    def __post_init__(self) -> None:
        if not self.knobs:
            raise Rejected("つまみが1つも無い。直し方: 探索するつまみを1つ以上宣言する")
        for label, names in (
            ("名前", [knob.name for knob in self.knobs]),
            ("読み戻し名", [knob.readback for knob in self.knobs]),
        ):
            repeated = sorted({name for name in names if names.count(name) > 1})
            if repeated:
                raise Rejected(
                    f"つまみの{label}が重なっている: {', '.join(repeated)}。直し方: 部位を含めて別々の名前にする"
                )


def layer(space: Space, timing: Timing) -> tuple[Knob, ...]:
    return tuple(knob for knob in space.knobs if knob.timing is timing)


def original(space: Space) -> Setting:
    return tuple(knob.default for knob in space.knobs)


def rounded(space: Space, values: Sequence[float]) -> Setting:
    if len(values) != len(space.knobs):
        raise Rejected(
            f"値の数 {len(values)} がつまみの数 {len(space.knobs)} と違う。直し方: 宣言した順に全部のつまみの値を渡す"
        )
    return tuple(effective(knob, value) for knob, value in zip(space.knobs, values, strict=True))


def key(space: Space, values: Sequence[float]) -> str:
    return "/".join((value + 0.0).hex() for value in rounded(space, values))


def named(space: Space, values: Sequence[float], timing: Timing | None = None) -> dict[str, float]:
    return {
        knob.name: value
        for knob, value in zip(space.knobs, rounded(space, values), strict=True)
        if timing is None or knob.timing is timing
    }


def size(space: Space) -> int | None:
    counts = [grid(knob) for knob in space.knobs]
    return None if None in counts else math.prod(found[1] for found in counts if found is not None)


@dataclass(frozen=True)
class Change:
    rms: float
    largest: float


def change_ratio(space: Space, values: Sequence[float]) -> Change:
    ratios = [
        abs(value - knob.default) / (knob.high - knob.low)
        for knob, value in zip(space.knobs, rounded(space, values), strict=True)
    ]
    return Change(math.sqrt(math.fsum(ratio * ratio for ratio in ratios) / len(ratios)), max(ratios))
