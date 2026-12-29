import ast
from dataclasses import fields, replace
from pathlib import Path

import pytest
from yurecheck.assets.census import Body, Counts
from yurecheck.judge import standards
from yurecheck.judge.standards import Budget, Item, Load, PhysBone, Platform, Rank, Target, Tool
from yurecheck.trace import manifest
from yurecheck.trace.manifest import Rejected
from yurecheck.trace.verdict import Outcome

CORE = manifest.SCHEMAS.parent / "core"
PC, MOBILE = Platform.PC, Platform.MOBILE
FIELDS = {
    Item.COMPONENTS: "components",
    Item.AFFECTED_TRANSFORMS: "affected_transforms",
    Item.COLLIDERS: "colliders",
    Item.COLLISION_CHECKS: "collision_checks",
}
LIMITS = {
    (PC, Item.COMPONENTS): (4, 8, 16, 32),
    (PC, Item.AFFECTED_TRANSFORMS): (16, 64, 128, 256),
    (PC, Item.COLLIDERS): (4, 8, 16, 32),
    (PC, Item.COLLISION_CHECKS): (32, 128, 256, 512),
    (MOBILE, Item.COMPONENTS): (0, 4, 6, 8),
    (MOBILE, Item.AFFECTED_TRANSFORMS): (0, 16, 32, 64),
    (MOBILE, Item.COLLIDERS): (0, 4, 8, 16),
    (MOBILE, Item.COLLISION_CHECKS): (0, 16, 32, 64),
}
EDGES = [
    (platform, item, limit, Rank(place), Rank(place + 1))
    for (platform, item), limits in LIMITS.items()
    for place, limit in enumerate(limits, start=1)
]
ZERO = Counts(0, 0, 0, 0)
PC_GOOD = Counts(8, 64, 8, 128)
OTHERS = (Tool.MAGICA_CLOTH_2, Tool.KAWAII_PHYSICS, Tool.ANIM_DYNAMICS, Tool.CHAOS_CLOTH, Tool.CHIFFON)
VRM = (Tool.UNIVRM, Tool.VRM4U, Tool.REFERENCE)
IDLE = Load(None, None, None)


@pytest.mark.parametrize(("platform", "item", "limit", "within", "beyond"), EDGES)
def test_上限ちょうどはその段で1つ超えると次の段になる(
    platform: Platform, item: Item, limit: int, within: Rank, beyond: Rank
) -> None:
    for value, expected in ((limit, within), (limit + 1, beyond)):
        grade = standards.graded(platform, replace(ZERO, **{FIELDS[item]: value}))
        assert grade.items == {**dict.fromkeys(Item, Rank.EXCELLENT), item: expected}
        assert grade.overall is expected


def test_総合は4項目のうち一番悪い段になる() -> None:
    assert standards.graded(PC, Counts(1, 65, 33, 32)).overall is Rank.VERY_POOR
    assert standards.graded(PC, Counts(1, 65, 9, 129)).overall is Rank.MEDIUM


def test_Goodの上限とその直後とPCとモバイルの取り違えを区別する() -> None:
    good = {platform: Target(platform, Rank.GOOD) for platform in Platform}
    (within,) = standards.physbone(PhysBone(PC, PC_GOOD), good[PC]).judgments
    (beyond,) = standards.physbone(PhysBone(PC, replace(PC_GOOD, colliders=9)), good[PC]).judgments
    (mobile,) = standards.physbone(PhysBone(MOBILE, PC_GOOD), good[MOBILE]).judgments
    assert [entry.outcome for entry in (within, beyond, mobile)] == [Outcome.PASS, Outcome.FAIL, Outcome.FAIL]
    assert (within.name, mobile.name) == ("PhysBone の項目の判定(PC)", "PhysBone の項目の判定(Mobile)")
    assert "直し方: Colliders を" in beyond.detail
    assert "総合 Good、目標 Good 以上" in within.detail


@pytest.mark.parametrize(("counted", "aimed"), [(PC, MOBILE), (MOBILE, PC)])
@pytest.mark.parametrize("counts", [ZERO, None])
def test_数えた対象と違うプラットフォームの目標は断る(
    counted: Platform, aimed: Platform, counts: Counts | None
) -> None:
    with pytest.raises(Rejected, match=rf"{counted.value} で数えた値を {aimed.value} の目標.*直し方"):
        standards.physbone(PhysBone(counted, counts), Target(aimed, Rank.GOOD))


@pytest.mark.parametrize(
    ("counts", "target", "outcome", "graded"),
    [
        (ZERO, Target(PC, Rank.EXCELLENT), Outcome.PASS, True),
        (ZERO, None, Outcome.NOT_APPLICABLE, True),
        (None, Target(PC, Rank.GOOD), Outcome.NOT_OBSERVED, False),
        (None, None, Outcome.NOT_OBSERVED, False),
    ],
)
def test_PhysBoneの判定はどの状態でも全体のランクでないと書く(
    counts: Counts | None, target: Target | None, outcome: Outcome, graded: bool
) -> None:
    found = standards.physbone(PhysBone(PC, counts), target)
    (judgment,) = found.judgments
    assert (judgment.name, judgment.outcome) == ("PhysBone の項目の判定(PC)", outcome)
    assert "アバター全体のランクではない" in judgment.detail
    assert (found.counts, found.grade is not None, found.basis) == (counts, graded, standards.VRCHAT)


