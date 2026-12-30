from yurecheck.judge.promises import unobserved
from yurecheck.judge.thresholds import Thresholds
from yurecheck.metrics import cloth
from yurecheck.metrics.cloth import Gap
from yurecheck.metrics.penetration import Surface
from yurecheck.trace.store import Trace
from yurecheck.trace.verdict import Judgment, Outcome

MARGIN = "L1.cloth_margin_rel"
GROWTH_LINE = "L1.cloth_growth_ratio"
HIGH_LINE = "J09.vertex_p99_m"
MOST_LINE = "J09.vertex_max_m"


def stretch(trace: Trace, piece: str, surface: Surface, allowed: float, lines: Thresholds) -> Judgment:
    name = f"層① 布の伸び({piece})"
    needed = f"mesh/render/{piece}"
    blocked = unobserved(name, [trace], (needed,))
    if blocked is not None:
        return blocked
    frames = trace.arrays[needed]
    pulled, grown = cloth.strain(surface, frames), cloth.bbox_growth(surface, frames)
    line, most = allowed + lines.value(MARGIN), lines.value(GROWTH_LINE)
    detail = (
        f"辺の伸び率は最大 {pulled.value:.3g}(線は {line:.3g}。フレーム {pulled.frame} の頂点 {pulled.edge[0]} と "
        f"{pulled.edge[1]})、囲む箱の対角は最大 {grown.ratio:.3g} 倍(線は {most:.3g} 倍。フレーム {grown.frame})"
    )
    if pulled.value > line or grown.ratio > most:
        return Judgment(
            name,
            Outcome.FAIL,
            f"{detail}。直し方: 布の伸びの拘束の強さと反復の数、刻みの細かさを確かめる",
        )
    return Judgment(name, Outcome.PASS, detail)


def particles(trace: Trace, piece: str, lines: Thresholds) -> Judgment:
    name = f"J09 粒子と表示の一致({piece})"
    solver, render = f"mesh/solver/{piece}", f"mesh/render/{piece}"
    blocked = unobserved(name, [trace], (solver, render))
    if blocked is not None:
        return blocked
    found = cloth.match(trace.arrays[solver], trace.arrays[render])
    high, most = lines.value(HIGH_LINE), lines.value(MOST_LINE)

    def beyond(gap: Gap) -> bool:
        return gap.high_m > high or gap.most_m > most

    detail = (
        f"粒子と表示の差は、99 % 点 {found.gap.high_m:.3g} m、最大 {found.gap.most_m:.3g} m"
        f"(線は {high:.3g} m と {most:.3g} m。最大はフレーム {found.gap.frame} の頂点 {found.gap.vertex})"
    )
    if beyond(found.gap):
        if not beyond(found.shifted):
            side = "遅れて" if found.shift > 0 else "進んで"
            return Judgment(
                name,
                Outcome.FAIL,
                f"{detail}。表示が粒子より {abs(found.shift)} 刻み{side}いる。"
                "直し方: 粒子と表示を、同じ刻みの計算が終わった後に読み戻す",
            )
        return Judgment(
            name, Outcome.FAIL, f"{detail}。直し方: 粒子と表示の頂点の対応・座標の変換・読み戻しの時点を確かめる"
        )
    if found.motion is None or not beyond(found.motion):
        return Judgment(
            name,
            Outcome.NOT_OBSERVED,
            f"{detail}。布が1刻みに動く量が線より小さく、1刻みのずれを見分けられない。直し方: 布が大きく動く場面を流す",
        )
    return Judgment(name, Outcome.PASS, detail)
