#pragma once

#include "yurecheck/coordinates.hpp"
#include "yurecheck/ribbon.hpp"

#include <filesystem>
#include <istream>
#include <vector>

namespace yurecheck::vectors {

struct Frame {
    std::vector<Pin> pins;
    std::vector<Vec3> expect;
};

struct RibbonVector {
    Ribbon cloth;
    double dt;
    std::vector<Sphere> spheres;
    std::vector<Vec3> start;
    std::vector<Frame> frames;
};

[[nodiscard]] RibbonVector read_ribbon(std::istream &file);
[[nodiscard]] RibbonVector read_ribbon(const std::filesystem::path &path);

}
