import functools
import math
from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path

import pytest
from yurecheck.assets import skeleton
from yurecheck.engine import job, suite
from yurecheck.experiment.ledger import (
    Axis,
    Condition,
    Config,
    Engine,
    Entry,
    Familiarity,
    Instrument,
    Mode,
    Origin,
    Runtime,
    Subject,
)
from yurecheck.ext import arrays
from yurecheck.ext.arrays import Floats
from yurecheck.ext.jsonvalue import Json
from yurecheck.judge import thresholds
from yurecheck.judge.standards import Tool
from yurecheck.metrics.breaking import Part
from yurecheck.report import diff, measure
from yurecheck.report.diff import Mark, Tolerance, Verdict
from yurecheck.report.measure import Figure, Observed
from yurecheck.report.result import METRICS, Values
from yurecheck.synthetic import chain, player, scene
from yurecheck.synthetic.header import Engine as EngineName
from yurecheck.trace import store, summary
from yurecheck.trace.manifest import Rejected
from yurecheck.trace.verdict import Outcome, Status

LINES = thresholds.load()
FIGURE = Figure(chain.SKELETON, Part("tail", (4, 5, 6)))
FRAMES = 40
FULL = Values(0.01, 0.1, 0.004, 0.1, 0.002, 0.3, 1.0)


def row(engine: Engine = Engine.UNITY, tool: Tool = Tool.REFERENCE, axis: Axis = Axis.D_TOOLS_IN_ENGINE) -> Entry:
    return Entry(
        axis,
        Condition(
            Subject("鎖", "1" * 64, Familiarity.KNOWN),
            Subject("揺すり", "2" * 64, Familiarity.KNOWN),
            Config(Origin.DEFAULT, "3" * 64),
            Runtime(engine, "1", "player", "none", "c"),
            Instrument(tool, "1", "cpu"),
            Mode.P,
            60,
        ),
    )


def made(
    directory: Path,
    moved: Mapping[tuple[int, int], float] | None = None,
    engine: EngineName = "unity",
    frames: int = FRAMES,
    sections: Mapping[str, Mapping[str, Json]] | None = None,
) -> Observed:
    plain = scene.recording(engine, frames, 60)
    points: Floats = arrays.floats(plain.arrays["bones/pos"])
    for (frame, bone), size in (moved or {}).items():
        points[frame, bone, 1] += size
    loaded = {**plain.arrays, "bones/pos": arrays.view(arrays.block(points, "<f4"))}
    header = dict(plain.header)
    for name, members in (sections or {}).items():
        old = header[name]
        assert isinstance(old, Mapping)
        header[name] = {**old, **members}
    store.write(directory, replace(plain, header=header, arrays=loaded, summary=summary.count(loaded, plain.ticks)))
    tool = Tool.PHYSBONE if (sections or {}).get("tool", {}).get("name") == "PhysBone" else Tool.REFERENCE
    return measure.observe(row(Engine(engine), tool), store.read(directory), FIGURE, LINES)


@pytest.fixture(name="base", scope="module")
def prepared(tmp_path_factory: pytest.TempPathFactory) -> Observed:
    found = made(tmp_path_factory.mktemp("base"))
    return valued(found, FULL)


def valued(found: Observed, values: Values) -> Observed:
    return replace(found, result=replace(found.result, values=values))


def test_同じ軌跡は回帰なしで_差の場所も無い(base: Observed) -> None:
    found = diff.diff(base, base)
    assert found.verdict is Verdict.NONE
    assert found.gap is None
    assert {change.mark for change in found.changes} == {Mark.SAME}
    text = diff.report(found)
    assert text.startswith("判定: **回帰なし**\n")
    assert "差なし" in text


def test_最も差の大きい刻みと部位を出す(base: Observed, tmp_path: Path) -> None:
    after = made(tmp_path, {(7, 5): 0.000002, (11, 6): 0.000005, (20, 1): 0.000003})
    found = diff.diff(base, valued(after, FULL))
    assert found.gap is not None
    assert (found.gap.frame, found.gap.bone, found.gap.part) == (11, "chain2", "tail")
    assert found.gap.distance_m == pytest.approx(0.000005, abs=2e-7)
    assert "刻み 11 の chain2(部位 tail)、0.00" in diff.report(found)
    assert found.verdict is Verdict.NONE


