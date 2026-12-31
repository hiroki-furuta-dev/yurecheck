#pragma once

#include "fake_rig.hpp"
#include "yurecheck/coordinates.hpp"
#include "yurecheck/job.hpp"
#include "yurecheck/rig.hpp"

#include <cstddef>
#include <string>
#include <vector>

namespace yurecheck::fakes {

struct Wardrobe {
    std::vector<std::string> solver;
    std::vector<std::string> render;
    std::size_t shed;
};

class ClothedRig final : public Rig, public ClothSource {
  public:
    ClothedRig(const std::vector<JobBone> &bones, const std::vector<Vec3> &rest, Wardrobe wardrobe);

    [[nodiscard]] std::size_t count() const override;
    [[nodiscard]] Rigid local(std::size_t bone) const override;
    [[nodiscard]] Rigid world(std::size_t bone) const override;
    void place(std::size_t bone, const Rigid &local) override;
    [[nodiscard]] std::vector<Vec3> vertices(const std::string &mesh) const override;
    [[nodiscard]] const ClothSource *cloth() const override;
    [[nodiscard]] std::vector<std::string> solver_meshes() const override;
    [[nodiscard]] std::vector<std::string> render_meshes() const override;
    [[nodiscard]] std::vector<Vec3> solver_vertices(const std::string &mesh) const override;
    [[nodiscard]] std::vector<Vec3> render_vertices(const std::string &mesh) const override;

    [[nodiscard]] const std::vector<std::size_t> &placed() const;

  private:
    [[nodiscard]] std::vector<Vec3> carried(const std::vector<Vec3> &offsets) const;

    FakeRig bones_;
    Wardrobe wardrobe_;
};

}
