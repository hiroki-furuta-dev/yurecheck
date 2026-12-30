import math
import struct
from collections.abc import Mapping, Sequence

from yurecheck.assets import skeleton
from yurecheck.assets.skeleton import Skeleton
from yurecheck.ext import arrays, jsonvalue
from yurecheck.ext.jsonvalue import Json
from yurecheck.judge.promises import OUTPUTS, motions, parted, unobserved
from yurecheck.judge.thresholds import Thresholds
from yurecheck.trace.store import Trace
from yurecheck.trace.verdict import Judgment, Outcome

P01_LINE = "P01.rest_abs"
P02_LINE = "P02.length_abs"
P04_LINE = "P04.still_abs"
P05_LINE = "P05.hang_deg"


def single(value: float) -> float:
    (found,) = struct.unpack("<f", struct.pack("<f", value))
    return float(found)


def counted(apart: float) -> float:
    return apart if math.isfinite(apart) else math.inf


def facing(trace: Trace, bones: Skeleton, lines: Thresholds) -> Judgment:
    name = "P01 向き"
    blocked = unobserved(name, [trace], ("bones/pos",))
    if blocked is not None:
        return blocked
    rest = skeleton.rest_positions(bones)
    if arrays.shape(trace.arrays["bones/pos"])[1] != len(rest):
        return Judgment(
            name, Outcome.NOT_OBSERVED, "骨の数が素材の定義と違う。直し方: 素材の定義の骨を全部、同じ順で書く"
        )
    apart = [
        counted(math.dist(arrays.path(trace.arrays["bones/pos"], index)[0], point)) for index, point in enumerate(rest)
    ]
    worst = max(range(len(apart)), key=lambda index: apart[index])
    line = lines.value(P01_LINE)
    if apart[worst] > line:
        return Judgment(
            name,
            Outcome.FAIL,
            f"読み込んだままの骨 {bones.bones[worst].name} が、素材のファイルの位置から {apart[worst]:.3g} m 離れている"
            f"(線は {line:.3g} m)。直し方: 受け口の座標の変換の軸と単位を、素材の取り込みの変換と合わせる",
        )
    return Judgment(name, Outcome.PASS, f"骨と素材のファイルの位置の差は最大 {apart[worst]:.3g} m(線は {line:.3g} m)")


def unit(trace: Trace, ruler: tuple[int, int], length: float, lines: Thresholds) -> Judgment:
    name = "P02 単位"
    blocked = unobserved(name, [trace], ("bones/pos",))
    if blocked is not None:
        return blocked
    points = trace.arrays["bones/pos"]
    pairs = zip(arrays.path(points, ruler[0]), arrays.path(points, ruler[1]), strict=True)
    apart = max(counted(abs(math.dist(start, end) - length)) for start, end in pairs)
    line = lines.value(P02_LINE)
    if apart > line:
        return Judgment(
            name,
            Outcome.FAIL,
            f"長さ {length:.3g} m の骨の長さが {apart:.3g} m ずれている(線は {line:.3g} m)。"
            "直し方: 受け口の長さの単位と、親の拡大縮小を確かめる",
        )
    return Judgment(name, Outcome.PASS, f"長さ {length:.3g} m の骨のずれは最大 {apart:.3g} m(線は {line:.3g} m)")


def passed_step(trace: Trace) -> Judgment:
    name = "P03 刻み(道具に渡した値)"
    blocked = unobserved(name, [trace], ())
    if blocked is not None:
        return blocked
    wanted = trace.manifest.dt_num / trace.manifest.dt_den
    allowed = ([wanted], [single(wanted)])
    for index, row in enumerate(trace.ticks):
        found = jsonvalue.items(row.get("inner_dts"))
        if found is None:
            return Judgment(
                name, Outcome.NOT_OBSERVED, f"行 {index} に道具の刻みが無い。直し方: 渡した刻みを inner_dts に書く"
            )
        if list(found) not in allowed:
            return Judgment(
                name,
                Outcome.FAIL,
                f"行 {index} で道具に渡した刻みが {list(found)} で、{wanted!r} 秒の1回と違う。"
                "直し方: 1刻みに1回、目録の刻みか、それを単精度にした値を渡す",
            )
    return Judgment(name, Outcome.PASS, f"全部の行で、{wanted!r} 秒を1回だけ渡した")


