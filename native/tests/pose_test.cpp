#include "rot.hpp"
#include "vec.hpp"
#include "yurecheck/bone.hpp"
#include "yurecheck/coordinates.hpp"
#include "yurecheck/pose.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <limits>
#include <span>
#include <stdexcept>
#include <string_view>
#include <utility>

namespace {

using yurecheck::Quat;
using yurecheck::Rigid;
using yurecheck::Vec3;

constexpr double tolerance = 1e-12;
constexpr double half = 0.70710678118654752;
constexpr Vec3 origin = {.x = 0.0, .y = 0.0, .z = 0.0};
constexpr Quat still = {.x = 0.0, .y = 0.0, .z = 0.0, .w = 1.0};
constexpr Quat tilted = {.x = 0.1, .y = -0.5, .z = 0.7, .w = 0.5};

bool near(const Vec3 &found, const Vec3 &expected) {
    return yurecheck::vec::length(yurecheck::vec::sub(found, expected)) <= tolerance;
}

bool known_turns() {
    const Rigid yaw = {
        .position = {.x = 10.0, .y = -20.0, .z = 130.0},
        .rotation = {.x = 0.0, .y = 0.0, .z = half, .w = half},
    };
    const Rigid found = yurecheck::from_unreal(yaw);
    const Vec3 front = yurecheck::rot::rotate(found.rotation, yurecheck::rot::axis_z);
    const Vec3 up = yurecheck::rot::rotate(found.rotation, yurecheck::rot::axis_y);
    return near(found.position, {.x = 0.2, .y = 1.3, .z = 0.1}) && near(front, {.x = -1.0, .y = 0.0, .z = 0.0}) &&
           near(up, {.x = 0.0, .y = 1.0, .z = 0.0});
}

bool turning_commutes() {
    const Vec3 point = {.x = 30.0, .y = -70.0, .z = 110.0};
    const Vec3 moved = yurecheck::rot::rotate(tilted, point);
    const Rigid turned = yurecheck::from_unreal({.position = moved, .rotation = tilted});
    const Rigid plain = yurecheck::from_unreal({.position = point, .rotation = still});
    return near(yurecheck::rot::rotate(turned.rotation, plain.position), turned.position);
}

bool round_trip() {
    const Rigid pose = {.position = {.x = 0.3, .y = 1.1, .z = -0.7}, .rotation = tilted};
    const Rigid unreal = yurecheck::to_unreal(pose);
    const Rigid back = yurecheck::from_unreal(unreal);
    const Quat zero = yurecheck::from_unreal({.position = origin, .rotation = still}).rotation;
    return near(unreal.position, {.x = -70.0, .y = -30.0, .z = 110.0}) && near(back.position, pose.position) &&
           back.rotation == tilted && zero == still && !std::signbit(zero.y) && !std::signbit(zero.z);
}

bool affine_rows() {
    const yurecheck::Affine rows =
        yurecheck::affine({.position = {.x = 7.0, .y = 8.0, .z = 9.0}, .rotation = {.x = 2, .y = 4, .z = 6, .w = 10}});
    const Quat unit = yurecheck::rot::normalized({.x = 2, .y = 4, .z = 6, .w = 10});
    const Vec3 x = yurecheck::rot::rotate(unit, yurecheck::rot::axis_x);
    const Vec3 y = yurecheck::rot::rotate(unit, yurecheck::rot::axis_y);
    const Vec3 z = yurecheck::rot::rotate(unit, yurecheck::rot::axis_z);
    const yurecheck::Affine expected = {x.x, y.x, z.x, 7.0, x.y, y.y, z.y, 8.0, x.z, y.z, z.z, 9.0};
    return std::ranges::equal(rows, expected,
                              [](double found, double wanted) { return std::abs(found - wanted) <= tolerance; });
}

bool refuses(const Quat &turn) {
    try {
        static_cast<void>(yurecheck::affine({.position = origin, .rotation = turn}));
    } catch (const std::invalid_argument &) {
        return true;
    }
    return false;
}

bool refuses_no_turn() {
    return refuses({.x = 0.0, .y = 0.0, .z = 0.0, .w = 0.0}) &&
           refuses({.x = 0.0, .y = std::numeric_limits<double>::infinity(), .z = 0.0, .w = 1.0}) &&
           refuses({.x = std::numeric_limits<double>::quiet_NaN(), .y = 0.0, .z = 0.0, .w = 1.0}) && !refuses(tilted);
}

using Case = std::pair<std::string_view, bool (*)()>;

constexpr std::array<Case, 5> cases = {
    Case{"known_turns", known_turns}, Case{"turning_commutes", turning_commutes}, Case{"round_trip", round_trip},
    Case{"affine_rows", affine_rows}, Case{"refuses_no_turn", refuses_no_turn},
};

}

int main(int argc, char **argv) {
    const std::span<char *> arguments(argv, static_cast<std::size_t>(argc));
    const std::string_view name = arguments.back();
    const bool passed =
        std::ranges::any_of(cases, [name](const Case &entry) { return entry.first == name && entry.second(); });
    return passed ? 0 : 1;
}
