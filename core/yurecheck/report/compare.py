import statistics
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

from yurecheck.experiment import ledger
from yurecheck.experiment.ledger import Axis, Condition, Cross, Engine, Entry, Familiarity, Forces, Ledger, Origin
from yurecheck.report.result import METRICS, NOTHING, SETTLING, UNSETTLED, Metric, Result, table
from yurecheck.trace.manifest import Rejected
from yurecheck.trace.verdict import Outcome, Status

BASE_FPS = 60
BASE_FORCES = Forces()
SHOWN = 12
TITLES: Mapping[Axis, str] = {
    Axis.A_BEFORE_AFTER: "軸 A 元の設定と候補",
    Axis.B_PROVENANCE: "軸 B 設定の出どころ",
    Axis.C_UNSEEN: "軸 C 未知の条件",
    Axis.D_TOOLS_IN_ENGINE: "軸 D 同じエンジンの中の道具",
    Axis.E_CROSS_ENGINE: "軸 E エンジンと道具の組の差",
}
ORIGINS: Mapping[Origin, str] = {
    Origin.DEFAULT: "既定",
    Origin.AUTO: "自動",
    Origin.LLM: "LLM",
    Origin.HAIRDECK: "HairDeck",
    Origin.YURECHECK: "Yurecheck",
}
ENGINES: Mapping[Engine, str] = {Engine.UNITY: "Unity", Engine.UNREAL: "UE"}
CROSSES: Mapping[Cross, str] = {
    Cross.E0_PRIMARY: "一次姿勢の対照(道具を切る)",
    Cross.E1_REFERENCE: "参照の DLL",
    Cross.E2_EXISTING_PAIR: "既存の対",
    Cross.E3_ACROSS_TOOLS: "道具をまたぐ対",
    Cross.E4_MATCHED: "合わせ込み",
    Cross.E5_CORE_PORTABILITY: "核の移植性",
}
SEEN: Mapping[Familiarity, str] = {Familiarity.KNOWN: "既知", Familiarity.UNSEEN: "未知"}
PAIR_NOTE = (
    "注: この軸の差は「エンジンと道具の組」の差。エンジンだけを替えた比較ではないので、"
    "エンジン単体の効果とは読めない(J24)。つまみは道具どうしで対応しないので、結果だけを比べる。"
)
PORTABLE_NOTE = "E5 は、同じ Python の核が両エンジンの軌跡を同じ手順で判定できたかを、完了と計測不成立の数で見る。値の差は出さない。"
STAGE_NOTE = (
    "「直した」とは書かない。そう書く条件(取り置きと人の2本の比較の両方の改善、J46)は、この表では確かめていない。"
)

type Results = Mapping[str, Result]
type Label = Callable[[Entry], str]


@dataclass(frozen=True)
class Tally:
    rows: int
    done: int
    unestablished: int
    broken: int
    unofficial: int


def share(done: int, whole: int) -> str:
    return f"{done}/{whole}({done * 1000 // whole / 10}%)" if whole else f"0/0({NOTHING})"


def matched(found: Ledger, results: Sequence[Result]) -> Results:
    known = {entry.execution_id for entry in found.entries}
    linked: dict[str, Result] = {}
    for result in results:
        if result.execution_id not in known:
            raise Rejected(
                f"台帳に無い実行の結果がある: {result.execution_id[:SHOWN]}。"
                "直し方: 条件の hash が一致する台帳の行を足すか、その結果を外す"
            )
        if result.execution_id in linked:
            raise Rejected(
                f"同じ実行の結果が2つある: {result.execution_id[:SHOWN]}。"
                "直し方: 1つにする。反復なら repeat を変えて別の実行にする"
            )
        linked[result.execution_id] = result
    return linked


def tallied(entries: Sequence[Entry], results: Results) -> Tally:
    found = [results[entry.execution_id] for entry in entries if entry.execution_id in results]
    return Tally(
        len(entries),
        len(found),
        sum(one.status is Status.NOT_ESTABLISHED for one in found),
        sum(one.breakage is Outcome.FAIL for one in found),
        sum(one.official is Outcome.FAIL for one in found),
    )