@pytest.mark.parametrize("field", [entry.name for entry in fields(Counts)])
def test_負の数は断る(field: str) -> None:
    with pytest.raises(Rejected, match=rf"{field} の数が負\(-1\)。直し方"):
        replace(ZERO, **{field: -1})


def test_負のボーンの数は断る() -> None:
    with pytest.raises(Rejected, match=r"bones の数が負\(-2\)。直し方"):
        Body(-2, ZERO)


@pytest.mark.parametrize("tool", VRM)
@pytest.mark.parametrize(
    ("bones", "colliders", "outcomes"),
    [
        (200, 500, (Outcome.PASS, Outcome.PASS)),
        (201, 500, (Outcome.FAIL, Outcome.PASS)),
        (200, 501, (Outcome.PASS, Outcome.FAIL)),
    ],
)
def test_VRMの道具はclusterの上限ちょうどまで合格にする(
    tool: Tool, bones: int, colliders: int, outcomes: tuple[Outcome, Outcome]
) -> None:
    counts = replace(ZERO, colliders=colliders)
    found = standards.cluster(tool, Body(bones, counts))
    assert tuple(entry.outcome for entry in found.judgments) == outcomes
    assert all(("直し方" in entry.detail) == (entry.outcome is Outcome.FAIL) for entry in found.judgments)
    assert (found.tool, found.counts, found.grade) == (tool, counts, None)


def test_VRMの数が無ければ未観測でclusterの表は暫定と残す() -> None:
    found = standards.cluster(Tool.UNIVRM, None)
    assert [entry.outcome for entry in found.judgments] == [Outcome.NOT_OBSERVED] * 2
    assert found.counts is None
    assert found.basis is standards.CLUSTER
    assert not standards.CLUSTER.confirmed
    assert "本文は未確認" in standards.CLUSTER.note


@pytest.mark.parametrize("tool", OTHERS)
@pytest.mark.parametrize("counts", [PC_GOOD, None])
def test_公式の基準の無い道具は段を付けず適用外にする(tool: Tool, counts: Counts | None) -> None:
    found = standards.unranked(tool, counts)
    assert [entry.outcome for entry in found.judgments] == [Outcome.NOT_APPLICABLE]
    assert (found.tool, found.counts, found.grade, found.basis) == (tool, counts, None, None)
    with pytest.raises(Rejected, match=r"VRM の道具でない.*直し方"):
        standards.cluster(tool, None)


def test_基準のある道具を基準なしや別の基準で扱わない() -> None:
    assert {Tool.PHYSBONE, *VRM, *OTHERS} == set(Tool)
    for tool in (Tool.PHYSBONE, *VRM):
        with pytest.raises(Rejected, match=r"外の基準がある.*直し方"):
            standards.unranked(tool, ZERO)
    with pytest.raises(Rejected, match="PhysBone は VRM の道具でない"):
        standards.cluster(Tool.PHYSBONE, None)


@pytest.mark.parametrize(
    ("load", "budget", "cpu", "gpu"),
    [
        (Load(0.5, 1.0, 2.0), Budget(1.0, 2.0), Outcome.PASS, Outcome.PASS),
        (Load(0.5, 1.01, 2.0), Budget(1.0, 2.0), Outcome.FAIL, Outcome.PASS),
        (Load(0.5, 1.0, 2.01), Budget(1.0, 2.0), Outcome.PASS, Outcome.FAIL),
        (Load(0.5, 1.0, None), Budget(1.0, 2.0), Outcome.PASS, Outcome.NOT_OBSERVED),
        (Load(0.5, None, 2.0), Budget(1.0, 2.0), Outcome.NOT_OBSERVED, Outcome.PASS),
        (Load(0.5, 1.0, 2.0), Budget(), Outcome.NOT_APPLICABLE, Outcome.NOT_APPLICABLE),
        (Load(0.5, 1.0, 2.0), Budget(cpu_ms=1.0), Outcome.PASS, Outcome.NOT_APPLICABLE),
        (IDLE, Budget(), Outcome.NOT_OBSERVED, Outcome.NOT_OBSERVED),
        (Load(0.0, 0.0, -0.1), Budget(1.0, 2.0), Outcome.PASS, Outcome.PASS),
    ],
)
def test_CPUとGPUは別々に予算と比べ取れない値は未観測にする(
    load: Load, budget: Budget, cpu: Outcome, gpu: Outcome
) -> None:
    timing = standards.timed(load, budget)
    assert (timing.cpu.outcome, timing.gpu.outcome) == (cpu, gpu)


