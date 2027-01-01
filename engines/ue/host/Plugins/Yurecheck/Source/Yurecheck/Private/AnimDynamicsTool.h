#pragma once

#include "ChainTool.h"

#include "BoneControllers/AnimNode_AnimDynamics.h"

namespace yurecheck::unreal {

class AnimDynamicsTool final : public ChainTool<FAnimNode_AnimDynamics> {
  public:
    AnimDynamicsTool(BoneRig &rig, const Job &job);

  private:
    void tune(FComponentSpacePoseContext &context) override;
};

}
