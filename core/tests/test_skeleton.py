from dataclasses import replace

import pytest
from yurecheck.assets import skeleton
from yurecheck.assets.skeleton import Bone, Skeleton
from yurecheck.ext import jsonvalue
from yurecheck.synthetic import chain
from yurecheck.trace.manifest import Rejected

TURN = ((0.0, -1.0, 0.0, 1.0), (1.0, 0.0, 0.0, 2.0), (0.0, 0.0, 1.0, 3.0))


def test_変換の合成は外側の回転を内側の移動に掛けてから足す_親の向きが子の位置に伝わる() -> None:
    assert skeleton.compose(TURN, chain.at(1.0, 0.0, 0.0)) == (
        (0.0, -1.0, 0.0, 1.0),
        (1.0, 0.0, 0.0, 3.0),
        (0.0, 0.0, 1.0, 3.0),
    )
    assert skeleton.compose(TURN, TURN) == ((-1.0, 0.0, 0.0, -1.0), (0.0, -1.0, 0.0, 3.0), (0.0, 0.0, 1.0, 6.0))
    assert skeleton.compose(chain.at(1.0, 2.0, 3.0), chain.at(0.5, 0.25, -1.0)) == chain.at(1.5, 2.25, 2.0)


def test_世界の変換は親をたどって重ねる_親の無い骨はそのまま() -> None:
    found = skeleton.world(
        [-1, 0, 1, 0], [TURN, chain.at(1.0, 0.0, 0.0), chain.at(0.0, 1.0, 0.0), chain.at(0.0, 0.0, 2.0)]
    )
    assert skeleton.positions(found) == [(1.0, 2.0, 3.0), (1.0, 3.0, 3.0), (0.0, 3.0, 3.0), (1.0, 2.0, 5.0)]
    with pytest.raises(ValueError, match="zip"):
        skeleton.world([-1], [TURN, TURN])


def test_四面体の体積は右手系の順で正_左右を入れ替えると負になる() -> None:
    points = [(0.0, 0.0, 0.0), (2.0, 0.0, 0.0), (0.0, 3.0, 0.0), (0.0, 0.0, 4.0)]
    assert skeleton.volume(points) == 4.0
    assert skeleton.volume([points[0], points[2], points[1], points[3]]) == -4.0
    mirrored = [(-x, y, z) for x, y, z in points]
    assert skeleton.volume(mirrored) == -4.0
    moved = [(x + 1.0, y - 2.0, z + 0.5) for x, y, z in points]
    assert skeleton.volume(moved) == 4.0
    assert skeleton.minus((1.0, 2.0, 3.0), (0.5, 4.0, -1.0)) == (0.5, -2.0, 4.0)


def test_骨格の定義は書いて読むと同じ値に戻る_hashは書き出しの文字列から決まる() -> None:
    source = skeleton.text(chain.SKELETON)
    assert skeleton.load(source) == chain.SKELETON
    assert skeleton.sha256(chain.SKELETON) == skeleton.sha256(skeleton.load(source))
    renamed = replace(chain.SKELETON, asset_id="other")
    assert skeleton.sha256(renamed) != skeleton.sha256(chain.SKELETON)
    assert skeleton.as_json(chain.SKELETON)["probe"] == [0, 1, 2, 3]
    assert skeleton.as_json(chain.SKELETON)["schema"] == "yurecheck.skeleton/1.0.0"
    first = (jsonvalue.items(skeleton.as_json(chain.SKELETON)["bones"]) or [])[0]
    assert first == {
        "name": "root",
        "parent": -1,
        "humanoid": "hips",
        "rest_local": [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 1.0], [0.0, 0.0, 1.0, 0.0]],
    }


def test_形の違う骨格の定義は読まない() -> None:
    with pytest.raises(Rejected, match="骨格の定義を読めない: JSON として読めない"):
        skeleton.load("{")
    with pytest.raises(Rejected, match="骨格の定義がスキーマに合わない"):
        skeleton.load("[]")
    with pytest.raises(Rejected, match="'probe' is a required property"):
        skeleton.load(
            jsonvalue.canonical(
                {key: value for key, value in skeleton.as_json(chain.SKELETON).items() if key != "probe"}
            )
        )
    with pytest.raises(Rejected, match="has non-unique elements"):
        skeleton.load(jsonvalue.canonical({**skeleton.as_json(chain.SKELETON), "probe": [0, 1, 1, 3]}))


def test_親が後ろにある骨格は使わない_親の変換を先に決められない() -> None:
    bones = (*chain.SKELETON.bones[:4], Bone("late", 5, chain.at(0.0, 0.0, 0.0), None), *chain.SKELETON.bones[5:])
    assert skeleton.problem(Skeleton("x", bones, (0, 1, 2, 3))) == (
        "骨 4(late)の親 5 が、自分より前に無い。直し方: 親を子より前に並べる"
    )
    own = (*chain.SKELETON.bones[:4], Bone("self", 4, chain.at(0.0, 0.0, 0.0), None))
    assert "骨 4(self)の親 4" in (skeleton.problem(Skeleton("x", own, (0, 1, 2, 3))) or "")
    with pytest.raises(Rejected, match="骨格の定義が使えない: 骨 4"):
        skeleton.load(skeleton.text(Skeleton("x", bones, (0, 1, 2, 3))))


def test_検算の骨が無い番号か同じ平面なら使わない_体積が0では向きを確かめられない() -> None:
    assert skeleton.problem(replace(chain.SKELETON, probe=(0, 1, 2, 7))) == (
        "検算の骨の番号 7 が、骨の数 7 を超える。直し方: probe に、ある骨の番号を書く"
    )
    assert skeleton.problem(replace(chain.SKELETON, probe=(0, 1, 2, 6))) is not None
    assert skeleton.problem(replace(chain.SKELETON, probe=(0, 4, 5, 6))) == (
        "検算の4本の骨が rest で同じ平面にある。直し方: probe に、左右・上下・前後に離れた4本の骨を選ぶ"
    )
    assert skeleton.problem(replace(chain.SKELETON, probe=(6, 1, 2, 3))) is None
