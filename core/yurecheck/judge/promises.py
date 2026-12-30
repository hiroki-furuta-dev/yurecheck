from collections.abc import Mapping, Sequence

from yurecheck.ext import arrays
from yurecheck.ext.arrays import Values
from yurecheck.judge.thresholds import Thresholds
from yurecheck.trace.store import Trace
from yurecheck.trace.verdict import Judgment, Outcome, Status

P11_LINE = "P11.bone_abs"
REPEATS = 3
OUTPUTS = ("bones/final", "bones/pos", "bones/rot")
SHOWN = 12
CLEAR: Mapping[str, float] = {"並進": 1e-5, "回転": 1e-5}


def unobserved(name: str, traces: Sequence[Trace], needed: Sequence[str]) -> Judgment | None:
    for trace in traces:
        label = trace.manifest.run_id[:SHOWN]
        if trace.status is Status.NOT_ESTABLISHED:
            codes = ", ".join(sorted({finding.code for finding in trace.findings}))
            return Judgment(
                name,
                Outcome.NOT_OBSERVED,
                f"実行 {label} が計測不成立({codes})。直し方: 指摘を解消した実行で判定する",
            )
        missing = [array for array in needed if array not in trace.arrays]
        if missing:
            return Judgment(
                name,
                Outcome.NOT_OBSERVED,
                f"実行 {label} に配列 {', '.join(missing)} が無い。直し方: 受け口の書き出しに足す",
            )
    return None


def rigid_follow(trace: Trace, lines: Thresholds) -> Judgment:
    name = "P11 剛体追従"
    if trace.manifest.tool_enabled:
        return Judgment(name, Outcome.NOT_APPLICABLE, "道具を入れた実行。P11 は tool.enabled が false の実行で判定する")
    blocked = unobserved(name, [trace], ("bones/primary", "bones/final"))
    if blocked is not None:
        return blocked
    line = lines.value(P11_LINE)
    apart, frame = arrays.gap(trace.arrays["bones/primary"], trace.arrays["bones/final"])
    if apart > line:
        return Judgment(
            name,
            Outcome.FAIL,
            f"フレーム {frame} で、骨が一次姿勢から {apart:.3g} 離れている(線は {line:.3g})。"
            "直し方: 道具を切っても骨を動かしている処理(別の揺れ、拘束、補間)を受け口で止める",
        )
    return Judgment(name, Outcome.PASS, f"骨と一次姿勢の差は最大 {apart:.3g}(線は {line:.3g})")


def differing(traces: Sequence[Trace]) -> list[str]:
    first = traces[0].manifest.arrays
    return [
        name
        for name in OUTPUTS
        if any(trace.manifest.arrays[name].chunks != first[name].chunks for trace in traces[1:])
    ]


def determinism(traces: Sequence[Trace]) -> Judgment:
    name = "P07 決定性"
    if len(traces) < REPEATS:
        return Judgment(
            name, Outcome.NOT_OBSERVED, f"反復が {len(traces)} 本。直し方: 同じ入力の実行を {REPEATS} 本そろえる"
        )
    blocked = unobserved(name, traces, OUTPUTS)
    if blocked is not None:
        return blocked
    if len({trace.manifest.run_id for trace in traces}) != 1:
        return Judgment(name, Outcome.NOT_OBSERVED, "run_id の違う実行が混ざっている。直し方: 同じ入力の反復だけを渡す")
    if any(trace.manifest.tool_determinism != "deterministic" for trace in traces):
        return Judgment(
            name, Outcome.NOT_APPLICABLE, "道具が tolerance の申告。ビット一致でなく、許容の幅での判定の対象になる"
        )
    changed = differing(traces)
    if changed:
        return Judgment(
            name,
            Outcome.FAIL,
            f"同じ入力の {len(traces)} 本で、{', '.join(changed)} の SHA-256 が一致しない。"
            "直し方: 道具の乱数・並列の順・時計の読み方を固定する。固定できない道具は tolerance と申告する",
        )
    return Judgment(name, Outcome.PASS, f"同じ入力の {len(traces)} 本で、出力の配列がビット一致した")


def response(primary_steps: Sequence[float], final_steps: Sequence[float], struck: int) -> int | None:
    half = primary_steps[struck] / 2.0
    if any(step >= half for index, step in enumerate(primary_steps) if index != struck):
        return None
    return next((frame for frame in range(struck, len(final_steps)) if final_steps[frame] > half), None)


def motions(affines: Values) -> dict[str, tuple[float, ...]]:
    return {"並進": arrays.slides_m(affines), "回転": arrays.turns_rad(affines)}


def reactions(primary: Values, final: Values, struck: int) -> dict[str, int | None]:
    shown = motions(final)
    return {
        name: response(given, shown[name], struck)
        for name, given in motions(primary).items()
        if given[struck] > CLEAR[name] and response(given, given, struck) is not None
    }


def parted(name: str, seen: Mapping[str, int | None], struck: int) -> Judgment | None:
    if len(set(seen.values())) <= 1:
        return None
    shown = "、".join(
        f"{channel}は{'反応なし' if frame is None else f' {frame - struck} 刻み後'}" for channel, frame in seen.items()
    )
    return Judgment(
        name,
        Outcome.NOT_OBSERVED,
        f"並進と回転で反応の刻みが違い、遅れが1つに決まらない({shown})。"
        "直し方: 並進か回転の片方だけの衝撃で測り直し、受け口が両方を同じ刻みで書き戻しているかを確かめる",
    )


def delay(trace: Trace) -> Judgment:
    name = "P13 遅れ"
    blocked = unobserved(name, [trace], ("bones/primary", "bones/final"))
    if blocked is not None:
        return blocked
    struck = [index for index, row in enumerate(trace.ticks) if row.get("teleport") is True]
    if len(struck) != 1 or struck[0] == 0:
        return Judgment(
            name,
            Outcome.NOT_OBSERVED,
            f"teleport の刻みが {len(struck)} 個、または最初の刻みにある。"
            "直し方: 2 番目以降の刻みの1つだけで、根を瞬間移動する",
        )
    seen = reactions(trace.arrays["bones/primary"], trace.arrays["bones/final"], struck[0])
    split = parted(name, seen, struck[0])
    if split is not None:
        return split
    found = next(iter(seen.values()), None)
    if found is None:
        return Judgment(
            name,
            Outcome.NOT_OBSERVED,
            f"刻み {struck[0]} の衝撃が、ほかの刻みの動きと区別できないか、反応が記録の中に出ていない。"
            "直し方: 衝撃を大きくするか、衝撃の後のフレームを長く記録する",
        )
    measured = found - struck[0]
    declared = trace.manifest.output_delay_ticks
    if measured != declared:
        return Judgment(
            name,
            Outcome.FAIL,
            f"反応は {measured} 刻み後に出たが、目録の output_delay_ticks は {declared}。"
            "直し方: 受け口が目録に書く遅れを、測った値に合わせる",
        )
    return Judgment(name, Outcome.PASS, f"反応は {measured} 刻み後に出て、目録の出力の遅れと一致した")
