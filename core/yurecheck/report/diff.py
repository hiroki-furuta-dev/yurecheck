import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import Enum

from yurecheck.experiment import ledger
from yurecheck.ext import arrays, jsonvalue
from yurecheck.report.measure import Observed, tool_name
from yurecheck.report.result import (
    FLUTTER,
    LIFT,
    LOAD,
    METRICS,
    NOTHING,
    PENETRATION,
    SETTLING,
    SHARE,
    SWING,
    Metric,
    Values,
    table,
    written,
)
from yurecheck.trace.manifest import Rejected
from yurecheck.trace.store import Trace
from yurecheck.trace.verdict import Outcome, Status

POSITIONS = "bones/pos"
OBSERVED = frozenset({Outcome.PASS, Outcome.FAIL})


class Verdict(Enum):
    NONE = "回帰なし"
    REGRESSED = "回帰あり"
    UNDECIDED = "判定できない(計測不成立か、値の欠け)"


class Mark(Enum):
    SAME = "許容の中"
    WORSE = "悪化"
    BETTER = "改善"
    LOST = "測れなくなった"
    GAINED = "測れるようになった"
    MISSING = "未観測"


def provisional() -> Mapping[str, float]:
    return {
        PENETRATION.name: 0.0005,
        SHARE.name: 0.001,
        FLUTTER.name: 0.0005,
        SWING.name: 0.002,
        LIFT.name: 0.0005,
        SETTLING.name: 0.05,
        LOAD.name: 0.1,
    }


@dataclass(frozen=True)
class Tolerance:
    widths: Mapping[str, float] = field(default_factory=provisional)

    def __post_init__(self) -> None:
        names = {metric.name for metric in METRICS}
        if set(self.widths) != names or not all(0.0 <= width < math.inf for width in self.widths.values()):
            raise Rejected(
                f"許容の幅が、指標ごとの 0 以上の有限の数でない。直し方: {'、'.join(sorted(names))} の幅を1つずつ書く"
            )


@dataclass(frozen=True)
class Change:
    metric: Metric
    before: Values
    after: Values
    width: float
    mark: Mark


@dataclass(frozen=True)
class Turn:
    name: str
    before: Outcome
    after: Outcome
    detail: str


@dataclass(frozen=True)
class Gap:
    distance_m: float
    frame: int
    bone: str
    part: str | None


@dataclass(frozen=True)
class Regression:
    verdict: Verdict
    statuses: tuple[Status, Status]
    turns: tuple[Turn, ...]
    changes: tuple[Change, ...]
    gap: Gap | None


def marked(metric: Metric, old: Values, new: Values, width: float) -> Mark:
    if metric is SETTLING and old.unsettled is not new.unsettled:
        return Mark.WORSE if new.unsettled else Mark.BETTER
    before, after = metric.pick(old), metric.pick(new)
    if before is None or after is None:
        if before is None and after is None:
            return Mark.MISSING
        return Mark.LOST if after is None else Mark.GAINED
    if abs(after - before) <= width:
        return Mark.SAME
    return Mark.WORSE if after > before or metric is SWING else Mark.BETTER


def comparable(before: Trace, after: Trace) -> None:
    first, second = before.manifest, after.manifest
    for one, other in ((first, second), (second, first)):
        ledger.guard(tool_name(one), other.engine_name)
    motions = [jsonvalue.text(jsonvalue.member(found.raw, "motion"), "sha256") for found in (first, second)]
    pairs = {
        "動き": motions,
        "モード": [first.motion_mode, second.motion_mode],
        "刻みの数": [first.frames, second.frames],
        "刻みの幅": [first.dt_num * second.dt_den, second.dt_num * first.dt_den],
    }
    differing = [name for name, (one, other) in pairs.items() if one != other]
    if differing:
        raise Rejected(
            f"2つの軌跡の{'、'.join(differing)}が違い、版の差と条件の差を分けられない。"
            "直し方: 同じ動き・同じ刻みで流した2つの軌跡を渡す"
        )


