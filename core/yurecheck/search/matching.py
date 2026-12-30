import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field

from yurecheck.ext import arrays, cmaes, jsonvalue
from yurecheck.ext.arrays import Floats, Values
from yurecheck.ext.jsonvalue import Json, MalformedJson
from yurecheck.search import holdout, knobs
from yurecheck.search.knobs import Knob, Setting, Space
from yurecheck.trace.manifest import Rejected

SCHEMA = "yurecheck.matching/1.0.0"
CLOCK_SLACK = 1e-6
SOURCE = "源"
DEFAULT = "行き先の既定"
MATCHED = "合わせた後"


@dataclass(frozen=True)
class Sway:
    times: tuple[float, ...]
    vectors: Floats

    def __post_init__(self) -> None:
        sizes = arrays.shape(self.vectors)
        if len(sizes) != 3 or sizes[0] != len(self.times) or sizes[2] != 3 or 0 in sizes:
            raise Rejected(
                f"揺れ成分の形 {sizes} が、時刻 {len(self.times)} 個 × 骨 × 3 でない。"
                "直し方: 刻みごと、骨ごとの揺れのベクトルを m で渡す"
            )
        if arrays.nonfinite(self.vectors) or not all(math.isfinite(time) for time in self.times):
            raise Rejected("揺れ成分か時刻に NaN か無限大がある。直し方: 層①に合格した軌跡だけを渡す")


Play = Callable[[Mapping[str, float]], Sway]
Extra = Callable[[Sway, Sway], float]
NO_EXTRAS: Mapping[str, Extra] = {}


@dataclass(frozen=True)
class Condition:
    name: str
    source: Sway
    length_m: float
    play: Play

    def __post_init__(self) -> None:
        if not self.name or not 0.0 < self.length_m < math.inf:
            raise Rejected(
                f"条件 {self.name!r} の名前が空か、部位の長さ {self.length_m} が正の有限の数でない。"
                "直し方: 条件に名前を付け、部位の長さを m で渡す"
            )


@dataclass(frozen=True)
class Plan:
    budget: int
    seed: int


@dataclass(frozen=True)
class Trial:
    setting: Setting
    distance: float | None
    failure: str


@dataclass(frozen=True)
class Matched:
    space: Space
    plan: Plan
    learned: tuple[str, ...]
    trials: tuple[Trial, ...]
    settled: bool
    default: Trial
    best: Trial


@dataclass(frozen=True)
class Frozen:
    setting: Setting
    learned: tuple[str, ...]
    sha256: str


def rms(vectors: Values, length_m: float) -> float:
    squares = arrays.numbers(arrays.mean_square(vectors))
    return math.sqrt(math.fsum(squares) / len(squares)) / length_m


def aligned(first: Sway, second: Sway) -> None:
    if arrays.shape(first.vectors) != arrays.shape(second.vectors) or any(
        abs(own - other) > CLOCK_SLACK for own, other in zip(first.times, second.times, strict=True)
    ):
        raise Rejected(
            "源と行き先の、刻みの数か骨の数か時刻がそろっていない。"
            "直し方: 同じ動きを同じ刻みで流し、出力の遅れを引いた時刻と、同じ骨の並びで渡す"
        )


def distance(source: Sway, found: Sway, length_m: float) -> float:
    aligned(source, found)
    return rms(found.vectors - source.vectors, length_m)


def pooled(values: Sequence[float]) -> float:
    return math.sqrt(math.fsum(value * value for value in values) / len(values))


def named(conditions: Sequence[Condition]) -> tuple[str, ...]:
    names = tuple(one.name for one in conditions)
    if not names or len(set(names)) != len(names):
        raise Rejected("条件が1つも無いか、同じ名前の条件がある。直し方: 1つ以上の条件に、別々の名前を付けて渡す")
    return names


@dataclass
class Book:
    space: Space
    conditions: tuple[Condition, ...]
    trials: dict[str, Trial] = field(default_factory=dict[str, Trial])

    def offer(self, values: Sequence[float]) -> Trial:
        name = knobs.key(self.space, values)
        if name not in self.trials:
            self.trials[name] = self.tried(knobs.rounded(self.space, values))
        return self.trials[name]

    def tried(self, setting: Setting) -> Trial:
        given = knobs.named(self.space, setting)
        try:
            apart = [distance(one.source, one.play(given), one.length_m) for one in self.conditions]
        except Rejected as error:
            return Trial(setting, None, str(error))
        return Trial(setting, pooled(apart), "")


def spread(knob: Knob, share: float) -> float:
    return min(knob.high, max(knob.low, knob.low + share * (knob.high - knob.low)))


