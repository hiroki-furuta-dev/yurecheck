#include "AnimDynamicsTool.h"

#include <algorithm>

namespace yurecheck::unreal {

namespace {

constexpr float SPRING = 5000.0F;
constexpr double BOX_CM = 10.0;
constexpr double FREE_DEG = 180.0;

FAnimPhysBodyDefinition body(const FName &bone, const FVector &reach) {
    const FVector size = reach.GetAbs();
    FAnimPhysBodyDefinition found;
    found.BoundBone.BoneName = bone;
    found.BoxExtents = FVector(BOX_CM);
    found.LocalJointOffset = reach / 2.0;
    found.ConstraintSetup.AngularLimitsMin = FVector(-FREE_DEG);
    found.ConstraintSetup.AngularLimitsMax = FVector(FREE_DEG);
    const AnimPhysTwistAxis flat = size.Y > size.X ? AnimPhysTwistAxis::AxisY : AnimPhysTwistAxis::AxisX;
    found.ConstraintSetup.AngularTargetAxis = size.Z > FMath::Max(size.X, size.Y) ? AnimPhysTwistAxis::AxisZ : flat;
    return found;
}

}

AnimDynamicsTool::AnimDynamicsTool(BoneRig &rig, const Job &job) : ChainTool(rig, job) {
    switch_off(TEXT("p.AnimDynamicsAdaptiveSubstep"));
    node_.PhysicsBodyDefinitions.Reset();
    for (std::size_t index = 0; index < chain_.size(); ++index) {
        const ChainJoint &next = chain_.at(std::min(index + 1, chain_.size() - 1));
        const FName bone(UTF8_TO_TCHAR(job.bones.at(chain_.at(index).bone).name.c_str()));
        node_.PhysicsBodyDefinitions.Add(body(bone, rest(next).GetTranslation()));
    }
    node_.BoundBone.BoneName = node_.PhysicsBodyDefinitions[0].BoundBone.BoneName;
    node_.ChainEnd.BoneName = node_.PhysicsBodyDefinitions.Last().BoundBone.BoneName;
    node_.bChain = node_.bAngularSpring = node_.bUseGravityOverride = true;
    node_.bOverrideLinearDamping = node_.bOverrideAngularDamping = true;
    node_.bEnableWind = false;
    open();
}

void AnimDynamicsTool::tune(FComponentSpacePoseContext &context) {
    const Joint &joint = shared(chain_);
    const float damping = static_cast<float>(joint.drag_force);
    node_.AngularSpringConstant = static_cast<float>(joint.stiffness) * SPRING;
    node_.GravityOverride = gravity(joint);
    node_.LinearDampingOverride = node_.AngularDampingOverride = damping;
    for (int32 index = 0; index < node_.GetNumBodies(); ++index) {
        FAnimPhysRigidBody &held = const_cast<FAnimPhysRigidBody &>(node_.GetPhysBody(index));
        held.LinearDamping = held.AngularDamping = damping;
    }
    for (std::size_t index = 0; index < chain_.size(); ++index) {
        FAnimPhysConstraintSetup &setup = node_.PhysicsBodyDefinitions[static_cast<int32>(index)].ConstraintSetup;
        FVector axis = FVector::ZeroVector;
        axis[static_cast<int32>(setup.AngularTargetAxis)] = 1.0;
        const FCompactPoseBoneIndex bone(static_cast<int32>(chain_.at(index).bone));
        const FQuat turn = context.Pose.GetComponentSpaceTransform(bone).GetRotation();
        setup.AngularTarget = index == 0 ? axis : turn.RotateVector(axis);
    }
}

}
