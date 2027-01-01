#pragma once

#if WITH_KAWAII_PHYSICS

#include "ChainTool.h"

#include "AnimNode_KawaiiPhysics.h"

namespace yurecheck::unreal {

class KawaiiTool final : public ChainTool<FAnimNode_KawaiiPhysics> {
  public:
    KawaiiTool(BoneRig &rig, const Job &job);

  private:
    void tune(FComponentSpacePoseContext &context) override;
};

}

#endif
