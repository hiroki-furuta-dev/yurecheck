import ast
import math
from collections.abc import Callable, Mapping
from dataclasses import replace
from pathlib import Path

import pytest
from yurecheck.assets import avatar, swinging
from yurecheck.assets.avatar import Avatar
from yurecheck.assets.swinging import Tick
from yurecheck.ext import arrays
from yurecheck.ruler.bone import Chain, Rigid
from yurecheck.ruler.rot import IDENTITY
from yurecheck.search import holdout, knobs, matching
from yurecheck.search.knobs import Knob, Space, Timing
from yurecheck.search.matching import Condition, Matched, Plan, Sway
from yurecheck.synthetic import dress
from yurecheck.trace.manifest import Rejected

CORE = Path(__file__).resolve().parents[1]
TIMES = tuple(index / 60.0 for index in range(60))
TRUE = {"stiffness": 3.7, "damping": 0.22}


def knob(name: str, low: float, high: float, default: float) -> Knob:
    return Knob(name, low, high, "1", default, "髪", Timing.NEXT_TICK, None, name)


SPACE = Space((knob("stiffness", 0.5, 10.0, 8.0), knob("damping", 0.0, 1.0, 0.8)))


def flat(rows: list[list[list[float]]]) -> Sway:
    return Sway(TIMES[: len(rows)], arrays.floats(arrays.of(rows, "<f8")))


def ringing(values: Mapping[str, float], push: float) -> Sway:
    pace, loss = 2.0 * values["stiffness"], 3.0 * values["damping"]
    return flat([[[push * math.exp(-loss * at) * math.sin(pace * at), 0.0, 0.0]] for at in TIMES])


def condition(name: str, push: float) -> Condition:
    return Condition(name, ringing(TRUE, push), 0.5, lambda values: ringing(values, push))


LEARN = (condition("歩く", 0.1), condition("振り向く", 0.2))
UNSEEN = condition("跳ぶ", 0.3)


def matched(seed: int = 0, budget: int = 800) -> Matched:
    return matching.match(SPACE, LEARN, Plan(budget, seed))


def test_合成の目標のつまみを高精度に復元する() -> None:
    found = matched()
    assert found.best.setting == pytest.approx(tuple(TRUE.values()), abs=1e-6)
    assert found.best.distance is not None and found.best.distance < 1e-7
    assert found.default.setting == (8.0, 0.8) and found.default.distance is not None
    assert found.default.distance > 0.05
    assert (found.learned, len(found.trials) <= 800) == (("歩く", "振り向く"), True)


def test_同じ種なら試した設定も凍結した文も同じ_種が違えば違う() -> None:
    first, second, other = matched(1, 60), matched(1, 60), matched(2, 60)
    assert first.trials == second.trials
    assert matching.freeze(first) == matching.freeze(second) != matching.freeze(other)
    assert len(first.trials) == 55


def test_距離は時刻ごとの差のRMSを部位の長さで割る() -> None:
    source = flat([[[0.0, 0.0, 0.0], [0.0, 0.0, 0.0]], [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0]]])
    found = flat([[[3.0, 4.0, 0.0], [0.0, 0.0, 0.0]], [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0]]])
    assert matching.distance(source, found, 0.5) == pytest.approx(5.0)
    assert matching.distance(source, source, 0.5) == 0.0
    assert matching.pooled([3.0, 4.0]) == pytest.approx(math.sqrt(12.5))


def test_刻みの数か骨の数か時刻がそろわない軌跡は比べない() -> None:
    one = ringing(TRUE, 0.1)
    half = flat([[[0.0, 0.0, 0.0]]] * 30)
    late = Sway(tuple(at + 1.0 / 60.0 for at in TIMES), one.vectors)
    for other in (half, late, flat([[[0.0, 0.0, 0.0]] * 2] * 60)):
        with pytest.raises(Rejected, match=r"そろっていない。直し方: 同じ動きを同じ刻みで"):
            matching.distance(one, other, 0.5)


def test_形の違う揺れと有限でない揺れは受け取らない() -> None:
    with pytest.raises(Rejected, match=r"揺れ成分の形 \(60, 1, 3\) が、時刻 59 個.*直し方: "):
        Sway(TIMES[1:], ringing(TRUE, 0.1).vectors)
    with pytest.raises(Rejected, match=r"揺れ成分の形 \(1, 1, 2\).*直し方: "):
        flat([[[0.0, 0.0]]])
    with pytest.raises(Rejected, match=r"NaN か無限大がある。直し方: "):
        flat([[[math.nan, 0.0, 0.0]]])


def broken(line: float) -> Callable[[Mapping[str, float]], Sway]:
    def play(values: Mapping[str, float]) -> Sway:
        if values["stiffness"] > line:
            raise Rejected("計算が発散した。直し方: 剛性を下げる")
        return ringing(values, 0.1)

    return play


def test_測れない候補は失敗として残し_測れた候補から選ぶ() -> None:
    found = matching.match(SPACE, [replace(LEARN[0], play=broken(6.0))], Plan(600, 0))
    assert found.default.distance is None and "発散" in found.default.failure
    assert found.best.setting == pytest.approx(tuple(TRUE.values()), abs=1e-5)
    with pytest.raises(Rejected, match=r"測れた候補が1つも無い\(既定の設定での理由: 計算が発散した.*直し方: "):
        matching.match(SPACE, [replace(LEARN[0], play=broken(0.0))], Plan(20, 0))


