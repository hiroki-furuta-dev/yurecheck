import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import Enum, IntEnum

from yurecheck.assets.census import Body, Counts
from yurecheck.trace.manifest import Rejected
from yurecheck.trace.verdict import Judgment, Outcome

PHYSBONE_NAME = "PhysBone の項目の判定"
NOT_WHOLE = "4 項目だけの判定で、アバター全体のランクではない"
NOTHING = "—"


class Tool(Enum):
    PHYSBONE = "PhysBone"
    UNIVRM = "UniVRM"
    VRM4U = "VRM4U"
    REFERENCE = "参照"
    MAGICA_CLOTH_2 = "MagicaCloth 2"
    KAWAII_PHYSICS = "Kawaii Physics"
    ANIM_DYNAMICS = "AnimDynamics"
    CHAOS_CLOTH = "Chaos Cloth"
    CHIFFON = "Chiffon"


VRM_TOOLS = frozenset({Tool.UNIVRM, Tool.VRM4U, Tool.REFERENCE})


class Platform(Enum):
    PC = "PC"
    MOBILE = "Mobile"


class Rank(IntEnum):
    EXCELLENT = 1
    GOOD = 2
    MEDIUM = 3
    POOR = 4
    VERY_POOR = 5

    @property
    def label(self) -> str:
        return self.name.replace("_", " ").title()


class Item(Enum):
    COMPONENTS = "Components"
    AFFECTED_TRANSFORMS = "Affected Transforms"
    COLLIDERS = "Colliders"
    COLLISION_CHECKS = "Collision Check Count"


@dataclass(frozen=True)
class Basis:
    title: str
    source: str
    checked_on: str
    confirmed: bool
    note: str


VRCHAT = Basis(
    "VRChat Performance Ranks",
    "https://creators.vrchat.com/avatars/avatar-performance-ranking-system/",
    "2026-12-29",
    True,
    NOT_WHOLE,
)
CLUSTER = Basis(
    "cluster の VRM 1.0 の上限",
    "https://help.cluster.mu/hc/en-us/articles/360029465811-Limitations-to-custom-avatars",
    "2026-12-29",
    False,
    "検索の結果だけで見た暫定値で、本文は未確認。公開の前に本文で確かめ直す",
)
CLUSTER_BONES = 200
CLUSTER_COLLIDERS = 500

RANKS: Mapping[Platform, Mapping[Rank, Counts]] = {
    Platform.PC: {
        Rank.EXCELLENT: Counts(4, 16, 4, 32),
        Rank.GOOD: Counts(8, 64, 8, 128),
        Rank.MEDIUM: Counts(16, 128, 16, 256),
        Rank.POOR: Counts(32, 256, 32, 512),
    },
    Platform.MOBILE: {
        Rank.EXCELLENT: Counts(0, 0, 0, 0),
        Rank.GOOD: Counts(4, 16, 4, 16),
        Rank.MEDIUM: Counts(6, 32, 8, 32),
        Rank.POOR: Counts(8, 64, 16, 64),
    },
}


@dataclass(frozen=True)
class PhysBone:
    platform: Platform
    counts: Counts | None


@dataclass(frozen=True)
class Target:
    platform: Platform
    rank: Rank


@dataclass(frozen=True)
class Grade:
    platform: Platform
    items: Mapping[Item, Rank]

    @property
    def overall(self) -> Rank:
        return max(self.items.values())


@dataclass(frozen=True)
class Official:
    tool: Tool
    judgments: tuple[Judgment, ...]
    counts: Counts | None
    grade: Grade | None
    basis: Basis | None


