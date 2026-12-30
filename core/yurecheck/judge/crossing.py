from dataclasses import dataclass

from yurecheck.ext import arrays
from yurecheck.judge import promises
from yurecheck.judge.thresholds import Thresholds
from yurecheck.trace.store import Trace
from yurecheck.trace.verdict import Judgment, Outcome

E0_POSITION = "E0.position_m"
E0_ROTATION = "E0.rotation_deg"
E1_POSITION = "E1.position_m"
E1_ROTATION = "E1.rotation_deg"
E1_NAME = "E1 参照の一致"


@dataclass(frozen=True)
class Gaps:
    position: tuple[float, int]
    rotation: tuple[float, int]


def input_gaps(first: Trace, second: Trace) -> Gaps:
    one, other = first.arrays["bones/primary"], second.arrays["bones/primary"]
    return Gaps(arrays.gap(arrays.translations(one), arrays.translations(other)), arrays.turn_deg(one, other))


def output_gaps(first: Trace, second: Trace) -> Gaps:
    return Gaps(
        arrays.gap(first.arrays["bones/pos"], second.arrays["bones/pos"]),
        arrays.twist_deg(first.arrays["bones/rot"], second.arrays["bones/rot"]),
    )


def mismatch(first: Trace, second: Trace) -> str | None:
    one = first.manifest
    other = second.manifest
    if one.asset_sha256 != other.asset_sha256:
        return "素材の SHA-256 が違う"
    if (one.frames, one.dt_num, one.dt_den) != (other.frames, other.dt_num, other.dt_den):
        return "フレーム数か刻みの幅が違う"
    return None


def over(kind: str, found: tuple[float, int], line: float, unit: str) -> str | None:
    apart, frame = found
    return f"フレーム {frame} で{kind}の差が {apart:.3g} {unit}(線は {line:.3g} {unit})" if apart > line else None


def input_agreement(first: Trace, second: Trace, lines: Thresholds) -> Judgment:
    name = "E0 入力の一致"
    blocked = promises.unobserved(name, [first, second], ("bones/primary",))
    if blocked is not None:
        return blocked
    if first.manifest.motion_mode != "P" or second.manifest.motion_mode != "P":
        return Judgment(
            name, Outcome.NOT_APPLICABLE, "モード P でない実行がある。E0 は一次姿勢の列 P を流した対で判定する"
        )
    reason = mismatch(first, second)
    if reason is not None:
        return Judgment(name, Outcome.NOT_OBSERVED, f"{reason}。直し方: 同じ素材・同じ刻みの対を渡す")
    gaps = input_gaps(first, second)
    problems = [
        found
        for found in (
            over("位置", gaps.position, lines.value(E0_POSITION), "m"),
            over("向き", gaps.rotation, lines.value(E0_ROTATION), "deg"),
        )
        if found is not None
    ]
    if problems:
        return Judgment(
            name,
            Outcome.FAIL,
            f"{'、'.join(problems)}。直し方: 一次姿勢の列の読み込み(座標の変換、骨の対応、補間)を受け口で直す",
        )
    return Judgment(name, Outcome.PASS, "両側の一次姿勢の差は、位置も向きも線の中")


def reference_agreement(first: Trace, second: Trace, lines: Thresholds) -> Judgment:
    name = E1_NAME
    one = first.manifest.reference_library_sha256
    other = second.manifest.reference_library_sha256
    if one is None or one != other:
        return Judgment(
            name,
            Outcome.NOT_OBSERVED,
            f"E1 を判定しない: 両側の参照の DLL の SHA-256 が同じでない({one} と {other})。"
            "直し方: 同じ DLL を両側に置いて取り直す",
        )
    blocked = promises.unobserved(name, [first, second], ("bones/pos", "bones/rot"))
    if blocked is not None:
        return blocked
    reason = mismatch(first, second)
    if reason is not None:
        return Judgment(name, Outcome.NOT_OBSERVED, f"{reason}。直し方: 同じ素材・同じ刻みの対を渡す")
    gaps = output_gaps(first, second)
    problems = [
        found
        for found in (
            over("位置", gaps.position, lines.value(E1_POSITION), "m"),
            over("向き", gaps.rotation, lines.value(E1_ROTATION), "deg"),
        )
        if found is not None
    ]
    if problems:
        return Judgment(
            name,
            Outcome.FAIL,
            f"{'、'.join(problems)}。直し方: 片側の単位・左右・刻みの対応を、負の対照(片側だけをずらした実行)と比べて切り分ける",
        )
    return Judgment(name, Outcome.PASS, "同じ参照の DLL の出力は、両側で位置も向きも線の中")
