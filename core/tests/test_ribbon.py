import math

import pytest
from yurecheck.ruler import ribbon, vec
from yurecheck.ruler.ribbon import Distance, Ribbon, Sphere, State
from yurecheck.trace.canonical import Vector

H = 1.0 / 60.0
G = 9.80665
DOWN: Vector = (0.0, -G, 0.0)
STILL: Vector = (0.0, 0.0, 0.0)


def flat(points: tuple[Vector, ...]) -> list[float]:
    return [part for point in points for part in point]


def free(gravity: Vector, count: int = 1, iterations: int = 1) -> Ribbon:
    return Ribbon((1.0,) * count, (), gravity, iterations)


def hanging(compliance: float, iterations: int) -> Ribbon:
    return Ribbon((0.0, 1.0), (Distance(0, 1, 0.5, compliance),), DOWN, iterations)


@pytest.mark.parametrize("gravity", [DOWN, (1.0, -2.0, 3.0)])
def test_ゴールデンは自由落下の解析の答えと一致する_参照の答えを式で確かめてからDLLの答えにする(
    gravity: Vector,
) -> None:
    start: Vector = (0.25, 2.0, -0.5)
    state = ribbon.at_rest([start])
    for count in range(1, 121):
        state = ribbon.step(free(gravity), state, {}, [], H)
        fallen = H * H * count * (count + 1) / 2.0
        assert state.positions[0] == pytest.approx(vec.add(start, vec.scale(gravity, fallen)), rel=0, abs=1e-11)
        assert state.velocities[0] == pytest.approx(vec.scale(gravity, H * count), rel=0, abs=1e-9)
    assert state.positions[0][1] < start[1] - 2.0
    if gravity == DOWN:
        assert (state.positions[0][0], state.positions[0][2]) == (0.25, -0.5)


def test_重力が無く拘束が自然長なら頂点は1ビットも動かない_静止の答え() -> None:
    positions: list[Vector] = [(0.1, 0.2, 0.3), (0.1, 0.2, 1.0), (0.7, 0.2, 0.3)]
    cloth = Ribbon((1.0, 1.0, 1.0), (Distance(0, 1, 0.7, 0.0), Distance(0, 2, 0.6, 1e-6)), STILL, 4)
    state = ribbon.at_rest(positions)
    assert state == State(tuple(positions), (STILL, STILL, STILL))
    for _ in range(100):
        state = ribbon.step(cloth, state, {}, [], H)
    assert state == ribbon.at_rest(positions)


def test_固定の長さの拘束は片側がピンなら1回の投影で長さを保つ_振り子の先はピンから離れない() -> None:
    pin: Vector = (0.0, 1.0, 0.0)
    state = ribbon.at_rest([pin, (0.5, 1.0, 0.0)])
    lowest = 1.0
    for _ in range(200):
        state = ribbon.step(hanging(0.0, 1), state, {0: pin}, [], H)
        assert vec.length(vec.sub(state.positions[1], pin)) == pytest.approx(0.5, rel=0, abs=1e-12)
        lowest = min(lowest, state.positions[1][1])
    assert state.positions[0] == pin
    assert lowest == pytest.approx(0.5, abs=1e-3)


@pytest.mark.parametrize("iterations", [1, 2, 5])
def test_柔らかい拘束の伸びはコンプライアンスの式どおり_反復を重ねても伸びの答えは変わらない(iterations: int) -> None:
    compliance = 2e-4
    softness = compliance / (H * H)
    state = ribbon.step(hanging(compliance, iterations), ribbon.at_rest([STILL, (0.0, -0.5, 0.0)]), {0: STILL}, [], H)
    stretch = H * H * G * softness / (1.0 + softness)
    assert state.positions[1] == pytest.approx((0.0, -0.5 - stretch, 0.0), rel=0, abs=1e-15)
    assert stretch == pytest.approx(0.00114, rel=1e-2)
    assert state.velocities[1] == pytest.approx((0.0, -stretch / H, 0.0), rel=0, abs=1e-13)


