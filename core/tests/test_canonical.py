from yurecheck.trace import canonical


def test_正準はglTFとVRM1の約束でZが前_上がYで左がXの右手系() -> None:
    assert canonical.FRONT == (0.0, 0.0, 1.0)
    assert canonical.UP == (0.0, 1.0, 0.0)
    assert canonical.LEFT == (1.0, 0.0, 0.0)


def test_正準の長さはメートルで四元数はxyzwの順_glTFと同じにして素材の値を写し替えない() -> None:
    assert canonical.LENGTH_UNIT == "m"
    assert canonical.QUATERNION_ORDER == "xyzw"


def test_外積は右手系の向きで出る_左右の取り違えを符号で見つける() -> None:
    assert canonical.cross((1.0, 2.0, 3.0), (4.0, 5.0, 6.0)) == (-3.0, 6.0, -3.0)
    assert canonical.cross((0.0, 0.0, 1.0), (0.0, 1.0, 0.0)) == (-1.0, 0.0, 0.0)
