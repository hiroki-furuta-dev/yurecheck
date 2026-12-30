#pragma once

#include "yurecheck/bone.hpp"

#include <array>

namespace yurecheck {

using Affine = std::array<double, 12>;

[[nodiscard]] Rigid from_unreal(const Rigid &pose);
[[nodiscard]] Rigid to_unreal(const Rigid &pose);
[[nodiscard]] Affine affine(const Rigid &pose);

}
