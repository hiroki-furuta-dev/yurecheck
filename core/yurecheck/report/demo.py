import argparse
import sys
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, fields, replace
from pathlib import Path

from yurecheck.engine.suite import Spring
from yurecheck.experiment.ledger import Axis, Entry, Ledger
from yurecheck.judge import promises, thresholds
from yurecheck.judge.thresholds import Thresholds
from yurecheck.metrics import breaking, swaying
from yurecheck.report import compare, diff, sample
from yurecheck.report.measure import Observed
from yurecheck.report.result import METRICS, table, written
from yurecheck.report.sample import Scenario, Shot
from yurecheck.trace import tags
from yurecheck.trace.manifest import Rejected
from yurecheck.trace.verdict import Outcome

LEAST_SWING = 0.5
BARS = "▁▂▃▄▅▆▇█"
WIDTH = 60


@dataclass(frozen=True)
class Seen:
    shot: Shot
    entry: Entry
    found: Observed


def seen(shot: Shot, scenario: Scenario, lines: Thresholds) -> Seen:
    entry, found = sample.observed(shot, scenario, lines)
    return Seen(shot, entry, found)


def established(found: Seen) -> Seen:
    if found.found.result.values.swing_m is None:
        reasons = "、".join(one.detail for one in found.found.breakage if one.outcome is not Outcome.PASS)
        raise Rejected(f"{found.shot.label}の軌跡を測れない: {reasons}。直し方: 計測の成立する軌跡のフォルダを渡す")
    return found


