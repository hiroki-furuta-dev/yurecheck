#pragma once

#include "BoneRig.h"

#include "Animation/AnimInstance.h"
#include "Animation/AnimInstanceProxy.h"
#include "BoneControllers/AnimNode_AnimDynamics.h"
#include "Components/SkeletalMeshComponent.h"

#include <memory>
#include <vector>

namespace yurecheck::unreal {

class AnimDynamicsTool final : public SpringTool {
  public:
    AnimDynamicsTool(BoneRig &rig, const Job &job);

    void reset() override;
    void adjust(std::size_t bone, const Joint &joint) override;
    [[nodiscard]] double advance(double dt) override;

  private:
    struct Proxy final : FAnimInstanceProxy {
        using FAnimInstanceProxy::FAnimInstanceProxy;
        using FAnimInstanceProxy::PreUpdate;
    };

    void tune(FComponentSpacePoseContext &context);

    BoneRig *rig_;
    std::vector<ChainJoint> chain_;
    std::size_t driver_;
    TStrongObjectPtr<USkeletalMeshComponent> component_;
    TStrongObjectPtr<UAnimInstance> animation_;
    std::unique_ptr<Proxy> proxy_;
    FAnimNode_AnimDynamics node_;
};

}