def still(trace: Trace, lines: Thresholds) -> Judgment:
    name = "P04 静止"
    if not trace.manifest.tool_enabled:
        return Judgment(name, Outcome.NOT_APPLICABLE, "道具を切った実行。P04 は道具を入れ、重力 0 の実行で判定する")
    blocked = unobserved(name, [trace], ("bones/primary", "bones/final"))
    if blocked is not None:
        return blocked
    apart, frame = arrays.gap(trace.arrays["bones/primary"], trace.arrays["bones/final"])
    line = lines.value(P04_LINE)
    if apart > line:
        return Judgment(
            name,
            Outcome.FAIL,
            f"重力 0 で動かしていないのに、フレーム {frame} で骨が {apart:.3g} 動いた(線は {line:.3g})。"
            "直し方: 風と外力が 0 か、始める前に揺れをリセットしているかを確かめる",
        )
    return Judgment(name, Outcome.PASS, f"静止の揺れは最大 {apart:.3g}(線は {line:.3g})")


def hang(trace: Trace, chain: tuple[int, int], lines: Thresholds) -> Judgment:
    name = "P05 重力"
    if not trace.manifest.tool_enabled:
        return Judgment(name, Outcome.NOT_APPLICABLE, "道具を切った実行。P05 は道具を入れ、剛性 0 の実行で判定する")
    blocked = unobserved(name, [trace], ("bones/pos",))
    if blocked is not None:
        return blocked
    start, end = (arrays.path(trace.arrays["bones/pos"], index)[-1] for index in chain)
    length = math.dist(start, end)
    if not length > 0.0:
        return Judgment(
            name, Outcome.NOT_OBSERVED, "鎖の両端が同じ位置か、有限でない。直し方: 鎖の根元と先端の骨を渡す"
        )
    angle = math.degrees(math.acos(max(-1.0, min(1.0, (start[1] - end[1]) / length))))
    line = lines.value(P05_LINE)
    if angle > line:
        return Judgment(
            name,
            Outcome.FAIL,
            f"剛性 0 の鎖の最後の向きが、真下から {angle:.3g} 度ずれている(線は {line:.3g} 度)。"
            "直し方: 重力の向きと大きさの受け渡し、整えの刻みの数を確かめる",
        )
    return Judgment(name, Outcome.PASS, f"剛性 0 の鎖は真下から {angle:.3g} 度(線は {line:.3g} 度)")


def reset_rows(ticks: Sequence[Mapping[str, Json]]) -> list[int]:
    return [index for index, row in enumerate(ticks) if row.get("reset") is True and index > 0]


def reset(trace: Trace, fresh: Trace) -> Judgment:
    name = "P06 リセット"
    blocked = unobserved(name, [trace, fresh], ("bones/primary", *OUTPUTS))
    if blocked is not None:
        return blocked
    found = reset_rows(trace.ticks)
    if len(found) != 1:
        return Judgment(
            name,
            Outcome.NOT_OBSERVED,
            f"途中のリセットが {len(found)} 回。直し方: 2 番目以降の刻みで1回だけリセットする",
        )
    first = found[0]
    count = min(trace.manifest.frames - first, fresh.manifest.frames)

    def matches(array: str) -> bool:
        return arrays.same_bits(
            arrays.rows(trace.arrays[array], first, count), arrays.rows(fresh.arrays[array], 0, count)
        )

    if not matches("bones/primary"):
        return Judgment(
            name,
            Outcome.NOT_OBSERVED,
            "リセットの後の一次姿勢が、新しい実行の一次姿勢と違う。直し方: リセットの後に、新しい実行と同じ動きを流す",
        )
    changed = [array for array in OUTPUTS if not matches(array)]
    if changed:
        return Judgment(
            name,
            Outcome.FAIL,
            f"リセットの後の {count} 刻みで、{', '.join(changed)} が新しい実行と違う。"
            "直し方: リセットで、速度・前の先端の位置・骨の回転を全部初期に戻す",
        )
    return Judgment(name, Outcome.PASS, f"リセットの後の {count} 刻みが、新しい実行とビット一致した")