def test_部位の外の骨の差は骨の名前だけで出す(base: Observed, tmp_path: Path) -> None:
    found = diff.diff(base, valued(made(tmp_path, {(0, 1): 0.00002}), FULL))
    assert "刻み 0 の marker_left、0.02" in diff.report(found)


def test_層1の合格が不合格になれば回帰_逆は回帰でない(base: Observed, tmp_path: Path) -> None:
    broken = valued(made(tmp_path, {(11, 6): 0.05}), FULL)
    found = diff.diff(base, broken)
    assert found.verdict is Verdict.REGRESSED
    turned = [turn.name for turn in found.turns if turn.before is not turn.after]
    assert turned == ["層① 骨の伸び"]
    assert "| 層① 骨の伸び | 合格 | 不合格 | 変化あり |" in diff.report(found)
    assert diff.diff(broken, base).verdict is Verdict.NONE
    assert diff.diff(broken, broken).verdict is Verdict.NONE


def test_有限でない値が出たら_破綻と場所を出す(base: Observed, tmp_path: Path) -> None:
    after = made(tmp_path, {(9, 5): math.nan})
    assert after.result.breakage is Outcome.FAIL
    assert after.result.values == Values()
    found = diff.diff(base, after)
    assert found.verdict is Verdict.REGRESSED
    assert "刻み 9 の chain1(部位 tail)、有限でない値" in diff.report(found)


@pytest.mark.parametrize("index", range(len(METRICS)))
def test_指標ごとに許容幅を超えた悪化だけを回帰にする(base: Observed, index: int) -> None:
    metric = METRICS[index]
    names = ("penetration_m", "penetration_share", "flutter_m", "swing_m", "lift_m", "settling_s", "load_ms")
    width = Tolerance().widths[metric.name]
    old = metric.pick(FULL)
    assert old is not None

    def moved(size: float) -> diff.Regression:
        values = functools.partial(replace, FULL)(**{names[index]: old + size * width})
        return diff.diff(base, valued(base, values))

    assert moved(0.9).verdict is Verdict.NONE
    worse = moved(1.1)
    assert worse.verdict is Verdict.REGRESSED
    assert [change.metric.name for change in worse.changes if change.mark is Mark.WORSE] == [metric.name]
    better = moved(-1.1)
    expected = Mark.WORSE if metric.name == "揺れ" else Mark.BETTER
    assert better.changes[index].mark is expected
    assert better.verdict is (Verdict.REGRESSED if metric.name == "揺れ" else Verdict.NONE)


def test_許容の幅は渡して変えられる(base: Observed) -> None:
    after = valued(base, replace(FULL, load_ms=1.5))
    assert diff.diff(base, after).verdict is Verdict.REGRESSED
    wide = Tolerance({**Tolerance().widths, "負荷": 1.0})
    assert diff.diff(base, after, wide).verdict is Verdict.NONE


@pytest.mark.parametrize("widths", [{}, {**Tolerance().widths, "負荷": -1.0}, {**Tolerance().widths, "負荷": math.nan}])
def test_欠けた許容の幅や負の幅は拒む(widths: Mapping[str, float]) -> None:
    with pytest.raises(Rejected, match=r"許容の幅が.*直し方: "):
        Tolerance(widths)


def test_測れなくなった値は_改善にも回帰なしにもしない(base: Observed) -> None:
    lost = diff.diff(base, valued(base, replace(FULL, lift_m=None)))
    assert lost.verdict is Verdict.UNDECIDED
    assert "| 浮き mm | 2 | — | — | 0.5 | 測れなくなった |" in diff.report(lost)
    gained = diff.diff(valued(base, replace(FULL, lift_m=None)), base)
    assert (gained.verdict, gained.changes[4].mark) == (Verdict.NONE, Mark.GAINED)
    never = valued(base, replace(FULL, lift_m=None))
    assert diff.diff(never, never).changes[4].mark is Mark.MISSING


def test_収まらなくなったら回帰_収まるようになったら改善(base: Observed) -> None:
    never = valued(base, replace(FULL, settling_s=None, unsettled=True))
    found = diff.diff(base, never)
    assert (found.verdict, found.changes[5].mark) == (Verdict.REGRESSED, Mark.WORSE)
    assert "| 収まり 秒 | 0.3 | 収まらず | — | 0.05 | 悪化 |" in diff.report(found)
    assert diff.diff(never, base).changes[5].mark is Mark.BETTER