def test_未知の条件で_源と既定と合わせた後を並べ_補助の距離も出す() -> None:
    text = matching.freeze(matched())
    sha256 = holdout.unsealed(text)[1]
    shown = matching.compare(text, SPACE, [UNSEEN], {"最大の差": lambda first, second: 0.125}).splitlines()
    assert shown[0] == "| 条件 | 設定 | 揺れの大きさ(÷長さ) | 源との距離(÷長さ) | 最大の差 | 備考 |"
    cells = [[cell.strip() for cell in line.split("|")[1:-1]] for line in shown[2:5]]
    assert [row[:2] for row in cells] == [["跳ぶ", "源"], ["跳ぶ", "行き先の既定"], ["跳ぶ", "合わせた後"]]
    assert (cells[0][3], {row[4] for row in cells}, {row[5] for row in cells}) == ("0", {"0.125"}, {""})
    assert float(cells[1][3]) > 0.1 and float(cells[2][3]) < 1e-6
    assert cells[2][2] == cells[0][2]
    assert float(cells[0][2]) == pytest.approx(matching.rms(UNSEEN.source.vectors, 0.5), rel=1e-3)
    assert shown[8:10] == ["| stiffness | 8 | 3.7 |", "| damping | 0.8 | 0.22 |"]
    assert shown[11] == f"学習の条件: 歩く、振り向く。凍結した設定の SHA-256: {sha256}"


def test_未知の条件で測れない行は_消さずに理由を出す() -> None:
    text = matching.freeze(matched())
    rows = matching.compare(text, SPACE, [replace(UNSEEN, play=broken(6.0))]).splitlines()
    assert rows[3] == "| 跳ぶ | 行き先の既定 | — | — | 測れない: 計算が発散した。直し方: 剛性を下げる |"


def test_学習に使った条件は未知の条件にしない_名前も重ねない() -> None:
    text = matching.freeze(matched(budget=20))
    with pytest.raises(Rejected, match=r"未知の条件に入っている: 歩く。直し方: "):
        matching.compare(text, SPACE, [UNSEEN, LEARN[0]])
    for given in ((), (UNSEEN, UNSEEN)):
        with pytest.raises(Rejected, match=r"同じ名前の条件がある。直し方: "):
            matching.compare(text, SPACE, given)
    for name, length in (("", 1.0), ("a", 0.0), ("a", math.inf)):
        with pytest.raises(Rejected, match=r"正の有限の数でない。直し方: "):
            replace(UNSEEN, name=name, length_m=length)


def test_凍結した設定を書き換えるか_つまみの宣言を変えると読まない() -> None:
    found = matched(budget=20)
    text = matching.freeze(found)
    assert matching.verified(text, SPACE).setting == found.best.setting
    with pytest.raises(Rejected, match=r"SHA-256 と合わない"):
        matching.verified(text.replace('"seed":0', '"seed":1'), SPACE)
    wider = Space((knob("stiffness", 0.5, 11.0, 8.0), SPACE.knobs[1]))
    with pytest.raises(Rejected, match=r"つまみの宣言が凍結したときと違う。直し方: "):
        matching.verified(text, wider)
    with pytest.raises(Rejected, match=r"schema が yurecheck.matching/1.0.0 でない。直し方: "):
        matching.verified(holdout.sealed({"schema": "other"}), SPACE)


HAIR = avatar.load(dress.glb(1.0, 0.3, 0.4))
HAIR_SPACE = Space((knob("stiffness", 0.1, 4.0, 1.0), knob("dragForce", 0.05, 0.95, 0.4)))


def swung(found: Avatar, pace: float) -> Sway:
    rests = [node.rest for node in found.nodes]
    x, y, z = rests[0].position
    ticks = [Tick([Rigid((x, y, z + 0.05 * math.sin(pace * math.pi * at)), IDENTITY), *rests[1:]]) for at in TIMES[:30]]
    frames = swinging.run(found, ticks, 1.0 / 60.0)
    return flat(
        [
            [list(apart) for apart in swinging.swings(found, avatar.world(found, tick.poses), frame.placed)]
            for tick, frame in zip(ticks, frames, strict=True)
        ]
    )


def hair(values: Mapping[str, float], pace: float) -> Sway:
    (strand,) = HAIR.strands
    joints = tuple(
        replace(joint, stiffness=values["stiffness"], drag_force=values["dragForce"]) for joint in strand.chain.joints
    )
    return swung(replace(HAIR, strands=(replace(strand, chain=Chain(joints)),)), pace)


def test_合成アバターの髪の軌跡から_剛性と抗力を復元し_未知の動きでも近づく() -> None:
    goal = {"stiffness": 2.3, "dragForce": 0.65}

    def moving(name: str, pace: float) -> Condition:
        return Condition(name, hair(goal, pace), 0.3, lambda values: hair(values, pace))

    found = matching.match(HAIR_SPACE, [moving("ゆっくり", 4.0)], Plan(400, 0))
    assert knobs.named(HAIR_SPACE, found.best.setting) == pytest.approx(goal, abs=1e-3)
    rows = matching.compare(matching.freeze(found), HAIR_SPACE, [moving("速い", 7.0)]).splitlines()
    default, after = (float(line.split("|")[4]) for line in rows[3:5])
    assert after < 0.01 * default


def test_合わせ込みは物差しも素材も直接読み込まない() -> None:
    tree = ast.parse((CORE / "yurecheck/search/matching.py").read_text(encoding="utf-8"))
    modules = {node.module or "" for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    assert "yurecheck.search" in modules
    assert not [name for name in modules if name.startswith(("yurecheck.ruler", "yurecheck.assets"))]
