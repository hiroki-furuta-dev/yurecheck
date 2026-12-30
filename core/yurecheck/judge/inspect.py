import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from yurecheck.ext import jsonvalue
from yurecheck.ext.jsonvalue import Json, MalformedJson
from yurecheck.judge import breaking, standards
from yurecheck.judge.thresholds import State, Thresholds
from yurecheck.trace.manifest import Rejected
from yurecheck.trace.verdict import Outcome

PROFILE_SCHEMA = "yurecheck.style/1.0.0"
SCHEMA = "yurecheck.inspection/1.0.0"
KEYS = frozenset({"schema", "name", "state", "basis", "limits"})
NOTHING = "—"


class Verdict(StrEnum):
    PASS = "PASS"
    FAIL = "FAIL"
    UNMEASURED = "UNMEASURED"


VERDICTS: Mapping[Outcome, Verdict] = {
    Outcome.PASS: Verdict.PASS,
    Outcome.FAIL: Verdict.FAIL,
    Outcome.NOT_OBSERVED: Verdict.UNMEASURED,
}


class Measure(StrEnum):
    NONFINITE = "nonfinite"
    STRETCH = "stretch_ratio"
    REACH = "reach_ratio"
    SPEED = "speed_heights"
    PENETRATION = "penetration_m"
    SHARE = "penetration_share"
    LIFT = "lift_ratio"
    FLUTTER = "flutter_ratio"
    SWING = "swing_ratio"


@dataclass(frozen=True)
class Told:
    title: str
    unit: str
    factor: float


TOLD: Mapping[Measure, Told] = {
    Measure.NONFINITE: Told("層① 非有限", "個", 1.0),
    Measure.STRETCH: Told("層① 骨の伸び", "倍", 1.0),
    Measure.REACH: Told("層① 発散の変位", "倍", 1.0),
    Measure.SPEED: Told("層① 発散の速さ", "身長/秒", 1.0),
    Measure.PENETRATION: Told("貫通の深さ", "mm", 1000.0),
    Measure.SHARE: Told("貫通の面積 × 時間", "%", 100.0),
    Measure.LIFT: Told("静止の浮き", "倍", 1.0),
    Measure.FLUTTER: Told("ばたつき", "倍", 1.0),
    Measure.SWING: Told("揺れの大きさ", "倍", 1.0),
}
STYLED = (Measure.PENETRATION, Measure.SHARE, Measure.LIFT, Measure.FLUTTER, Measure.SWING)
BREAKING: Mapping[Measure, str] = {
    Measure.STRETCH: breaking.STRETCH_LINE,
    Measure.REACH: breaking.SWING_LINE,
    Measure.SPEED: breaking.SPEED_LINE,
}


@dataclass(frozen=True)
class StyleProfile:
    name: str
    state: State
    basis: str
    limits: Mapping[Measure, float]

    def __post_init__(self) -> None:
        if not self.name or not self.basis:
            raise Rejected("作風の名前か根拠が空。直し方: name と basis を書く")
        if set(self.limits) != set(STYLED):
            raise Rejected(
                f"作風 {self.name} の線が決まりと違う: {', '.join(sorted(set(self.limits) ^ set(STYLED)))}。"
                f"直し方: limits に {', '.join(STYLED)} を全部書く"
            )
        for measure, value in self.limits.items():
            if not 0.0 <= value < math.inf:
                raise Rejected(f"作風 {self.name} の {measure} の線が {value}。直し方: 0 以上の有限の数で書く")


STYLES: Mapping[str, StyleProfile] = {
    "anime": StyleProfile(
        "anime",
        State.PROVISIONAL,
        "アニメ調。大きめの揺れを許し、貫通と浮きは厳しく見る。人の良否と比べる前に置いた仮の線",
        {
            Measure.PENETRATION: 0.005,
            Measure.SHARE: 0.01,
            Measure.LIFT: 0.05,
            Measure.FLUTTER: 0.03,
            Measure.SWING: 0.6,
        },
    ),
    "realistic": StyleProfile(
        "realistic",
        State.PROVISIONAL,
        "写実。ばたつき・浮き・揺れ幅を小さく抑える。人の良否と比べる前に置いた仮の線",
        {
            Measure.PENETRATION: 0.008,
            Measure.SHARE: 0.02,
            Measure.LIFT: 0.04,
            Measure.FLUTTER: 0.01,
            Measure.SWING: 0.3,
        },
    ),
}