def test_計測不成立は回帰と分けて_判定できないと書く(base: Observed) -> None:
    unread = replace(
        base,
        breakage=tuple(replace(one, outcome=Outcome.NOT_OBSERVED) for one in base.breakage),
        result=replace(base.result, status=Status.NOT_ESTABLISHED, breakage=Outcome.NOT_OBSERVED),
    )
    found = diff.diff(base, unread)
    assert found.verdict is Verdict.UNDECIDED
    assert "計測: 前 成立、後 計測不成立" in diff.report(found)
    hidden = replace(base, breakage=(replace(base.breakage[0], outcome=Outcome.NOT_OBSERVED), *base.breakage[1:]))
    assert diff.diff(base, hidden).verdict is Verdict.UNDECIDED


def test_動きか刻みの違う軌跡は比べない(base: Observed, tmp_path: Path) -> None:
    with pytest.raises(Rejected, match=r"刻みの数が違い.*直し方: "):
        diff.diff(base, made(tmp_path / "short", frames=FRAMES - 1))
    other = made(tmp_path / "other", sections={"motion": {"sha256": "9" * 64}})
    with pytest.raises(Rejected, match=r"動きが違い.*直し方: "):
        diff.diff(base, other)


def test_骨格の定義や判定の項目が合わない結果は比べない(base: Observed) -> None:
    short = replace(chain.SKELETON, bones=chain.SKELETON.bones[:-1])
    with pytest.raises(Rejected, match=r"骨の位置の形 .*直し方: "):
        diff.diff(base, replace(base, figure=replace(FIGURE, bones=short)))
    with pytest.raises(Rejected, match=r"判定の項目が2つの結果で違う.*直し方: "):
        diff.diff(base, replace(base, breakage=base.breakage[1:]))


def test_PhysBoneの軌跡は別のエンジンの軌跡と比べない(base: Observed, tmp_path: Path) -> None:
    physbone = made(tmp_path / "physbone", sections={"tool": {"name": "PhysBone"}})
    unreal = made(tmp_path / "unreal", engine="unreal")
    assert diff.diff(physbone, base).statuses == (Status.ESTABLISHED, Status.ESTABLISHED)
    for pair in ((physbone, unreal), (unreal, physbone)):
        with pytest.raises(Rejected, match=r"PhysBone をエンジン unreal.*直し方: "):
            diff.diff(*pair)


def test_台帳の行と違う条件の軌跡は結び付けない(base: Observed) -> None:
    trace = base.trace
    condition = row().condition
    for changed, name in (
        (replace(condition, mode=Mode.R), "モード"),
        (replace(condition, fps=30), "fps"),
        (replace(condition, instrument=replace(condition.instrument, tool=Tool.PHYSBONE)), "PhysBone か"),
        (replace(condition, runtime=replace(condition.runtime, engine=Engine.UNREAL)), "エンジン"),
    ):
        with pytest.raises(Rejected, match=rf"合わない: {name}\(台帳 .*直し方: "):
            measure.observe(Entry(Axis.D_TOOLS_IN_ENGINE, changed), trace, FIGURE, LINES)


def test_コマンドは回帰なしを0_回帰ありを2で返し_表を出す(tmp_path: Path, capfd: pytest.CaptureFixture[str]) -> None:
    before, after = tmp_path / "before", tmp_path / "after"
    made(before)
    made(after, {(11, 6): 0.05})
    assert diff.main([str(before), str(before)]) == 0
    same = capfd.readouterr()
    assert same.out.startswith("判定: **回帰なし**\n") and same.err == ""
    assert "計測: 前 成立、後 成立" in same.out
    assert "| 貫通の深さ mm | — | — | — | 0.5 | 未観測 |" in same.out
    assert diff.main([str(before), str(after)]) == 2
    worse = capfd.readouterr().out
    assert worse.startswith("判定: **回帰あり**\n")
    assert "| 層① 骨の伸び | 合格 | 不合格 | 変化あり |" in worse
    assert "刻み 11 の chain2(部位 chain)、50 mm" in worse