def reaction(trace: Trace, chain: Sequence[int], lines: Thresholds) -> Judgment:
    name = "P13 遅れ(揺れの鎖)"
    if not trace.manifest.tool_enabled:
        return Judgment(name, Outcome.NOT_APPLICABLE, "道具を切った実行。P13 は道具を入れた実行で判定する")
    blocked = unobserved(name, [trace], ("bones/final",))
    if blocked is not None:
        return blocked
    struck = [index for index, row in enumerate(trace.ticks) if row.get("teleport") is True]
    if len(struck) != 1 or struck[0] < 2:
        return Judgment(
            name,
            Outcome.NOT_OBSERVED,
            f"瞬間移動の刻みが {struck}。直し方: 3 番目以降の刻みの1つだけで、根を瞬間移動する",
        )
    shown = motions(arrays.columns(trace.arrays["bones/final"], tuple(chain)))
    line = lines.value(P04_LINE)
    if any(step > line for steps in shown.values() for step in steps[: struck[0]]):
        return Judgment(
            name, Outcome.NOT_OBSERVED, "瞬間移動の前から鎖が動いている。直し方: 重力 0 で静止させてから瞬間移動する"
        )
    seen = {
        channel: frame
        for channel, steps in shown.items()
        if (frame := next((index for index in range(struck[0], len(steps)) if steps[index] > line), None)) is not None
    }
    if not seen:
        return Judgment(
            name,
            Outcome.FAIL,
            "瞬間移動の後も鎖が動かない。直し方: 道具が刻みを受け取り、骨に書き戻しているかを確かめる",
        )
    split = parted(name, seen, struck[0])
    if split is not None:
        return split
    measured, declared = min(seen.values()) - struck[0], trace.manifest.output_delay_ticks
    if measured != declared:
        return Judgment(
            name,
            Outcome.FAIL,
            f"鎖の反応は {measured} 刻み後に出たが、目録の output_delay_ticks は {declared}。"
            "直し方: 受け口が目録に書く遅れを、測った値に合わせる",
        )
    return Judgment(name, Outcome.PASS, f"鎖の反応は {measured} 刻み後に出て、目録の出力の遅れと一致した")


def parting(one: Trace, other: Trace) -> int | None:
    pairs = [(one.arrays[array], other.arrays[array]) for array in OUTPUTS]
    frames = min(one.manifest.frames, other.manifest.frames)
    return next(
        (
            frame
            for frame in range(frames)
            if not all(
                arrays.same_bits(arrays.rows(first, frame, 1), arrays.rows(second, frame, 1)) for first, second in pairs
            )
        ),
        None,
    )


def applied(turned: Trace, loaded: Trace, plain: Trace) -> Judgment:
    name = "P10 つまみの適用値"
    blocked = unobserved(name, [turned, loaded, plain], OUTPUTS)
    if blocked is not None:
        return blocked
    if parting(loaded, plain) is None:
        return Judgment(
            name,
            Outcome.NOT_OBSERVED,
            "つまみの値を変えても、素材の動きが変わらない。直し方: 動きに出る大きさまで、つまみの値を離す",
        )
    frame = parting(turned, loaded)
    if frame is not None:
        return Judgment(
            name,
            Outcome.FAIL,
            f"始めにつまみで値を入れた実行が、その値の素材を読んだ実行と、フレーム {frame} から違う。"
            "直し方: つまみの単位・座標・渡し忘れた欄と、道具が値を黙って捨てていないかを確かめる",
        )
    return Judgment(name, Outcome.PASS, "つまみで値を入れた実行が、その値の素材を読んだ実行とビット一致した")


def timely(turned: Trace, plain: Trace, wanted: int) -> Judgment:
    name = "P10 つまみの反映の時点"
    blocked = unobserved(name, [turned, plain], OUTPUTS)
    if blocked is not None:
        return blocked
    frame = parting(turned, plain)
    if frame != wanted:
        return Judgment(
            name,
            Outcome.FAIL,
            f"刻み {wanted} で変えたつまみが、{'最後まで出ない' if frame is None else f'フレーム {frame} から出た'}。"
            "直し方: つまみを、姿勢を置いた後、道具を進める前に渡す",
        )
    return Judgment(name, Outcome.PASS, f"刻み {wanted} で変えたつまみが、その刻みの計算から出た")
