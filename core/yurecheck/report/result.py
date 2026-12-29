import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, fields

from yurecheck.trace.manifest import Rejected
from yurecheck.trace.verdict import Outcome, Status

NOTHING = "—"


@dataclass(frozen=True)
class Values:
    penetration_m: float | None = None
    penetration_share: float | None = None
    flutter_m: float | None = None
    swing_m: float | None = None
    lift_m: float | None = None
    settling_s: float | None = None
    load_ms: float | None = None
    unsettled: bool = False

    def __post_init__(self) -> None:
        for field in fields(self):
            value: object = getattr(self, field.name)
            if isinstance(value, int | float) and not 0.0 <= value < math.inf:
                raise Rejected(
                    f"測った値 {field.name} が {value} で、0 以上の有限の数でない。"
                    "直し方: 測れなかった値は 0 で埋めず、None にする"
                )
        if self.unsettled and self.settling_s is not None:
            raise Rejected("収まらなかった実行に、収まりの時間がある。直し方: 収まらなければ settling_s を None にする")
        if self.penetration_share is not None and self.penetration_share > 1.0:
            raise Rejected("貫通の割合が 1 を超える。直し方: 面積 × 時間の全体を 1 とした割合で渡す")


@dataclass(frozen=True)
class Metric:
    name: str
    unit: str
    factor: float
    pick: Callable[[Values], float | None]

    @property
    def title(self) -> str:
        return f"{self.name} {self.unit}"

    def shown(self, value: float | None) -> str:
        return NOTHING if value is None else f"{value * self.factor:.3g}"

    def signed(self, value: float | None) -> str:
        return NOTHING if value is None else f"{value * self.factor:+.3g}"


PENETRATION = Metric("貫通の深さ", "mm", 1000.0, lambda found: found.penetration_m)
SHARE = Metric("貫通の割合", "%", 100.0, lambda found: found.penetration_share)
FLUTTER = Metric("ばたつき", "mm", 1000.0, lambda found: found.flutter_m)
SWING = Metric("揺れ", "mm", 1000.0, lambda found: found.swing_m)
LIFT = Metric("浮き", "mm", 1000.0, lambda found: found.lift_m)
SETTLING = Metric("収まり", "秒", 1.0, lambda found: found.settling_s)
LOAD = Metric("負荷", "ms", 1.0, lambda found: found.load_ms)
UNSETTLED = "収まらず"
METRICS = (PENETRATION, SHARE, FLUTTER, SWING, LIFT, SETTLING, LOAD)


def written(metric: Metric, found: Values) -> str:
    return UNSETTLED if metric is SETTLING and found.unsettled else metric.shown(metric.pick(found))


@dataclass(frozen=True)
class Result:
    execution_id: str
    status: Status
    breakage: Outcome
    official: Outcome
    values: Values

    def __post_init__(self) -> None:
        if self.status is Status.NOT_ESTABLISHED and self.breakage is Outcome.PASS:
            raise Rejected(
                "計測不成立の実行が、層①で合格になっている。直し方: 観測が欠けた実行の層①は、未観測か不合格にする"
            )


def table(head: Sequence[str], rows: Sequence[Sequence[str]]) -> list[str]:
    cleaned = [[cell.replace("|", "\\|").replace("\n", " ") for cell in row] for row in rows]
    return [f"| {' | '.join(row)} |" for row in (head, ["---"] * len(head), *cleaned)]