def bars(sizes: Sequence[float]) -> str:
    step = max(1, -(-len(sizes) // WIDTH))
    peaks = [max(sizes[start : start + step]) for start in range(0, len(sizes), step)]
    top = max(peaks)
    return "".join(BARS[0 if top == 0.0 else min(len(BARS) - 1, int(peak / top * len(BARS)))] for peak in peaks)


def played(current: Seen, source: str) -> list[str]:
    trace, figure = current.found.trace, current.found.figure
    sizes = swaying.sizes(trace, figure.bones, figure.part)
    fps = trace.manifest.dt_den / trace.manifest.dt_num
    return [
        f"- 軌跡: {source}",
        f"- 動き: {current.shot.motion}、{len(sizes)} 刻み({len(sizes) / fps:.3g} 秒、{fps:.3g} fps)",
        f"- 層①: {current.found.result.breakage.value}、計測: {current.found.result.status.value}",
        f"- 揺れの大きさ(左から右へ時間、一番高い所が {max(sizes) * 1000.0:.3g} mm):",
        "",
        f"    {bars(sizes)}",
    ]


def worst(current: Seen, every: int) -> list[str]:
    trace, figure, dent = current.found.trace, current.found.figure, current.found.dent
    marks = tags.read(trace.arrays["frame_tags"])
    tick = trace.manifest.dt_num / trace.manifest.dt_den
    peak = breaking.farthest(trace, figure.bones, figure.part)
    swung = f"揺れの最大は刻み {peak.frame} の {figure.bones.bones[peak.bone].name} で、{peak.value * 1000.0:.3g} mm"
    if dent is None or dent.place is None:
        return [f"体への食い込みは無い({every} 刻みごとに測った)。{swung}"]
    place = "、".join(f"{value:.3f}" for value in dent.place)
    return [
        f"- 刻み {dent.frame}({dent.frame * tick:.3g} 秒、区間 {marks[dent.frame].name})で、"
        f"体へ {dent.deepest_m * 1000.0:.3g} mm 食い込む",
        f"- 位置: ({place}) m(右手系、+Y 上、+Z 前)",
        f"- {swung}",
        f"- 食い込みは {every} 刻みごとに測った",
    ]


def allowed(candidate: Seen, current: Seen) -> bool:
    least, swing = current.found.result.values.swing_m, candidate.found.result.values.swing_m
    return (
        candidate.found.result.breakage is Outcome.PASS
        and least is not None
        and swing is not None
        and swing >= LEAST_SWING * least
    )


def rank(candidate: Seen) -> tuple[float, float, bool, float]:
    values = candidate.found.result.values
    found = (values.penetration_m, values.penetration_share, values.flutter_m)
    first, second, third = (float("inf") if value is None else value for value in found)
    return (first, second, values.unsettled, third)


def picked(candidates: Sequence[Seen], current: Seen) -> Seen:
    kept = [one for one in candidates if allowed(one, current)]
    if not kept:
        raise Rejected("条件を満たす候補が無い。直し方: 層①に合格し、揺れが今の設定の半分以上残る候補の軌跡を渡す")
    return min(kept, key=rank)


def weighed(current: Seen, candidates: Sequence[Seen], choice: Seen) -> list[str]:
    rows = [
        [
            one.shot.label,
            one.found.result.breakage.value,
            *(written(metric, one.found.result.values) for metric in METRICS),
            "—" if one is current else "選ぶ" if one is choice else "" if allowed(one, current) else "外す",
        ]
        for one in (current, *candidates)
    ]
    return [
        *table(("設定", "層①", *(metric.title for metric in METRICS), "選択"), rows),
        "",
        f"選び方: 層①に合格し、揺れが今の設定の {LEAST_SWING:.0%} 以上残る候補だけを残し"
        "(固めて貫通を消す抜け道を外す)、貫通の深さ、貫通の割合、収まるか、ばたつきの順に良いものを取る。"
        "候補は手で用意した設定で、探索の結果ではない。",
    ]


def applied(current: Seen, choice: Seen, scenario: Scenario) -> list[str]:
    rows: list[tuple[str, str, str]] = []
    for field in fields(Spring):
        old: object = getattr(current.shot.spring, field.name)
        new: object = getattr(choice.shot.spring, field.name)
        if old != new:
            rows.append((field.name, str(old), str(new)))
    trace = scenario.read(scenario.applied[choice.shot.case.name])
    blocked = promises.unobserved("適用", [trace, choice.found.trace], promises.OUTPUTS)
    if blocked is not None:
        return [*table(("つまみ", "今", "適用後"), rows), "", blocked.detail]
    changed = promises.differing([trace, choice.found.trace])
    outcome = f"{', '.join(changed)} が候補の軌跡と違う" if changed else "候補の軌跡とビット一致した"
    return [
        *table(("つまみ", "今", "適用後"), rows),
        "",
        f"今の設定の素材に、上の差分だけをつまみで入れて流した結果: {outcome}。",
    ]


def listed(scenario: Scenario, current: Seen, choice: Seen, lines: Thresholds) -> tuple[Ledger, dict[str, Seen]]:
    both = (current, choice)
    rows: list[tuple[Axis, Seen]] = [(axis, one) for axis in (Axis.A_BEFORE_AFTER, Axis.B_PROVENANCE) for one in both]
    for one in both:
        rows.append((Axis.C_UNSEEN, one))
        rows.extend((Axis.C_UNSEEN, seen(shot, scenario, lines)) for shot in scenario.unseen(one.shot))
    for one in both:
        others = scenario.others(one.shot)
        if others:
            rows.append((Axis.D_TOOLS_IN_ENGINE, one))
            rows.extend((Axis.D_TOOLS_IN_ENGINE, seen(shot, scenario, lines)) for shot in others)
    entries = tuple(replace(one.entry, axis=axis) for axis, one in rows)
    return Ledger(entries), {one.entry.execution_id: one for _, one in rows}


def carried(found: Mapping[str, Seen]) -> list[str]:
    rows = [
        [
            one.shot.label,
            one.shot.body.name,
            f"{one.shot.motion}({one.entry.condition.fps} fps)",
            one.found.result.breakage.value,
            *(written(metric, one.found.result.values) for metric in METRICS),
        ]
        for one in found.values()
        if one.shot.unseen_motion or one.shot.body is not sample.KNOWN_BODY
    ]
    return table(("設定", "体", "動き", "層①", *(metric.title for metric in METRICS)), rows)


def reproduced(scenario: Scenario, current: Seen, lines: Thresholds) -> list[str]:
    traces = [scenario.read(name) for name in scenario.repeats]
    judged = promises.determinism(traces)
    again = replace(current.shot, case=replace(current.shot.case, name=scenario.repeats[-1]))
    watched = diff.diff(current.found, seen(again, scenario, lines).found)
    return [
        f"- {judged.name}: {judged.outcome.value}。{judged.detail}",
        "- 同じ設定の2つの軌跡の回帰の見張り:",
        "",
        diff.report(watched).rstrip(),
    ]


def demoted(text: str) -> list[str]:
    return [f"#{line}" if line.startswith("#") else line for line in text.rstrip().splitlines()]


def report(scenario: Scenario, lines: Thresholds) -> str:
    current = established(seen(scenario.current, scenario, lines))
    candidates = [seen(shot, scenario, lines) for shot in scenario.candidates]
    choice = picked(candidates, current)
    ledger, results = listed(scenario, current, choice, lines)
    sections = (
        ("1. 動きを流す", played(current, scenario.source)),
        ("2. 最悪のフレームを見る", worst(current, scenario.every)),
        ("3. 候補の副作用を比べる", weighed(current, candidates, choice)),
        ("4. 差分を適用する", applied(current, choice, scenario)),
        ("5. 未知の条件", carried(results)),
        ("6. 再現", reproduced(scenario, current, lines)),
    )
    body = [line for title, found in sections for line in (f"## {title}", "", *found, "")]
    comparison = compare.report(ledger, [one.found.result for one in results.values()])
    return "\n".join(("# Yurecheck デモ", "", *body, *demoted(comparison))) + "\n"


def main(arguments: Sequence[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m yurecheck.report.demo",
        description="軌跡から、判定と比較表を1枚のレポートにして標準出力へ出す",
    )
    parser.add_argument(
        "directory",
        nargs="?",
        type=Path,
        metavar="結果のフォルダ",
        help="runs/unity/results.tar.xz を展開した中の、run のあるフォルダ。省くと同梱の合成の軌跡を使う",
    )
    given: object = getattr(parser.parse_args(arguments), "directory", None)
    lines = thresholds.load()
    try:
        with tempfile.TemporaryDirectory() as made:
            scenario = sample.recorded(given, lines) if isinstance(given, Path) else sample.synthetic(Path(made), lines)
            text = report(scenario, lines)
    except Rejected as error:
        sys.stderr.write(f"{error}\n")
        return 1
    sys.stdout.buffer.write(text.encode("utf-8"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
