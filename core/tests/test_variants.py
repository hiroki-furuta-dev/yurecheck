from dataclasses import replace

import pytest
from yurecheck.assets import avatar, variants
from yurecheck.assets.avatar import Hit
from yurecheck.ruler.bone import Joint, Sphere
from yurecheck.synthetic import dress
from yurecheck.trace.manifest import Rejected

LOADED = avatar.load(dress.glb(2.0, 0.5, 0.5))
HITS = (Hit(1, Sphere((0.0, 0.0, 0.0), 0.1)),)
FOUND = replace(LOADED, strands=tuple(replace(LOADED.strands[0], name=name, hits=HITS) for name in ("first", "second")))


def joints(name: str) -> list[Joint]:
    return [joint for strand in variants.applied(FOUND, name).strands for joint in strand.chain.joints]


def test_既定の変種は何も変えない() -> None:
    assert variants.applied(FOUND, "default") == FOUND


@pytest.mark.parametrize(("name", "stiffness", "drag"), [("stiff", 20.0, 0.9), ("loose", 0.2, 0.1)])
def test_固すぎとゆるすぎは剛性と抗力だけを全部の鎖で変える(name: str, stiffness: float, drag: float) -> None:
    before = [joint for strand in FOUND.strands for joint in strand.chain.joints]
    for joint, old in zip(joints(name), before, strict=True):
        assert (joint.stiffness, joint.drag_force) == pytest.approx((stiffness, drag))
        assert replace(joint, stiffness=old.stiffness, drag_force=old.drag_force) == old
    assert [strand.hits for strand in variants.applied(FOUND, name).strands] == [HITS, HITS]


def test_剛性0の鎖も固すぎでは固くなる() -> None:
    limp = avatar.load(dress.glb(0.0, 0.5, 1.0))
    joint = variants.applied(limp, "stiff").strands[0].chain.joints[0]
    assert (joint.stiffness, joint.drag_force) == (10.0, 1.0)


def test_当たり判定なしは全部の鎖の当たり判定だけを外す() -> None:
    found = variants.applied(FOUND, "no_colliders")
    assert found.strands == tuple(replace(strand, hits=()) for strand in FOUND.strands)
    assert (found.nodes, found.humanoid) == (FOUND.nodes, FOUND.humanoid)


def test_無い変種は拒む() -> None:
    with pytest.raises(Rejected, match="変種 soft が無い。直し方: 次のどれかを書く: default, stiff, loose, no_collid"):
        variants.applied(FOUND, "soft")