def cost(found: Trial) -> float:
    return math.inf if found.distance is None else found.distance


def match(space: Space, conditions: Sequence[Condition], plan: Plan) -> Matched:
    names = named(conditions)
    book = Book(space, tuple(conditions))
    default = book.offer(knobs.original(space))

    def score(point: Sequence[float]) -> float:
        return cost(book.offer([spread(knob, share) for knob, share in zip(space.knobs, point, strict=True)]))

    start = [(knob.default - knob.low) / (knob.high - knob.low) for knob in space.knobs]
    found = cmaes.minimize(score, start, plan.budget - 1, plan.seed)
    trials = tuple(book.trials.values())
    best = min(trials, key=cost)
    if best.distance is None:
        raise Rejected(
            f"測れた候補が1つも無い(既定の設定での理由: {default.failure})。"
            "直し方: 既定の設定で、全部の学習の条件が測れることを先に確かめる"
        )
    return Matched(space, plan, names, trials, found.settled, default, best)


def declared(space: Space) -> list[Json]:
    return [
        {
            "name": knob.name,
            "low": knob.low,
            "high": knob.high,
            "unit": knob.unit,
            "default": knob.default,
            "step": knob.step,
        }
        for knob in space.knobs
    ]


def freeze(found: Matched) -> str:
    return holdout.sealed(
        {
            "schema": SCHEMA,
            "seed": found.plan.seed,
            "budget": found.plan.budget,
            "learned": list(found.learned),
            "knobs": declared(found.space),
            "setting": list(found.best.setting),
            "distance": found.best.distance,
        }
    )


def verified(text: str, space: Space) -> Frozen:
    inside, sha256 = holdout.unsealed(text)
    try:
        if inside.get("schema") != SCHEMA:
            raise MalformedJson(f"schema が {SCHEMA} でない。直し方: freeze で作ったファイルを渡す")
        if jsonvalue.canonical(inside.get("knobs")) != jsonvalue.canonical(declared(space)):
            raise MalformedJson("つまみの宣言が凍結したときと違う。直し方: 凍結したときと同じつまみの宣言を渡す")
        setting = jsonvalue.vector(inside, "setting", knobs.original(space))
        learned = tuple(str(name) for name in jsonvalue.sequence(inside, "learned"))
    except MalformedJson as error:
        raise Rejected(f"合わせ込みの凍結を読めない: {error}") from error
    return Frozen(knobs.rounded(space, setting), learned, sha256)


def measured(condition: Condition, extras: Mapping[str, Extra], play: Callable[[], Sway]) -> list[str]:
    try:
        found = play()
        apart = distance(condition.source, found, condition.length_m)
        beside = [extra(condition.source, found) for extra in extras.values()]
    except Rejected as error:
        return [*["—"] * (2 + len(extras)), f"測れない: {error}"]
    return [*(f"{value:.4g}" for value in (rms(found.vectors, condition.length_m), apart, *beside)), ""]


def row(cells: Sequence[str]) -> str:
    return f"| {' | '.join(cell.replace('|', '/').replace(chr(10), ' ') for cell in cells)} |"


def compare(text: str, space: Space, unseen: Sequence[Condition], extras: Mapping[str, Extra] = NO_EXTRAS) -> str:
    frozen, names = verified(text, space), named(unseen)
    repeated = [name for name in names if name in frozen.learned]
    if repeated:
        raise Rejected(f"学習に使った条件が、未知の条件に入っている: {', '.join(repeated)}。直し方: 別の条件で測る")
    default, matched = (knobs.named(space, setting) for setting in (knobs.original(space), frozen.setting))
    rows = [
        [condition.name, label, *measured(condition, extras, play)]
        for condition in unseen
        for label, play in (
            (SOURCE, lambda one=condition: one.source),
            (DEFAULT, lambda one=condition: one.play(default)),
            (MATCHED, lambda one=condition: one.play(matched)),
        )
    ]
    head = ("条件", "設定", "揺れの大きさ(÷長さ)", "源との距離(÷長さ)", *extras, "備考")
    knobs_ = [[name, f"{default[name]:.6g}", f"{matched[name]:.6g}"] for name in default]
    return (
        "\n".join(
            (
                *(row(cells) for cells in (head, ["---"] * len(head), *rows)),
                "",
                *(row(cells) for cells in (("つまみ", DEFAULT, MATCHED), ["---"] * 3, *knobs_)),
                "",
                f"学習の条件: {'、'.join(frozen.learned)}。凍結した設定の SHA-256: {frozen.sha256}",
                "源との距離は、時刻をそろえた揺れ成分の差の RMS を、部位の長さで割った値",
            )
        )
        + "\n"
    )
