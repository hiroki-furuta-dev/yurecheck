#pragma once

#include "BoneRig.h"
#include "Stepping.h"

#include "Animation/AnimInstance.h"
#include "Animation/AnimInstanceProxy.h"
#include "Animation/Skeleton.h"
#include "Components/SkeletalMeshComponent.h"
#include "Misc/MemStack.h"

#include <cstddef>
#include <memory>
#include <vector>

namespace yurecheck::unreal {

[[nodiscard]] FTransform rest(const ChainJoint &found);
[[nodiscard]] std::size_t driver(const Job &job);
[[nodiscard]] const Joint &shared(const std::vector<ChainJoint> &chain);
[[nodiscard]] FVector gravity(const Joint &joint);
void retune(std::vector<ChainJoint> &chain, std::size_t bone, const Joint &joint);
void settle(BoneRig &rig, std::size_t driver, const std::vector<ChainJoint> &chain,
            const TArray<FBoneTransform> &moved);

template <typename Node> class ChainTool : public SpringTool {
  public:
    ChainTool(BoneRig &rig, const Job &job)
        : chain_(job.chain), rig_(&rig), driver_(driver(job)),
          component_(NewObject<USkeletalMeshComponent>(rig.leader().GetOwner())),
          animation_(NewObject<UAnimInstance>(component_.Get())), proxy_(std::make_unique<Proxy>(animation_.Get())) {}

    void reset() override {
        for (const ChainJoint &found : chain_) {
            rig_->place(found.bone, plain(rest(found)));
        }
        node_.ResetDynamics(ETeleportType::ResetPhysics);
    }

    void adjust(std::size_t bone, const Joint &joint) override { retune(chain_, bone, joint); }

    [[nodiscard]] double advance(double dt) override {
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
        settle(*rig_, driver_, chain_, moved);
        return step;
    }

  protected:
    virtual void tune(FComponentSpacePoseContext &context) = 0;

    void open() {
        TArray<FBoneIndexType> bones;
        for (std::size_t bone = 0; bone < rig_->count(); ++bone) {
            bones.Add(static_cast<FBoneIndexType>(bone));
        }
        const USkeletalMesh *asset = CastChecked<USkeletalMesh>(rig_->leader().GetSkinnedAsset());
        proxy_->PreUpdate(animation_.Get(), 0.0F);
        proxy_->GetRequiredBones().InitializeTo(bones, UE::Anim::FCurveFilterSettings(), *asset->GetSkeleton());
        node_.Initialize_AnyThread(FAnimationInitializeContext(proxy_.get()));
        node_.CacheBones_AnyThread(FAnimationCacheBonesContext(proxy_.get()));
    }

    std::vector<ChainJoint> chain_;
    Node node_;

  private:
    struct Proxy final : FAnimInstanceProxy {
        using FAnimInstanceProxy::FAnimInstanceProxy;
        using FAnimInstanceProxy::PreUpdate;
    };

    BoneRig *rig_;
    std::size_t driver_;
    TStrongObjectPtr<USkeletalMeshComponent> component_;
    TStrongObjectPtr<UAnimInstance> animation_;
    std::unique_ptr<Proxy> proxy_;
};

}
