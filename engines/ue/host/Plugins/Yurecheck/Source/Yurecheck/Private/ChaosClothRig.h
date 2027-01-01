#pragma once

#include "BoneRig.h"

#include "Components/SkeletalMeshComponent.h"

#include <string>
#include <vector>

namespace yurecheck::unreal {

class ChaosClothRig final : public ClothSource, public SpringTool {
  public:
    explicit ChaosClothRig(BoneRig &rig);
    ~ChaosClothRig() override;

    [[nodiscard]] std::vector<std::string> solver_meshes() const override;
    [[nodiscard]] std::vector<std::string> render_meshes() const override;
    [[nodiscard]] std::vector<Vec3> solver_vertices(const std::string &mesh) const override;
    [[nodiscard]] std::vector<Vec3> render_vertices(const std::string &mesh) const override;

    void reset() override;
    void adjust(std::size_t bone, const Joint &joint) override;
    [[nodiscard]] double advance(double dt) override;

  private:
    BoneRig *rig_;
    TStrongObjectPtr<USkeletalMeshComponent> skin_;
};

}