@dataclass(frozen=True)
class Reading:
    measure: Measure
    value: float
    first_tick: int
    last_tick: int
    part: str
    bones: tuple[int, ...] = ()

    def __post_init__(self) -> None:
        if not self.value >= 0.0:
            raise Rejected(f"{TOLD[self.measure].title} の値が {self.value}。直し方: 測れなかった値は渡さない")
        if not 0 <= self.first_tick <= self.last_tick:
            raise Rejected(
                f"刻み {self.first_tick}〜{self.last_tick} が範囲でない。直し方: 0 以上の刻みを、始まりから順に書く"
            )


@dataclass(frozen=True)
class Motion:
    name: str
    fps: float
    readings: tuple[Reading, ...]


@dataclass(frozen=True)
class Check:
    measure: Measure
    limit: float
    reading: Reading | None

    @property
    def outcome(self) -> Outcome:
        if self.reading is None:
            return Outcome.NOT_OBSERVED
        return Outcome.PASS if self.reading.value <= self.limit else Outcome.FAIL

    @property
    def excess(self) -> float:
        value = 0.0 if self.reading is None else self.reading.value
        if self.limit > 0.0:
            return value / self.limit
        return math.inf if value > 0.0 else 0.0


@dataclass(frozen=True)
class Judged:
    motion: Motion
    checks: tuple[Check, ...]

    @property
    def verdict(self) -> Verdict:
        return whole([check.outcome for check in self.checks])

    @property
    def worst(self) -> Check | None:
        seen = [check for check in self.checks if check.reading is not None]
        return max(seen, key=lambda check: (check.excess, check.limit > 0.0), default=None)


@dataclass(frozen=True)
class Inspection:
    profile: StyleProfile
    motions: tuple[Judged, ...]

    @property
    def verdict(self) -> Verdict:
        return min(
            (found.verdict for found in self.motions), key=(Verdict.FAIL, Verdict.UNMEASURED, Verdict.PASS).index
        )

    @property
    def worst(self) -> tuple[Judged, Check] | None:
        seen = [(found, check) for found in self.motions if (check := found.worst) is not None]
        return max(seen, key=lambda pair: pair[1].excess, default=None)


def whole(outcomes: Sequence[Outcome]) -> Verdict:
    return next(
        VERDICTS[outcome] for outcome in (Outcome.FAIL, Outcome.NOT_OBSERVED, Outcome.PASS) if outcome in outcomes
    )


def limits(profile: StyleProfile, lines: Thresholds) -> dict[Measure, float]:
    broken = {measure: lines.value(name) for measure, name in BREAKING.items()}
    return {Measure.NONFINITE: 0.0, **broken, **profile.limits}


def judged(motion: Motion, limits_: Mapping[Measure, float]) -> Judged:
    checks: list[Check] = []
    for measure, limit in limits_.items():
        found = [reading for reading in motion.readings if reading.measure is measure]
        checks.append(Check(measure, limit, max(found, key=lambda reading: reading.value, default=None)))
    return Judged(motion, tuple(checks))


def inspect(motions: Sequence[Motion], profile: StyleProfile, lines: Thresholds) -> Inspection:
    if not motions:
        raise Rejected("動きが1つも無い。直し方: 検品する動きを1つ以上渡す")
    return Inspection(profile, tuple(judged(motion, limits(profile, lines)) for motion in motions))


def style(name: str) -> StyleProfile:
    if name not in STYLES:
        raise Rejected(f"作風 {name} が無い。直し方: 次のどれかを書く: {', '.join(STYLES)}")
    return STYLES[name]


def limit(found: Mapping[str, Json], key: str) -> float:
    value = found[key]
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise Rejected(f"作風の線 {key} が数でない。直し方: 数で書く")
    return float(value)