def test_コマンドは人型の骨格も_素材の名前から選ぶ(tmp_path: Path, capfd: pytest.CaptureFixture[str]) -> None:
    ticks = [job.Tick(suite.swaying(frame)) for frame in range(FRAMES)]
    for name, spring in (("loose", suite.SWAYING), ("stiff", suite.STIFF)):
        case = suite.case(name, job.Tool.REFERENCE, spring, ticks)
        store.write(tmp_path / name, player.simulated(case.job, spring))
    loose, stiff = str(tmp_path / "loose"), str(tmp_path / "stiff")
    assert diff.main([loose, loose]) == 0
    assert "計測: 前 成立、後 成立" in capfd.readouterr().out
    assert diff.main([loose, stiff]) == 2
    assert "の chain3(部位 chain)、" in capfd.readouterr().out
    made(tmp_path / "other")
    assert diff.main([loose, str(tmp_path / "other")]) == 3
    assert "素材 synthetic-chain、synthetic-humanoid の骨格を" in capfd.readouterr().err


def test_コマンドは壊れた記録を_判定できないとして3で返す(tmp_path: Path, capfd: pytest.CaptureFixture[str]) -> None:
    before, after = tmp_path / "before", tmp_path / "after"
    made(before)
    made(after)
    (after / "engine_summary.json").write_text("{}", encoding="utf-8")
    assert diff.main([str(before), str(after)]) == 3
    shown = capfd.readouterr().out
    assert shown.startswith("判定: **判定できない")
    assert "計測: 前 成立、後 計測不成立" in shown


def test_コマンドは座標の合わない記録を_判定できないとして3で返す(
    tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    before, after = tmp_path / "before", tmp_path / "after"
    made(before)
    made(after, sections={"coordinates": {"winding_reversed": False}})
    assert store.read(after).status is Status.ESTABLISHED
    assert diff.main([str(before), str(after)]) == 3
    assert "計測: 前 成立、後 計測不成立" in capfd.readouterr().out


def test_コマンドは骨格と部位を渡せる(tmp_path: Path, capfd: pytest.CaptureFixture[str]) -> None:
    sections = {"asset": {"id": "my-avatar", "sha256": "7" * 64}}
    before, after, bones = tmp_path / "before", tmp_path / "after", tmp_path / "bones.json"
    made(before, sections=sections)
    made(after, {(11, 6): 0.000005}, sections=sections)
    bones.write_text(skeleton.text(chain.SKELETON), encoding="utf-8")
    both = [str(before), str(after)]
    assert diff.main(both) == 3
    assert "素材 my-avatar の骨格を" in capfd.readouterr().err
    given = [*both, "--skeleton", str(bones), "--part"]
    assert diff.main([*given, "chain1", "chain2"]) == 0
    shown = capfd.readouterr().out
    assert "層① 発散の変位(chain1)" in shown and "刻み 11 の chain2(部位 chain1)、0.00" in shown
    for names, why in (
        (["chain0", "tail"], "骨格に無い骨: tail"),
        (["chain1"], "2本以上"),
        (["chain1", "chain1"], "2本以上"),
        (["root", "chain0"], "2本以上"),
    ):
        assert diff.main([*given, *names]) == 3
        shown = capfd.readouterr().err
        assert why in shown and "直し方: " in shown


def test_コマンドは同梱の骨格でも部位を選べる(tmp_path: Path, capfd: pytest.CaptureFixture[str]) -> None:
    made(tmp_path)
    assert diff.main([str(tmp_path), str(tmp_path), "--part", "chain0", "chain1"]) == 0
    assert "層① 発散の変位(chain0)" in capfd.readouterr().out


def test_コマンドは読めない入力を3で返し_直し方を出す(tmp_path: Path, capfd: pytest.CaptureFixture[str]) -> None:
    good, short, binary = tmp_path / "good", tmp_path / "short", tmp_path / "binary.json"
    made(good)
    made(short, frames=FRAMES - 1)
    binary.write_bytes(b"\xff")
    for given, why in (
        ([good, tmp_path / "none"], "目録を読めない"),
        ([good, short], "刻みの数が違い"),
        ([good, good, "--skeleton", tmp_path / "none.json", "--part", "chain0", "chain1"], "骨格の定義を読めない"),
        ([good, good, "--skeleton", binary, "--part", "chain0", "chain1"], "骨格の定義を読めない"),
    ):
        assert diff.main([str(part) for part in given]) == 3
        found = capfd.readouterr()
        assert found.out == ""
        assert why in found.err and "直し方: " in found.err


@pytest.mark.parametrize("given", [[], ["a"], ["a", "b", "c"], ["a", "b", "--json"], ["a", "b", "--skeleton", "c"]])
def test_コマンドの引数の誤りは4で終わる(given: list[str], capfd: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as ended:
        diff.main(given)
    assert ended.value.code == 4
    assert "python -m yurecheck diff" in capfd.readouterr().err
