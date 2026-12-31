#pragma once

#include "yurecheck/bone.hpp"

#include <array>
#include <cstdint>
#include <map>
#include <string>
#include <vector>

namespace yurecheck::unreal {

struct AvatarNode {
    std::string name;
    std::int32_t parent;
    Rigid local;
};

struct AvatarSkin {
    std::vector<std::array<float, 3>> points;
    std::vector<std::array<std::uint16_t, 4>> joints;
    std::vector<std::array<float, 4>> weights;
    std::vector<Triangle> triangles;
    std::vector<std::size_t> bones;
};

struct Avatar {
    std::vector<AvatarNode> nodes;
    std::map<std::string, AvatarSkin> skins;
};

[[nodiscard]] Avatar read_avatar(const std::string &glb);

}
