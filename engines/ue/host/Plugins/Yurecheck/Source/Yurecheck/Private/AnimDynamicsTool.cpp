#include "AnimDynamicsTool.h"

#include "Stepping.h"

#include "Animation/Skeleton.h"
#include "Misc/MemStack.h"

#include "yurecheck/pose.hpp"

#include <algorithm>
#include <stdexcept>
#include <string>

namespace yurecheck::unreal {

namespace {

constexpr double GRAVITY_M = 9.81;
constexpr float SPRING = 5000.0F;
constexpr double BOX_CM = 10.0;
constexpr double FREE_DEG = 180.0;

FTransform rest(const ChainJoint &found) {
    return engine(to_unreal({.position = found.joint.translation, .rotation = found.joint.rotation}));
}

std::size_t driver(const Job &job) {
    if (job.chain.empty()) {
        throw std::invalid_argument("関節が無い。直し方: 鎖の関節を根元から順に渡す");
    }
    const std::int32_t first = job.bones.at(job.chain.front().bone).parent;
    std::int32_t parent = first;
    for (const ChainJoint &found : job.chain) {
        if (parent < 0 || job.bones.at(found.bone).parent != parent) {
            throw std::invalid_argument("AnimDynamics の鎖が1本につながっていないか、根元の骨に親が無い。"
                                        "直し方: 親の骨の下の、枝分かれの無い鎖を1本だけ、根元から順に渡す");
        }
        parent = static_cast<std::int32_t>(found.bone);
    }
    return static_cast<std::size_t>(first);
}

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

AnimDynamicsTool::AnimDynamicsTool(BoneRig &rig, const Job &job)
    : rig_(&rig), chain_(job.chain), driver_(driver(job)),
      component_(NewObject<USkeletalMeshComponent>(rig.leader().GetOwner())),
      animation_(NewObject<UAnimInstance>(component_.Get())), proxy_(std::make_unique<Proxy>(animation_.Get())) {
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
    TArray<FBoneIndexType> bones;
    for (std::size_t bone = 0; bone < rig.count(); ++bone) {
        bones.Add(static_cast<FBoneIndexType>(bone));
    }
    const USkeletalMesh *asset = CastChecked<USkeletalMesh>(rig.leader().GetSkinnedAsset());
    proxy_->PreUpdate(animation_.Get(), 0.0F);
    proxy_->GetRequiredBones().InitializeTo(bones, UE::Anim::FCurveFilterSettings(), *asset->GetSkeleton());
    node_.Initialize_AnyThread(FAnimationInitializeContext(proxy_.get()));
    node_.CacheBones_AnyThread(FAnimationCacheBonesContext(proxy_.get()));
}

void AnimDynamicsTool::reset() {
    for (const ChainJoint &found : chain_) {
        rig_->place(found.bone, plain(rest(found)));
    }
    node_.ResetDynamics(ETeleportType::ResetPhysics);
}

void AnimDynamicsTool::adjust(std::size_t bone, const Joint &joint) {
    const auto found = std::ranges::find(chain_, bone, &ChainJoint::bone);
    if (found == chain_.end()) {
        throw std::invalid_argument("つまみの骨 " + std::to_string(bone) +
                                    " が鎖に無い。直し方: 鎖の関節の骨の番号を書く");
    }
    found->joint = joint;
}

double AnimDynamicsTool::advance(double dt) {
    const float step = step_length(dt);
    proxy_->PreUpdate(animation_.Get(), step);
    node_.PreUpdate(animation_.Get());
    FMemMark mark(FMemStack::Get());
    FComponentSpacePoseContext context(proxy_.get());
    FCompactPose given;
    given.SetBoneContainer(&proxy_->GetRequiredBones());
    for (std::size_t bone = 0; bone < rig_->count(); ++bone) {
        given[FCompactPoseBoneIndex(static_cast<int32>(bone))] = engine(rig_->local(bone));
    }
    for (const ChainJoint &found : chain_) {
        given[FCompactPoseBoneIndex(static_cast<int32>(found.bone))] = rest(found);
    }
    context.Pose.InitPose(given);
    tune(context);
    node_.UpdateInternal(FAnimationUpdateContext(proxy_.get(), step));
    TArray<FBoneTransform> moved;
    node_.EvaluateSkeletalControl_AnyThread(context, moved);
    if (moved.Num() != static_cast<int32>(chain_.size())) {
        throw std::runtime_error("AnimDynamics が鎖の骨を全部は返さない。"
                                 "直し方: p.AnimDynamics のコンソール変数を既定に戻す");
    }
    FTransform parent = engine(rig_->world(driver_));
    for (const FBoneTransform &found : moved) {
        rig_->place(found.BoneIndex.GetInt(), plain(found.Transform.GetRelativeTransform(parent)));
        parent = found.Transform;
    }
    return step;
}

void AnimDynamicsTool::tune(FComponentSpacePoseContext &context) {
    const Joint &shared = chain_.front().joint;
    if (!std::ranges::all_of(chain_, [&shared](const ChainJoint &found) {
            const Joint &own = found.joint;
            return own.stiffness == shared.stiffness && own.gravity_power == shared.gravity_power &&
                   own.gravity_dir == shared.gravity_dir && own.drag_force == shared.drag_force;
        })) {
        throw std::invalid_argument("AnimDynamics は、剛性・重力・減衰を鎖に1組しか持てない。"
                                    "直し方: 鎖の全部の関節に同じ値を渡す");
    }
    const float damping = static_cast<float>(shared.drag_force);
    const Rigid down = {.position = shared.gravity_dir, .rotation = {0.0, 0.0, 0.0, 1.0}};
    node_.AngularSpringConstant = static_cast<float>(shared.stiffness) * SPRING;
    node_.GravityOverride = engine(to_unreal(down)).GetTranslation() * shared.gravity_power * GRAVITY_M;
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
