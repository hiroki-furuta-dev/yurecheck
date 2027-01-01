#include "KawaiiTool.h"

#if WITH_KAWAII_PHYSICS

#include "KawaiiPhysicsDeveloperSettings.h"

#include <stdexcept>

namespace yurecheck::unreal {

namespace {

constexpr double SPRING = 0.05;

}

KawaiiTool::KawaiiTool(BoneRig &rig, const Job &job) : ChainTool(rig, job) {
    GetMutableDefault<UKawaiiPhysicsDeveloperSettings>()->bUseFixedSubstepping = false;
    node_.RootBone.BoneName = FName(UTF8_TO_TCHAR(job.bones.at(chain_.front().bone).name.c_str()));
    open();
}

void KawaiiTool::tune(FComponentSpacePoseContext &) {
    const Joint &joint = shared(chain_);
    const double stiffness = joint.stiffness * SPRING;
    if (!(stiffness >= 0.0 && stiffness <= 1.0 && joint.drag_force >= 0.0 && joint.drag_force <= 1.0)) {
        throw std::invalid_argument("剛性か減衰が、KawaiiPhysics が黙って切り詰める値になっている。"
                                    "直し方: 剛性は 0〜20、減衰は 0〜1 の値を渡す");
    }
    node_.PhysicsSettings.Stiffness = static_cast<float>(stiffness);
    node_.PhysicsSettings.Damping = static_cast<float>(joint.drag_force);
    node_.Gravity = gravity(joint);
}

}

#endif
