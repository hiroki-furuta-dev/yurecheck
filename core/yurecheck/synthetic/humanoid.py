from yurecheck.assets import vrm
from yurecheck.assets.skeleton import Bone, Skeleton
from yurecheck.assets.vrm import SpringJoint
from yurecheck.synthetic.chain import at

BONES = (
    Bone("hips", -1, at(0.0, 1.0, 0.0), "hips"),
    Bone("spine", 0, at(0.0, 0.1, 0.0), "spine"),
    Bone("head", 1, at(0.0, 0.5, 0.0), "head"),
    Bone("left_upper_leg", 0, at(0.1, -0.05, 0.0), "leftUpperLeg"),
    Bone("left_lower_leg", 3, at(0.0, -0.45, 0.0), "leftLowerLeg"),
    Bone("left_foot", 4, at(0.0, -0.45, 0.0), "leftFoot"),
    Bone("right_upper_leg", 0, at(-0.1, -0.05, 0.0), "rightUpperLeg"),
    Bone("right_lower_leg", 6, at(0.0, -0.45, 0.0), "rightLowerLeg"),
    Bone("right_foot", 7, at(0.0, -0.45, 0.0), "rightFoot"),
    Bone("left_upper_arm", 1, at(0.2, 0.35, 0.0), "leftUpperArm"),
    Bone("left_lower_arm", 9, at(0.25, 0.0, 0.0), "leftLowerArm"),
    Bone("left_hand", 10, at(0.25, 0.0, 0.0), "leftHand"),
    Bone("right_upper_arm", 1, at(-0.2, 0.35, 0.0), "rightUpperArm"),
    Bone("right_lower_arm", 12, at(-0.25, 0.0, 0.0), "rightLowerArm"),
    Bone("right_hand", 13, at(-0.25, 0.0, 0.0), "rightHand"),
    Bone("marker_left", 0, at(0.2, 0.0, 0.0), None),
    Bone("marker_up", 0, at(0.0, 0.3, 0.0), None),
    Bone("marker_front", 0, at(0.0, 0.0, 0.1), None),
    Bone("ruler_end", 17, at(0.0, 0.0, 1.0), None),
    Bone("chain0", 2, at(0.0, 0.1, -0.1), None),
    Bone("chain1", 19, at(0.0, 0.0, -0.1), None),
    Bone("chain2", 20, at(0.0, 0.0, -0.1), None),
    Bone("chain3", 21, at(0.0, 0.0, -0.1), None),
)
SKELETON = Skeleton("synthetic-humanoid", BONES, (0, 15, 16, 17))
RULER = (17, 18)
CHAIN = (19, 20, 21, 22)


def spring(stiffness: float, gravity_power: float, drag_force: float) -> tuple[SpringJoint, ...]:
    return tuple(SpringJoint(bone, 0.0, stiffness, gravity_power, (0.0, -1.0, 0.0), drag_force) for bone in CHAIN)


def glb(stiffness: float, gravity_power: float, drag_force: float) -> bytes:
    return vrm.glb(SKELETON, spring(stiffness, gravity_power, drag_force))