@dataclass(frozen=True)
class Load:
    cpu_p50_ms: float | None
    cpu_p95_ms: float | None
    gpu_added_ms: float | None

    def __post_init__(self) -> None:
        for value in (self.cpu_p50_ms, self.cpu_p95_ms, self.gpu_added_ms):
            if value is not None and not math.isfinite(value):
                raise Rejected(f"処理時間が有限でない({value})。直し方: 取れなかった値は None で渡す")
        for value in (self.cpu_p50_ms, self.cpu_p95_ms):
            if value is not None and value < 0.0:
                raise Rejected(f"CPU の処理時間が負({value})。直し方: 経過時間を ms で渡す")
        if self.cpu_p50_ms is not None and self.cpu_p95_ms is not None and self.cpu_p50_ms > self.cpu_p95_ms:
            raise Rejected("CPU の p50 が p95 より大きい。直し方: p50 と p95 の順を確かめて渡す")


@dataclass(frozen=True)
class Budget:
    cpu_ms: float | None = None
    gpu_ms: float | None = None

    def __post_init__(self) -> None:
        for value in (self.cpu_ms, self.gpu_ms):
            if value is not None and not (math.isfinite(value) and value > 0.0):
                raise Rejected(
                    f"処理時間の予算が正の数でない({value})。直し方: 正の ms で書く。予算を決めないなら None にする"
                )


@dataclass(frozen=True)
class Timing:
    cpu: Judgment
    gpu: Judgment


def itemized(counts: Counts) -> dict[Item, int]:
    return {
        Item.COMPONENTS: counts.components,
        Item.AFFECTED_TRANSFORMS: counts.affected_transforms,
        Item.COLLIDERS: counts.colliders,
        Item.COLLISION_CHECKS: counts.collision_checks,
    }


def ranked(platform: Platform, item: Item, value: int) -> Rank:
    fitting = (rank for rank, limits in RANKS[platform].items() if value <= itemized(limits)[item])
    return min(fitting, default=Rank.VERY_POOR)


def graded(platform: Platform, counts: Counts) -> Grade:
    return Grade(platform, {item: ranked(platform, item, value) for item, value in itemized(counts).items()})


def aimed(grade: Grade, target: Target) -> Judgment:
    name = f"{PHYSBONE_NAME}({grade.platform.value})"
    shown = f"総合 {grade.overall.label}、目標 {target.rank.label} 以上。{NOT_WHOLE}"
    over = [item.value for item, rank in grade.items.items() if rank > target.rank]
    if not over:
        return Judgment(name, Outcome.PASS, shown)
    return Judgment(name, Outcome.FAIL, f"{shown}。直し方: {'、'.join(over)} を目標の上限まで減らす")


def physbone(measured: PhysBone, target: Target | None) -> Official:
    platform = measured.platform
    if target is not None and target.platform is not platform:
        raise Rejected(
            f"{platform.value} で数えた値を {target.platform.value} の目標と比べようとした。"
            "直し方: 数えた対象と同じプラットフォームの目標を渡す"
        )
    name = f"{PHYSBONE_NAME}({platform.value})"
    if measured.counts is None:
        missing = f"4 項目の数が無い。{NOT_WHOLE}。直し方: VRChat の SDK で数えた値を渡す"
        return Official(Tool.PHYSBONE, (Judgment(name, Outcome.NOT_OBSERVED, missing),), None, None, VRCHAT)
    grade = graded(platform, measured.counts)
    if target is None:
        judgment = Judgment(name, Outcome.NOT_APPLICABLE, f"総合 {grade.overall.label}、目標の指定なし。{NOT_WHOLE}")
    else:
        judgment = aimed(grade, target)
    return Official(Tool.PHYSBONE, (judgment,), measured.counts, grade, VRCHAT)


def capped(label: str, value: int | None, limit: int) -> Judgment:
    name = f"{CLUSTER.title}: {label}"
    if value is None:
        return Judgment(name, Outcome.NOT_OBSERVED, f"数が無い(上限 {limit})。直し方: VRM 1.0 のファイルから数えて渡す")
    shown = f"{value} / 上限 {limit}(暫定値)"
    if value <= limit:
        return Judgment(name, Outcome.PASS, shown)
    return Judgment(name, Outcome.FAIL, f"{shown}。直し方: {label}を {limit} まで減らす")


