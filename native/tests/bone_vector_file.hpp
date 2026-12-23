#pragma once

#include "yurecheck/bone.hpp"
#include "yurecheck/coordinates.hpp"

#include <filesystem>
#include <istream>
#include <vector>

namespace yurecheck::vectors {

struct BoneStep {
    BoneFrame frame;
    Pose expect;
    std::vector<Vec3> expect_tail;
};

struct BoneVector {
    std::vector<Joint> chain;
    Tails tails;
    double dt;
    std::vector<BoneStep> steps;
};

[[nodiscard]] BoneVector read_bone(std::istream &file);
[[nodiscard]] BoneVector read_bone(const std::filesystem::path &path);

}
