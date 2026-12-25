from collections.abc import Sequence

from yurecheck.assets.skeleton import Skeleton
from yurecheck.ext import arrays, jsonvalue
from yurecheck.judge.promises import OUTPUTS, REPEATS, differing, unobserved
from yurecheck.judge.thresholds import Thresholds
from yurecheck.metrics import breaking
from yurecheck.metrics.breaking import Part
from yurecheck.trace.store import Trace
from yurecheck.trace.verdict import Judgment, Outcome

NEEDED = ("bones/primary", "bones/pos")
STRETCH_LINE = "L1.stretch_rel"
FLOOR = "L1.length_floor_m"
SWING_LINE = "L1.swing_ratio"
SPEED_LINE = "L1.speed_heights"
HIGH_LINE = "L1.repeat_p99_m"
MOST_LINE = "L1.repeat_max_m"
TURN_LINE = "L1.repeat_deg"


def unready(name: str, traces: Sequence[Trace], needed: Sequence[str]) -> Judgment | None:
    if any(not trace.manifest.tool_enabled for trace in traces):
        return Judgment(name, Outcome.NOT_APPLICABLE, "道具を切った実行。層①は道具を入れた実行で判定する")
    blocked = unobserved(name, traces, needed)
    if blocked is not None:
        return blocked
    if any(arrays.nonfinite(trace.arrays["bones/primary"]) for trace in traces if "bones/primary" in needed):
        return Judgment(
            name, Outcome.NOT_OBSERVED, "一次姿勢に有限でない値がある。直し方: 道具に渡す前の動きの読み込みを直す"
        )
    return None


def finite(trace: Trace) -> Judgment:
    name = "層① 非有限"
    found = breaking.nonfinite(trace)
    if trace.manifest.tool_enabled and found:
        shown = "、".join(f"{array} に {count} 個" for array, count in found.items())
        return Judgment(
            name,
            Outcome.FAIL,
            f"NaN か無限大がある: {shown}。直し方: その値が出た最初の刻みの、道具の設定と入力を確かめる",
        )
    blocked = unready(name, [trace], (*NEEDED, *OUTPUTS))
    return blocked or Judgment(name, Outcome.PASS, "出力の配列は全部有限")


def stretch(trace: Trace, bones: Skeleton, lines: Thresholds) -> Judgment:
    name = "層① 骨の伸び"
    blocked = unready(name, [trace], NEEDED)
    if blocked is not None:
        return blocked
    peak = breaking.stretch(trace, bones, lines.value(FLOOR))
    line = lines.value(STRETCH_LINE)
    detail = f"骨の長さのずれは最大 {peak.value:.3g} 倍(線は {line:.3g})"
    if peak.value > line:
        return Judgment(
            name,
            Outcome.FAIL,
            f"{detail}。フレーム {peak.frame} の {bones.bones[peak.bone].name}。"
            "直し方: 長さの拘束の強さと反復の数、骨への書き戻しの順を確かめる",
        )
    return Judgment(name, Outcome.PASS, detail)


def swing(trace: Trace, bones: Skeleton, part: Part, lines: Thresholds) -> Judgment:
    name = f"層① 発散の変位({part.name})"
    blocked = unready(name, [trace], NEEDED)
    if blocked is not None:
        return blocked
    length = breaking.reach(trace, bones, part)
    if not length > 0.0:
        return Judgment(
            name, Outcome.NOT_OBSERVED, "部位の長さが 0。直し方: 根元から先端まで、離れた2本以上の骨を部位に書く"
        )
    peak = breaking.farthest(trace, bones, part)
    ratio, line = peak.value / length, lines.value(SWING_LINE)
    detail = f"揺れの大きさは最大で部位の長さの {ratio:.3g} 倍、{peak.value * 1000.0:.3g} mm(線は {line:.3g} 倍)"
    if ratio > line:
        return Judgment(
            name,
            Outcome.FAIL,
            f"{detail}。フレーム {peak.frame} の {bones.bones[peak.bone].name}。"
            "直し方: 鎖の根元が体に付いているか、刻みと剛性の組み合わせで計算が発散していないかを確かめる",
        )
    return Judgment(name, Outcome.PASS, detail)


