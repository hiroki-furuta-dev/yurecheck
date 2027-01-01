#pragma once

#include "Avatar.h"

#include "Components/PoseableMeshComponent.h"
#include "GameFramework/Actor.h"
#include "UObject/StrongObjectPtr.h"

#include "yurecheck/job.hpp"
#include "yurecheck/rig.hpp"

#include <map>
#include <string>
#include <vector>

namespace yurecheck::unreal {

[[nodiscard]] FTransform engine(const Rigid &pose);
[[nodiscard]] Rigid plain(const FTransform &pose);

class BoneRig final : public Rig {
  public:
    BoneRig(UWorld &world, const Avatar &avatar, const Job &job);
    ~BoneRig() override;

    [[nodiscard]] std::size_t count() const override;
    [[nodiscard]] Rigid local(std::size_t bone) const override;
    [[nodiscard]] Rigid world(std::size_t bone) const override;
    void place(std::size_t bone, const Rigid &local) override;
    [[nodiscard]] std::vector<Vec3> vertices(const std::string &mesh) const override;
    [[nodiscard]] const ClothSource *cloth() const override { return cloth_; }

    void wear(const ClothSource *cloth) { cloth_ = cloth; }
    [[nodiscard]] UPoseableMeshComponent &leader() const { return *bones_; }

  private:
    UPoseableMeshComponent *worn(USkeletalMesh *mesh);

    TStrongObjectPtr<AActor> actor_;
    TStrongObjectPtr<UPoseableMeshComponent> bones_;
    std::map<std::string, TStrongObjectPtr<UPoseableMeshComponent>> skins_;
    const ClothSource *cloth_ = nullptr;
};

}