def middle(values: Sequence[float | None], show: Callable[[float | None], str]) -> str:
    kept = [value for value in values if value is not None]
    if not kept:
        return NOTHING
    count = "" if len(kept) == len(values) else f" (n={len(kept)}/{len(values)})"
    return f"{show(statistics.median(kept))}{count}"


def established(entry: Entry, results: Results, metric: Metric) -> float | None:
    found = results.get(entry.execution_id)
    return metric.pick(found.values) if found is not None and found.status is Status.ESTABLISHED else None


def measured(metric: Metric, entries: Sequence[Entry], results: Results) -> str:
    text = middle([established(entry, results, metric) for entry in entries], metric.shown)
    if metric is not SETTLING:
        return text
    kept = [results[entry.execution_id] for entry in entries if entry.execution_id in results]
    never = sum(one.status is Status.ESTABLISHED and one.values.unsettled for one in kept)
    return f"{text}、{UNSETTLED} {never}" if never else text


def summary(label: str, entries: Sequence[Entry], results: Results) -> list[str]:
    tally = tallied(entries, results)
    return [
        label,
        share(tally.done, tally.rows),
        str(tally.unestablished),
        str(tally.broken),
        str(tally.unofficial),
        *(measured(metric, entries, results) for metric in METRICS),
    ]


HEAD = (
    "完了",
    "計測不成立",
    "破綻(層①)",
    "層② 不合格",
    *(metric.title for metric in METRICS),
)


def grouped(entries: Sequence[Entry], label: Label) -> dict[str, list[Entry]]:
    found: dict[str, list[Entry]] = {}
    for entry in entries:
        found.setdefault(label(entry), []).append(entry)
    return found


def summaries(title: str, entries: Sequence[Entry], label: Label, results: Results) -> list[str]:
    rows = [summary(name, group, results) for name, group in grouped(entries, label).items()]
    return table((title, *HEAD), rows)


def candidate(entry: Entry) -> bool:
    return entry.condition.config.origin is Origin.YURECHECK


def stage(entry: Entry) -> str:
    return "候補" if candidate(entry) else "元の設定"


def pairing(entry: Entry) -> str:
    instrument = entry.condition.instrument
    tool = instrument.tool.value if instrument.enabled else "道具なし"
    return f"{ENGINES[entry.condition.runtime.engine]} × {tool}"


def staged(entry: Entry) -> str:
    return f"{pairing(entry)}、{stage(entry)}"


def origin(entry: Entry) -> str:
    return f"{ORIGINS[entry.condition.config.origin]}、{pairing(entry)}"


type Pair = tuple[Entry, Entry]


def changes(pairs: Mapping[str, Sequence[Pair]], results: Results) -> list[str]:
    rows: list[list[str]] = []
    for name, group in pairs.items():
        gaps = [
            [
                None if first is None or second is None else second - first
                for before, after in group
                for first, second in ((established(before, results, metric), established(after, results, metric)),)
            ]
            for metric in METRICS
        ]
        done = sum(before.execution_id in results and after.execution_id in results for before, after in group)
        rows.append(
            [
                name,
                share(done, len(group)),
                *(middle(values, metric.signed) for metric, values in zip(METRICS, gaps, strict=True)),
            ]
        )
    return table(("差(後 − 前)", "そろった組", *(metric.title for metric in METRICS)), rows)


def joined(
    firsts: Sequence[Entry], seconds: Sequence[Entry], place: Callable[[Condition], str]
) -> tuple[list[Pair], int]:
    waiting: dict[str, list[Entry]] = {}
    for entry in seconds:
        waiting.setdefault(place(entry.condition), []).append(entry)
    pairs = [(first, second) for first in firsts for second in waiting.get(place(first.condition), [])]
    used = {id(entry) for pair in pairs for entry in pair}
    return pairs, sum(id(entry) not in used for entry in (*firsts, *seconds))


