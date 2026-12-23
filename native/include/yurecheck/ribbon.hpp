#pragma once

#include "yurecheck/coordinates.hpp"

#include <cstdint>
#include <vector>

namespace yurecheck {

struct Distance {
    std::uint32_t first;
    std::uint32_t second;
    double rest;
    double compliance;
};

struct Sphere {
    Vec3 center;
    double radius;
};

struct Pin {
    std::uint32_t index;
    Vec3 position;
};

struct Ribbon {
    std::vector<double> inverse_mass;
    std::vector<Distance> constraints;
    Vec3 gravity{};
    std::uint32_t iterations{};
};

struct RibbonState {
    std::vector<Vec3> positions;
    std::vector<Vec3> velocities;
};

struct Surroundings {
    std::vector<Pin> pins;
    std::vector<Sphere> spheres;
};

[[nodiscard]] RibbonState at_rest(const std::vector<Vec3> &positions);
[[nodiscard]] Vec3 pushed(const Vec3 &point, const Sphere &sphere);
[[nodiscard]] RibbonState step(const Ribbon &cloth, const RibbonState &state, const Surroundings &around, double dt);

}
