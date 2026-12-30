#pragma once

#include "yurecheck/bone.hpp"
#include "yurecheck/coordinates.hpp"
#include "yurecheck/job.hpp"
#include "yurecheck/rig.hpp"

#include <cstddef>
#include <cstdint>
#include <string>
#include <vector>

namespace yurecheck::fakes {

class FakeRig final : public Rig {
  public:
    FakeRig(const std::vector<JobBone> &bones, const std::vector<Vec3> &rest);

    [[nodiscard]] std::size_t count() const override;
    [[nodiscard]] Rigid local(std::size_t bone) const override;
    [[nodiscard]] Rigid world(std::size_t bone) const override;
    void place(std::size_t bone, const Rigid &local) override;
    [[nodiscard]] std::vector<Vec3> vertices(const std::string &mesh) const override;

    [[nodiscard]] const std::vector<std::size_t> &placed() const;

  private:
    std::vector<std::int32_t> parents_;
    std::vector<Rigid> locals_;
    std::vector<std::size_t> placed_;
};

}