def cluster(tool: Tool, body: Body | None) -> Official:
    if tool not in VRM_TOOLS:
        raise Rejected(f"{tool.value} は VRM の道具でない。直し方: UniVRM・VRM4U・参照のどれかを渡す")
    judgments = (
        capped("ボーン", None if body is None else body.bones, CLUSTER_BONES),
        capped("SpringBone コライダー", None if body is None else body.counts.colliders, CLUSTER_COLLIDERS),
    )
    return Official(tool, judgments, None if body is None else body.counts, None, CLUSTER)


def unranked(tool: Tool, counts: Counts | None) -> Official:
    if tool is Tool.PHYSBONE or tool in VRM_TOOLS:
        raise Rejected(
            f"{tool.value} には外の基準がある。直し方: PhysBone は physbone、VRM の道具は cluster で判定する"
        )
    detail = "公式の基準が無い。静的な数は参考で、ランクは付けない"
    return Official(tool, (Judgment("公式の基準", Outcome.NOT_APPLICABLE, detail),), counts, None, None)


def budgeted(name: str, value: float | None, limit: float | None, missing: str) -> Judgment:
    if value is None:
        return Judgment(name, Outcome.NOT_OBSERVED, missing)
    if limit is None:
        return Judgment(name, Outcome.NOT_APPLICABLE, f"{value:.3f} ms、予算の指定なし")
    shown = f"{value:.3f} ms / 予算 {limit:.3f} ms({value / limit * 100.0:.1f}%)"
    if value <= limit:
        return Judgment(name, Outcome.PASS, shown)
    return Judgment(name, Outcome.FAIL, f"{shown}。直し方: 道具の設定を軽くするか、予算を見直す")


def timed(load: Load, budget: Budget) -> Timing:
    return Timing(
        budgeted("CPU p95", load.cpu_p95_ms, budget.cpu_ms, "CPU の p95 が無い。直し方: 負荷を測る実行の結果を渡す"),
        budgeted(
            "GPU 差分",
            load.gpu_added_ms,
            budget.gpu_ms,
            "GPU のタイムスタンプが取れていない。直し方: タイムスタンプの取れる環境で、道具を入れた実行と切った実行を測る",
        ),
    )


def table(head: Sequence[str], rows: Sequence[Sequence[str]]) -> list[str]:
    return [f"| {' | '.join(row)} |" for row in (head, ["---"] * len(head), *rows)]


def verdicts(judgments: Sequence[Judgment]) -> list[str]:
    return table(("判定", "結果", "詳細"), [(entry.name, entry.outcome.value, entry.detail) for entry in judgments])


def sourced(basis: Basis | None) -> str:
    if basis is None:
        return "基準: なし"
    state = "本文で確認" if basis.confirmed else "暫定値"
    return f"基準: [{basis.title}]({basis.source})({basis.checked_on}、{state})。{basis.note}"


def numbers(found: Official) -> list[str]:
    values: Mapping[Item, int] = {} if found.counts is None else itemized(found.counts)
    ranks: Mapping[Item, Rank] = {} if found.grade is None else found.grade.items
    rows = [
        (
            item.value,
            str(values[item]) if item in values else Outcome.NOT_OBSERVED.value,
            ranks[item].label if item in ranks else NOTHING,
        )
        for item in Item
    ]
    return table(("項目", "数", "ランク"), rows)


def report(found: Official, load: Load, budget: Budget) -> str:
    timing = timed(load, budget)
    p50 = Outcome.NOT_OBSERVED.value if load.cpu_p50_ms is None else f"{load.cpu_p50_ms:.3f} ms"
    lines = [
        f"## 層② 外の公式の基準: {found.tool.value}",
        "",
        *verdicts(found.judgments),
        "",
        sourced(found.basis),
        "",
        "### 静的な数(VRChat と同じ 4 項目)",
        "",
        *numbers(found),
        "",
        "### 処理時間(利用者が決めた予算。公式の基準ではない)",
        "",
        *verdicts((timing.cpu, timing.gpu)),
        "",
        f"CPU p50(参考): {p50}",
    ]
    return "\n".join(lines) + "\n"