def test_拘束は宣言の順に解く_順を入れ替えると答えが変わるので順を仕様にする() -> None:
    near = Distance(0, 1, 1.0, 0.0)
    far = Distance(1, 2, 1.0, 0.0)
    start = ribbon.at_rest([STILL, (1.0, 0.0, 0.0), (2.5, 0.0, 0.0)])
    declared = ribbon.step(Ribbon((0.0, 1.0, 1.0), (near, far), STILL, 1), start, {0: STILL}, [], H)
    swapped = ribbon.step(Ribbon((0.0, 1.0, 1.0), (far, near), STILL, 1), start, {0: STILL}, [], H)
    assert flat(declared.positions) == pytest.approx([0.0, 0.0, 0.0, 1.25, 0.0, 0.0, 2.25, 0.0, 0.0], rel=0, abs=1e-15)
    assert flat(swapped.positions) == pytest.approx([0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 2.25, 0.0, 0.0], rel=0, abs=1e-15)
    assert declared.velocities[2] == pytest.approx((-0.25 / H, 0.0, 0.0), rel=0, abs=1e-12)


def test_重さの違う2頂点は質量の逆数の比で動く_軽い側が多く動く() -> None:
    cloth = Ribbon((3.0, 1.0), (Distance(0, 1, 1.0, 0.0),), STILL, 1)
    state = ribbon.step(cloth, ribbon.at_rest([STILL, (0.0, 0.0, 2.0)]), {}, [], H)
    assert flat(state.positions) == pytest.approx([0.0, 0.0, 0.75, 0.0, 0.0, 1.75], rel=0, abs=1e-15)


def test_球の中に入った頂点は表面へ押し出す_1頂点の球との接触の答え() -> None:
    ball = Sphere((0.0, 0.0, 0.0), 1.0)
    resting = ribbon.step(free(DOWN), ribbon.at_rest([(0.0, 1.0, 0.0)]), {}, [ball], H)
    assert resting == ribbon.at_rest([(0.0, 1.0, 0.0)])
    start: Vector = (0.6, 0.8, 0.0)
    sliding = ribbon.step(free(DOWN), ribbon.at_rest([start]), {}, [ball], H)
    entered = vec.add(start, vec.scale(DOWN, H * H))
    assert vec.length(entered) < 1.0
    assert sliding.positions[0] == pytest.approx(vec.over(entered, vec.length(entered)), rel=0, abs=1e-15)
    assert vec.length(sliding.positions[0]) == pytest.approx(1.0, rel=0, abs=1e-15)
    assert sliding.velocities[0] == pytest.approx(vec.over(vec.sub(sliding.positions[0], start), H), rel=0, abs=1e-12)


def test_球の外の頂点は接触で動かさない_表面ちょうども動かさない() -> None:
    ball = Sphere((0.0, 0.0, 0.0), 1.0)
    start = ribbon.at_rest([(0.0, 3.0, 0.0)])
    assert ribbon.step(free(DOWN), start, {}, [ball], H) == ribbon.step(free(DOWN), start, {}, [], H)
    assert ribbon.pushed((0.0, 0.0, 1.0), ball) == (0.0, 0.0, 1.0)
    assert ribbon.pushed((0.0, 0.0, 0.5), ball) == (0.0, 0.0, 1.0)
    assert ribbon.pushed((2.0, 0.0, 0.5), Sphere((2.0, 0.0, 0.0), 1.5)) == (2.0, 0.0, 1.5)


def test_球の中心に重なった頂点は上へ押し出す_向きの決まらない場合の規則() -> None:
    assert ribbon.pushed((1.0, 2.0, 3.0), Sphere((1.0, 2.0, 3.0), 0.25)) == (1.0, 2.25, 3.0)


def test_接触の投影は各反復の末に行う_最後に残るのは接触の答え() -> None:
    cloth = Ribbon((0.0, 1.0), (Distance(0, 1, 1.0, 0.0),), STILL, 2)
    ball = Sphere((1.0, 0.0, 0.0), 0.5)
    state = ribbon.step(cloth, ribbon.at_rest([STILL, (2.0, 0.0, 0.0)]), {0: STILL}, [ball], H)
    pulled = vec.over((1.0, 0.5, 0.0), math.sqrt(1.25))
    outward = vec.sub(pulled, ball.center)
    expected = vec.add(ball.center, vec.scale(vec.over(outward, vec.length(outward)), 0.5))
    assert state.positions[1] == pytest.approx(expected, rel=0, abs=1e-15)
    assert expected == pytest.approx((0.885124, 0.486624, 0.0), rel=0, abs=1e-6)
    assert vec.length(vec.sub(state.positions[1], ball.center)) == pytest.approx(0.5, rel=0, abs=1e-15)
    once = ribbon.step(
        Ribbon((0.0, 1.0), cloth.constraints, STILL, 1), ribbon.at_rest([STILL, (2.0, 0.0, 0.0)]), {0: STILL}, [ball], H
    )
    assert once.positions[1] == (1.0, 0.5, 0.0)