def profile(text: str) -> StyleProfile:
    try:
        raw = jsonvalue.table(jsonvalue.parse(text))
        if raw is None or raw.get("schema") != PROFILE_SCHEMA or sorted(raw) != sorted(KEYS):
            raise Rejected(
                f"作風のファイルの形が決まりと違う。直し方: schema を {PROFILE_SCHEMA} にし、{', '.join(sorted(KEYS))} だけを書く"
            )
        state, given = jsonvalue.text(raw, "state"), jsonvalue.member(raw, "limits")
        if state not in {known.value for known in State}:
            raise Rejected(f"作風の状態 {state} が無い。直し方: provisional か frozen と書く")
        unknown = sorted(set(given) - set(STYLED))
        if unknown:
            raise Rejected(f"知らない線がある: {', '.join(unknown)}。直し方: {', '.join(STYLED)} を書く")
        return StyleProfile(
            jsonvalue.text(raw, "name"),
            State(state),
            jsonvalue.text(raw, "basis"),
            {Measure(key): limit(given, key) for key in given},
        )
    except (MalformedJson, OverflowError) as error:
        raise Rejected(f"作風のファイルを読めない: {error}") from error


def load(path: Path) -> StyleProfile:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise Rejected(f"作風のファイルを読めない: {error}。直し方: 作風の JSON のファイルを渡す") from error
    return profile(text)


def sized(measure: Measure, value: float) -> str:
    told = TOLD[measure]
    return f"{value * told.factor:.3g} {told.unit}"


def ticked(reading: Reading) -> str:
    first, last = reading.first_tick, reading.last_tick
    return str(first) if first == last else f"{first}〜{last}"


def placed(found: Judged, check: Check | None) -> list[str]:
    if check is None or check.reading is None:
        return [NOTHING] * 5
    reading = check.reading
    return [
        TOLD[check.measure].title,
        sized(check.measure, reading.value),
        sized(check.measure, check.limit),
        f"{ticked(reading)}({reading.first_tick / found.motion.fps:.2f} 秒)",
        reading.part,
    ]


def named(found: Judged, outcome: Outcome) -> str:
    return "、".join(TOLD[check.measure].title for check in found.checks if check.outcome is outcome) or NOTHING


def report(found: Inspection) -> str:
    rows = [
        [
            entry.motion.name,
            entry.verdict.value,
            *placed(entry, entry.worst),
            named(entry, Outcome.FAIL),
            named(entry, Outcome.NOT_OBSERVED),
        ]
        for entry in found.motions
    ]
    head = ("動き", "判定", "線に最も近いか超えた指標", "値", "線", "刻み", "部位", "不合格の指標", "測れなかった指標")
    worst = found.worst
    if worst is None:
        shown = "最悪: 測れた値が無い"
    else:
        title, value, line, tick, part = placed(*worst)
        shown = f"最悪: {worst[0].motion.name} の刻み {tick}、{part} の{title} {value}(線 {line})"
    return (
        "\n".join(
            (
                f"# 検品: {found.verdict.value}",
                "",
                shown,
                "",
                *standards.table(head, [[cell.replace("|", "/").replace("\n", " ") for cell in row] for row in rows]),
                "",
                f"作風: {found.profile.name}({found.profile.state.value})。{found.profile.basis}",
            )
        )
        + "\n"
    )


def finite(value: float) -> float | None:
    return value if math.isfinite(value) else None


def check_json(found: Check) -> dict[str, Json]:
    reading = found.reading
    return {
        "measure": found.measure.value,
        "verdict": VERDICTS[found.outcome].value,
        "limit": found.limit,
        "value": None if reading is None else finite(reading.value),
        "first_tick": None if reading is None else reading.first_tick,
        "last_tick": None if reading is None else reading.last_tick,
        "part": None if reading is None else reading.part,
    }


def as_json(found: Inspection) -> dict[str, Json]:
    worst = found.worst
    return {
        "schema": SCHEMA,
        "verdict": found.verdict.value,
        "profile": {
            "name": found.profile.name,
            "state": found.profile.state.value,
            "basis": found.profile.basis,
        },
        "worst": None if worst is None else {"motion": worst[0].motion.name, **check_json(worst[1])},
        "motions": [
            {
                "motion": entry.motion.name,
                "fps": entry.motion.fps,
                "verdict": entry.verdict.value,
                "checks": [check_json(check) for check in entry.checks],
            }
            for entry in found.motions
        ],
    }