def test_CPUとGPUを足した単一の合否を作らない() -> None:
    assert [entry.name for entry in fields(standards.Timing)] == ["cpu", "gpu"]
    timing = standards.timed(Load(0.5, 0.9, 1.9), Budget(1.0, 2.0))
    assert timing.cpu.detail == "0.900 ms / 予算 1.000 ms(90.0%)"
    assert timing.gpu.detail == "1.900 ms / 予算 2.000 ms(95.0%)"


@pytest.mark.parametrize("value", [float("nan"), float("inf")])
def test_有限でない処理時間は断る(value: float) -> None:
    for values in ((value, None, None), (None, value, None), (None, None, value)):
        with pytest.raises(Rejected, match=r"有限でない.*直し方"):
            Load(*values)


def test_負のCPU時間とp50とp95の逆転は断る() -> None:
    for values in ((-0.1, None), (None, -0.1)):
        with pytest.raises(Rejected, match=r"CPU の処理時間が負.*直し方"):
            Load(*values, None)
    with pytest.raises(Rejected, match=r"p50 が p95 より大きい.*直し方"):
        Load(1.1, 1.0, None)
    assert Load(1.0, 1.0, None).cpu_p50_ms == 1.0


@pytest.mark.parametrize("value", [0.0, -1.0, float("nan"), float("inf")])
def test_正の数でない予算は断る(value: float) -> None:
    for values in ((value, None), (None, value)):
        with pytest.raises(Rejected, match=r"予算が正の数でない.*直し方"):
            Budget(*values)


def test_PhysBoneの表に判定と段と処理時間が並ぶ() -> None:
    found = standards.physbone(PhysBone(PC, Counts(33, 64, 4, 129)), Target(PC, Rank.GOOD))
    assert standards.report(found, Load(0.25, 0.5, None), Budget(1.0, 2.0)) == (
        "## 層② 外の公式の基準: PhysBone\n"
        "\n"
        "| 判定 | 結果 | 詳細 |\n"
        "| --- | --- | --- |\n"
        "| PhysBone の項目の判定(PC) | 不合格 | 総合 Very Poor、目標 Good 以上。4 項目だけの判定で、"
        "アバター全体のランクではない。直し方: Components、Collision Check Count を目標の上限まで減らす |\n"
        "\n"
        "基準: [VRChat Performance Ranks]"
        "(https://creators.vrchat.com/avatars/avatar-performance-ranking-system/)"
        "(2026-12-29、本文で確認)。4 項目だけの判定で、アバター全体のランクではない\n"
        "\n"
        "### 静的な数(VRChat と同じ 4 項目)\n"
        "\n"
        "| 項目 | 数 | ランク |\n"
        "| --- | --- | --- |\n"
        "| Components | 33 | Very Poor |\n"
        "| Affected Transforms | 64 | Good |\n"
        "| Colliders | 4 | Excellent |\n"
        "| Collision Check Count | 129 | Medium |\n"
        "\n"
        "### 処理時間(利用者が決めた予算。公式の基準ではない)\n"
        "\n"
        "| 判定 | 結果 | 詳細 |\n"
        "| --- | --- | --- |\n"
        "| CPU p95 | 合格 | 0.500 ms / 予算 1.000 ms(50.0%) |\n"
        "| GPU 差分 | 未観測 | GPU のタイムスタンプが取れていない。"
        "直し方: タイムスタンプの取れる環境で、道具を入れた実行と切った実行を測る |\n"
        "\n"
        "CPU p50(参考): 0.250 ms\n"
    )


def test_基準の無い道具の表は適用外と参考の数だけでランクを書かない() -> None:
    text = standards.report(standards.unranked(Tool.CHIFFON, Counts(1, 2, 3, 4)), IDLE, Budget())
    assert "| 公式の基準 | 適用外 |" in text
    assert "基準: なし\n" in text
    assert "| Components | 1 | — |" in text
    assert "CPU p50(参考): 未観測\n" in text
    assert not any(rank.label in text for rank in Rank)


def test_数の無いVRMの表は未観測と暫定値を書く() -> None:
    text = standards.report(standards.cluster(Tool.VRM4U, None), IDLE, Budget())
    assert "| Colliders | 未観測 | — |" in text
    assert "(2026-12-29、暫定値)。検索の結果だけで見た暫定値" in text


def imported(path: Path) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found |= {entry.name for entry in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            found |= {node.module, *(f"{node.module}.{entry.name}" for entry in node.names)}
    return {name for name in found if name.startswith("yurecheck.")}


def test_層2の判定は間接にも物差しを読み込まない() -> None:
    seen: set[str] = set()
    waiting = {"yurecheck.judge.standards"}
    while waiting:
        name = waiting.pop()
        seen.add(name)
        path = CORE / f"{name.replace('.', '/')}.py"
        if path.is_file():
            waiting |= imported(path) - seen
    assert "yurecheck.assets.census" in seen
    assert not [name for name in seen if name.startswith("yurecheck.ruler")]
