#pragma once

#include "yurecheck/bone.hpp"
#include "yurecheck/job.hpp"
#include "yurecheck/reference.hpp"
#include "yurecheck/rig.hpp"

#include <cstddef>
#include <cstdint>
#include <memory>
#include <vector>

namespace yurecheck {

struct ReferenceDeleter {
    void operator()(yrc_bone *bone) const;
};

void confirm_reference(std::int32_t status);

class ReferenceTool final : public SpringTool {
  public:
    ReferenceTool(Rig &rig, const Job &job);

    void reset() override;
    void adjust(std::size_t bone, const Joint &joint) override;
    [[nodiscard]] double advance(double dt) override;

  private:
    [[nodiscard]] yrc_frame frame() const;
    void write();

    Rig *rig_;
    std::vector<ChainJoint> chain_;
    std::size_t driver_;
    std::unique_ptr<yrc_bone, ReferenceDeleter> bone_;
};

}