def same_run(found: Condition) -> str:
    return ledger.key({**ledger.surroundings(found), **ledger.machinery(found)})


def same_input(found: Condition) -> str:
    return ledger.key(ledger.surroundings(found))


def alone(count: int) -> list[str]:
    return [f"組になる相手の無い行: {count} 行(差に入れていない)"] if count else []


def before_after(entries: Sequence[Entry], results: Results) -> list[str]:
    before = [entry for entry in entries if not candidate(entry)]
    after = [entry for entry in entries if candidate(entry)]
    pairs, single = joined(before, after, same_run)
    named: dict[str, list[Pair]] = {}
    for pair in pairs:
        named.setdefault(pairing(pair[0]), []).append(pair)
    return [
        *summaries("組と設定", entries, staged, results),
        "",
        *(changes(named, results) if named else ["元の設定と候補のそろった組が無い"]),
        "",
        *alone(single),
        STAGE_NOTE,
    ]


def plain(found: Condition) -> bool:
    return not varied(found)


def varied(found: Condition) -> list[str]:
    forces = found.forces
    named = (
        (found.fps != BASE_FPS, f"fps {found.fps}"),
        (found.scale != 1.0, f"拡大縮小 {found.scale:g} 倍"),
        (found.speed != 1.0, f"動きの速さ {found.speed:g} 倍"),
        (forces.wind != BASE_FORCES.wind, f"風 {forces.wind}"),
        (forces.gravity != BASE_FORCES.gravity, f"重力 {forces.gravity}"),
    )
    return [label for changed, label in named if changed]


def cell(entries: Sequence[Entry], results: Results) -> str:
    if not entries:
        return "行なし"
    tally = tallied(entries, results)
    values = "、".join(f"{metric.title} {measured(metric, entries, results)}" for metric in METRICS)
    return (
        f"完了 {share(tally.done, tally.rows)}<br>計測不成立 {tally.unestablished}<br>"
        f"破綻 {tally.broken}<br>層② 不合格 {tally.unofficial}<br>{values}"
    )


def unseen(entries: Sequence[Entry], results: Results) -> list[str]:
    lines: list[str] = []
    for name, group in grouped([entry for entry in entries if plain(entry.condition)], staged).items():
        cells = {
            (body, motion): [
                entry
                for entry in group
                if entry.condition.body.familiarity is body and entry.condition.motion.familiarity is motion
            ]
            for body in Familiarity
            for motion in Familiarity
        }
        rows = [
            [f"{SEEN[body]}の体", *(cell(cells[body, motion], results) for motion in Familiarity)]
            for body in Familiarity
        ]
        lines.extend((f"#### {name}", "", *table(("", *(f"{SEEN[motion]}の動き" for motion in Familiarity)), rows), ""))
    changed = [entry for entry in entries if varied(entry.condition)]
    if changed:

        def label(entry: Entry) -> str:
            return f"{'、'.join(varied(entry.condition))}、{staged(entry)}"

        lines.extend(("#### 振った条件", "", *summaries("条件", changed, label, results)))
    return lines


def sides(cross: Cross, entries: Sequence[Entry]) -> tuple[dict[str, list[Pair]], int]:
    named: dict[str, list[Pair]] = {}
    unity = [entry for entry in entries if entry.condition.runtime.engine is Engine.UNITY]
    unreal = [entry for entry in entries if entry.condition.runtime.engine is Engine.UNREAL]
    pairs, _ = joined(unity, unreal, same_input)
    kept = [
        (first, second)
        for first, second in pairs
        if (first.condition.instrument.used, second.condition.instrument.used) in ledger.PAIRS.get(cross, ())
        and (cross is Cross.E4_MATCHED or stage(first) == stage(second))
    ]
    for first, second in kept:
        named.setdefault(f"{staged(first)} → {staged(second)}", []).append((first, second))
    used = {id(entry) for pair in kept for entry in pair}
    return named, sum(id(entry) not in used for entry in entries)