def test_ピンの頂点は毎刻み一次姿勢の位置に置く_重力でも拘束でも球でも動かない() -> None:
    cloth = Ribbon((0.0, 1.0), (Distance(0, 1, 0.5, 0.0),), DOWN, 3)
    ball = Sphere((0.0, 0.0, 0.0), 10.0)
    state = ribbon.at_rest([STILL, (0.0, -0.5, 0.0)])
    targets: list[Vector] = [(0.5, 0.0, 0.0), (0.5, 0.25, 0.0), (0.5, 0.25, -1.0)]
    previous = STILL
    for target in targets:
        state = ribbon.step(cloth, state, {0: target}, [ball], H)
        assert state.positions[0] == target
        assert state.velocities[0] == vec.over(vec.sub(target, previous), H)
        previous = target
    assert vec.length(state.positions[1]) == pytest.approx(10.0, rel=0, abs=1e-12)


@pytest.mark.parametrize("pins", [{}, {1: STILL}, {0: STILL, 1: STILL}])
def test_ピンの位置が足りないか余れば計算しない_前の刻みの位置で黙って続けない(pins: dict[int, Vector]) -> None:
    cloth = Ribbon((0.0, 1.0), (), DOWN, 1)
    with pytest.raises(
        ValueError, match=r"ピンの位置が、質量の逆数が 0 の頂点 \[0\] と合わない: .*直し方: ピンの頂点の全部に"
    ):
        ribbon.step(cloth, ribbon.at_rest([STILL, STILL]), pins, [], H)


@pytest.mark.parametrize(
    ("state", "counts"),
    [
        (State((STILL, STILL), (STILL,)), "位置 2、速度 1"),
        (State((STILL,), (STILL, STILL)), "位置 1、速度 2"),
        (State((STILL, STILL), (STILL, STILL)), "位置 2、速度 2"),
    ],
)
def test_頂点の数が合わない状態は計算しない_足りない頂点を黙って落とさない(state: State, counts: str) -> None:
    with pytest.raises(
        ValueError, match=rf"頂点の数が合わない\(質量の逆数 1、{counts}\)。直し方: 3つを同じ頂点の数でそろえる"
    ):
        ribbon.step(free(DOWN), state, {}, [], H)


@pytest.mark.parametrize("dt", [0.0, -0.0, -H, math.nan, math.inf, -math.inf])
def test_0以下か有限でない刻みは計算しない_0で割った値や逆向きの時間を答えにしない(dt: float) -> None:
    with pytest.raises(ValueError, match=r"刻みの長さが .* で、計算を進められない。直し方: dt に、0 より大きい有限"):
        ribbon.step(hanging(1e-6, 1), ribbon.at_rest([STILL, (0.0, -0.5, 0.0)]), {0: STILL}, [], dt)


def test_重なった2頂点の拘束と両端がピンの拘束は飛ばす_0で割った値を答えに混ぜない() -> None:
    stacked = Ribbon((1.0, 1.0), (Distance(0, 1, 0.5, 0.0),), STILL, 2)
    same: Vector = (0.3, 0.3, 0.3)
    assert ribbon.step(stacked, ribbon.at_rest([same, same]), {}, [], H) == ribbon.at_rest([same, same])
    held = Ribbon((0.0, 0.0), (Distance(0, 1, 0.5, 0.0),), DOWN, 2)
    apart: Vector = (0.0, 2.0, 0.0)
    state = ribbon.step(held, ribbon.at_rest([STILL, apart]), {0: STILL, 1: apart}, [], H)
    assert state == ribbon.at_rest([STILL, apart])


def test_ベクトルの計算は成分ごとの決まった順で行う_DLLと同じ順にそろえる() -> None:
    assert vec.add((1.0, 2.0, 3.0), (0.5, -2.0, 4.0)) == (1.5, 0.0, 7.0)
    assert vec.sub((1.0, 2.0, 3.0), (0.5, -2.0, 4.0)) == (0.5, 4.0, -1.0)
    assert vec.scale((1.0, -2.0, 3.0), 0.5) == (0.5, -1.0, 1.5)
    assert vec.over((1.0, -2.0, 3.0), 4.0) == (0.25, -0.5, 0.75)
    assert vec.length((2.0, -3.0, 6.0)) == 7.0
    assert vec.length((0.0, 0.0, 0.0)) == 0.0