def speed(trace: Trace, bones: Skeleton, part: Part, lines: Thresholds) -> Judgment:
    name = f"層① 発散の速さ({part.name})"
    blocked = unready(name, [trace], NEEDED)
    if blocked is not None:
        return blocked
    height = jsonvalue.member(trace.manifest.raw, "asset").get("height_m")
    if isinstance(height, bool) or not isinstance(height, int | float) or not height > 0.0:
        return Judgment(name, Outcome.NOT_OBSERVED, "目録に身長が無い。直し方: asset.height_m に、体の高さを m で書く")
    peak = breaking.fastest(trace, bones, part)
    ratio, line = peak.value / height, lines.value(SPEED_LINE)
    detail = f"揺れの速さは最大で1秒に身長の {ratio:.3g} 倍、{peak.value:.3g} m/s(線は {line:.3g} 倍)"
    if ratio > line:
        return Judgment(
            name,
            Outcome.FAIL,
            f"{detail}。フレーム {peak.frame} の {bones.bones[peak.bone].name}。"
            "直し方: 刻みを細かくするか、剛性と抗力を計算が安定する範囲に戻す",
        )
    return Judgment(name, Outcome.PASS, detail)


def matched(name: str, traces: Sequence[Trace], lines: Thresholds) -> Judgment:
    blocked = unready(name, traces, OUTPUTS)
    if blocked is not None:
        return blocked
    if len({trace.manifest.run_id for trace in traces}) != 1 or len({trace.manifest.frames for trace in traces}) != 1:
        return Judgment(
            name, Outcome.NOT_OBSERVED, "run_id か刻みの数の違う実行が混ざっている。直し方: 同じ入力の実行だけを渡す"
        )
    found = breaking.spread(traces[0], traces[1:])
    detail = (
        f"{len(traces)} 本の差は、位置の 99 % 点 {found.high:.3g} m、最大 {found.most:.3g} m、"
        f"向きの最大 {found.turn:.3g} 度"
    )
    if all(trace.manifest.tool_determinism == "deterministic" for trace in traces):
        if differing(traces):
            return Judgment(
                name,
                Outcome.FAIL,
                f"{detail}。決定的と申告した道具なのに、ビットが一致しない。"
                "直し方: 前の実行の状態・乱数・並列の順が残っていないかを確かめる",
            )
        return Judgment(name, Outcome.PASS, f"{detail}(ビット一致)")
    limits = (lines.value(HIGH_LINE), lines.value(MOST_LINE), lines.value(TURN_LINE))
    shown = f"{detail}(線は {limits[0]:.3g} m、{limits[1]:.3g} m、{limits[2]:.3g} 度)"
    if any(value > limit for value, limit in zip((found.high, found.most, found.turn), limits, strict=True)):
        return Judgment(
            name, Outcome.FAIL, f"{shown}。直し方: 前の実行の状態と、刻みごとの反復の数が残っていないかを確かめる"
        )
    return Judgment(name, Outcome.PASS, shown)


def repeated(traces: Sequence[Trace], lines: Thresholds) -> Judgment:
    name = "層① 反復の不一致"
    if len(traces) < REPEATS:
        return Judgment(
            name, Outcome.NOT_OBSERVED, f"反復が {len(traces)} 本。直し方: 同じ入力の実行を {REPEATS} 本そろえる"
        )
    return matched(name, traces, lines)


def carried(plain: Trace, reordered: Trace, lines: Thresholds) -> Judgment:
    return matched("層① 状態の持ち越し", [plain, reordered], lines)


def layer(found: Sequence[Judgment]) -> Outcome:
    outcomes = {entry.outcome for entry in found}
    for outcome in (Outcome.FAIL, Outcome.NOT_OBSERVED, Outcome.PASS):
        if outcome in outcomes:
            return outcome
    return Outcome.NOT_APPLICABLE