def cross_engine(entries: Sequence[Entry], results: Results) -> list[str]:
    lines = [PAIR_NOTE, ""]
    for cross in Cross:
        group = [entry for entry in entries if entry.cross is cross]
        if not group:
            lines.extend((f"### {cross.value} {CROSSES[cross]}: 行なし", ""))
            continue
        lines.extend(
            (
                f"### {cross.value} {CROSSES[cross]}(エンジンと道具の組の差)",
                "",
                *summaries("エンジンと道具の組", group, staged, results),
                "",
            )
        )
        if cross is Cross.E5_CORE_PORTABILITY:
            lines.extend((PORTABLE_NOTE, ""))
            continue
        named, single = sides(cross, group)
        lines.extend((*(changes(named, results) if named else ["両側のそろった組が無い"]), "", *alone(single)))
    return lines


def by_engine(entries: Sequence[Entry], results: Results) -> list[str]:
    lines: list[str] = []
    for engine, group in grouped(entries, lambda entry: ENGINES[entry.condition.runtime.engine]).items():
        lines.extend((f"### {engine} の中", "", *summaries("道具と設定", group, staged, results), ""))
    return lines


def provenance(entries: Sequence[Entry], results: Results) -> list[str]:
    return summaries("出どころと組", entries, origin, results)


SECTIONS: Mapping[Axis, Callable[[Sequence[Entry], Results], list[str]]] = {
    Axis.A_BEFORE_AFTER: before_after,
    Axis.B_PROVENANCE: provenance,
    Axis.C_UNSEEN: unseen,
    Axis.D_TOOLS_IN_ENGINE: by_engine,
    Axis.E_CROSS_ENGINE: cross_engine,
}


def accounted(found: Ledger, results: Results) -> list[str]:
    accounts = found.accounts
    sources = {reuse.row: reuse.source for reuse in accounts.reuses}
    rows: list[list[str]] = []
    for axis in Axis:
        numbers = [row for row, entry in enumerate(found.entries) if entry.axis is axis]
        lent: dict[str, int] = {}
        for row in numbers:
            if row in sources:
                name = found.entries[sources[row]].axis.value
                lent[name] = lent.get(name, 0) + 1
        tally = tallied([found.entries[row] for row in numbers], results)
        rows.append(
            [
                axis.value,
                str(tally.rows),
                str(tally.rows - sum(lent.values())),
                "、".join(f"{name} から {count}" for name, count in lent.items()) or "0",
                share(tally.done, tally.rows),
                str(tally.unestablished),
                str(tally.broken),
            ]
        )
    head = ("軸", "論理の行", "新しい実行", "再利用", "完了", "計測不成立", "破綻(層①)")
    lines = [
        f"- 論理の行: {accounts.logical}",
        f"- 新しい実行: {accounts.executions}(再利用 {len(accounts.reuses)} 行。条件の hash が一致した行だけ)",
        f"- 実行の完了率: {share(len(results), accounts.executions)}",
        "",
        *table(head, rows),
        "",
        "完了は、結果がある行(計測不成立を含む)。計測不成立は計器の側の失敗、破綻は道具の出力の失敗で、別に数える。",
    ]
    if len(results) < accounts.executions:
        left = accounts.executions - len(results)
        lines.extend(("", f"**未完了の実行が {left} 件ある。下の値は、完了した行だけの途中の値。**"))
    return lines


def report(found: Ledger, results: Sequence[Result]) -> str:
    linked = matched(found, results)
    lines = [
        "# 比較レポート(軸 A〜E)",
        "",
        "## 台帳と完了",
        "",
        *accounted(found, linked),
        "",
        "値は、計測の成立した行の中央値。n は、値のある行の数 / 全部の行の数。層③の値に合否は付けていない。",
    ]
    for axis in Axis:
        entries = [entry for entry in found.entries if entry.axis is axis]
        body = SECTIONS[axis](entries, linked) if entries else ["この台帳に、この軸の行は無い。"]
        lines.extend(("", f"## {TITLES[axis]}", "", *body))
    return "\n".join(lines).rstrip() + "\n"