def widest(before: Observed, after: Observed) -> Gap | None:
    first, second = (found.trace.arrays.get(POSITIONS) for found in (before, after))
    if first is None or second is None:
        return None
    bones = after.figure.bones.bones
    shapes = (arrays.shape(first), arrays.shape(second))
    if shapes[0] != shapes[1] or shapes[0][1] != len(bones):
        raise Rejected(f"骨の位置の形 {shapes} が骨格と合わない。直し方: 同じ骨格の軌跡と、その骨格の定義を渡す")
    if arrays.same_bits(first, second):
        return None
    distances = arrays.apart(first, second)
    place = max(range(len(distances)), key=distances.__getitem__)
    frame, bone = divmod(place, len(bones))
    part = after.figure.part
    return Gap(distances[place], frame, bones[bone].name, part.name if bone in part.bones else None)


def turned(before: Observed, after: Observed) -> tuple[Turn, ...]:
    old = {one.name: one.outcome for one in before.breakage}
    if set(old) != {one.name for one in after.breakage}:
        raise Rejected("層①の判定の項目が2つの結果で違う。直し方: 同じ部位を、同じ版の検査器で判定し直す")
    return tuple(Turn(one.name, old[one.name], one.outcome, one.detail) for one in after.breakage)


def decided(statuses: tuple[Status, Status], turns: tuple[Turn, ...], changes: tuple[Change, ...]) -> Verdict:
    broken = any(turn.after is Outcome.FAIL and turn.before is not Outcome.FAIL for turn in turns)
    if broken or any(change.mark is Mark.WORSE for change in changes):
        return Verdict.REGRESSED
    hidden = any(turn.before in OBSERVED and turn.after is Outcome.NOT_OBSERVED for turn in turns)
    if hidden or Status.NOT_ESTABLISHED in statuses or any(change.mark is Mark.LOST for change in changes):
        return Verdict.UNDECIDED
    return Verdict.NONE


def diff(before: Observed, after: Observed, tolerance: Tolerance | None = None) -> Regression:
    comparable(before.trace, after.trace)
    widths = (tolerance or Tolerance()).widths
    old, new = before.result.values, after.result.values
    changes = tuple(
        Change(metric, old, new, widths[metric.name], marked(metric, old, new, widths[metric.name]))
        for metric in METRICS
    )
    turns = turned(before, after)
    statuses = (before.result.status, after.result.status)
    return Regression(decided(statuses, turns, changes), statuses, turns, changes, widest(before, after))


def moved(change: Change) -> str:
    before, after = change.metric.pick(change.before), change.metric.pick(change.after)
    return NOTHING if before is None or after is None else change.metric.signed(after - before)


def placed(gap: Gap | None) -> str:
    if gap is None:
        return "最も差の大きい所: 差なし(骨の位置がビット一致したか、骨の位置の記録が無い)"
    size = f"{gap.distance_m * 1000.0:.3g} mm" if math.isfinite(gap.distance_m) else "有限でない値"
    part = "" if gap.part is None else f"(部位 {gap.part})"
    return f"最も差の大きい所: 刻み {gap.frame} の {gap.bone}{part}、{size}"


def report(found: Regression) -> str:
    changes = [
        (
            change.metric.title,
            written(change.metric, change.before),
            written(change.metric, change.after),
            moved(change),
            change.metric.shown(change.width),
            change.mark.value,
        )
        for change in found.changes
    ]
    turns = [
        (
            turn.name,
            turn.before.value,
            turn.after.value,
            "変化なし" if turn.before is turn.after else "変化あり",
            turn.detail,
        )
        for turn in found.turns
    ]
    lines = [
        f"判定: **{found.verdict.value}**",
        "",
        f"計測: 前 {found.statuses[0].value}、後 {found.statuses[1].value}",
        "",
        *table(("層①", "前", "後", "変化", "後の詳細"), turns),
        "",
        *table(("層③", "前", "後", "差", "許容の幅", "結果"), changes),
        "",
        placed(found.gap),
        "",
        "揺れは、増えても減っても、許容の幅を超えたら悪化とする(固まりも見つけるため)。許容の既定の幅は仮の値。",
    ]
    return "\n".join(lines) + "\n"
