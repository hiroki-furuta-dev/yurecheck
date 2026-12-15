from yurecheck.assets.skeleton import Affine, Bone, Skeleton


def at(x: float, y: float, z: float) -> Affine:
    return ((1.0, 0.0, 0.0, x), (0.0, 1.0, 0.0, y), (0.0, 0.0, 1.0, z))


SKELETON = Skeleton(
    "synthetic-chain",
    (
        Bone("root", -1, at(0.0, 1.0, 0.0), "hips"),
        Bone("marker_left", 0, at(0.2, 0.0, 0.0), None),
        Bone("marker_up", 0, at(0.0, 0.3, 0.0), None),
        Bone("marker_front", 0, at(0.0, 0.0, 0.1), None),
        Bone("chain0", 0, at(0.0, -0.1, 0.0), None),
        Bone("chain1", 4, at(0.0, -0.1, 0.0), None),
        Bone("chain2", 5, at(0.0, -0.1, 0.0), None),
    ),
    (0, 1, 2, 3),
)
PARENTS = tuple(bone.parent for bone in SKELETON.bones)
