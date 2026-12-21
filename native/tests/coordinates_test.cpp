#include "yurecheck/coordinates.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <span>
#include <string_view>
#include <utility>
#include <vector>

namespace {

using yurecheck::Basis;
using yurecheck::Triangle;
using yurecheck::Vec3;

constexpr double tolerance = 1e-12;
constexpr double sixth = 1.0 / 6.0;
constexpr Basis quarter_turn = {
    .from_x = {.x = 0.0, .y = 1.0, .z = 0.0},
    .from_y = {.x = -1.0, .y = 0.0, .z = 0.0},
    .from_z = {.x = 0.0, .y = 0.0, .z = 1.0},
};

std::vector<Vec3> unit_corner() {
    return {
        {.x = 0.0, .y = 0.0, .z = 0.0},
        {.x = 1.0, .y = 0.0, .z = 0.0},
        {.x = 0.0, .y = 1.0, .z = 0.0},
        {.x = 0.0, .y = 0.0, .z = 1.0},
    };
}

std::vector<Vec3> unreal_corner() {
    return {
        {.x = 0.0, .y = 0.0, .z = 0.0},
        {.x = 0.0, .y = -100.0, .z = 0.0},
        {.x = 0.0, .y = 0.0, .z = 100.0},
        {.x = 100.0, .y = 0.0, .z = 0.0},
    };
}

std::vector<Triangle> canonical_winding() { return {{0, 2, 1}, {0, 1, 3}, {0, 3, 2}, {1, 2, 3}}; }

std::vector<Triangle> unreal_winding() { return {{0, 1, 2}, {0, 3, 1}, {0, 2, 3}, {1, 3, 2}}; }

double error(const Vec3 &found, const Vec3 &expected) {
    return std::max({std::abs(found.x - expected.x), std::abs(found.y - expected.y), std::abs(found.z - expected.z)});
}

bool unreal_markers() {
    const Basis basis = yurecheck::unreal_to_canonical();
    const double root =
        error(yurecheck::apply(basis, {.x = 0.0, .y = 0.0, .z = 100.0}), {.x = 0.0, .y = 1.0, .z = 0.0});
    const double left =
        error(yurecheck::apply(basis, {.x = 0.0, .y = -20.0, .z = 100.0}), {.x = 0.2, .y = 1.0, .z = 0.0});
    const double up = error(yurecheck::apply(basis, {.x = 0.0, .y = 0.0, .z = 130.0}), {.x = 0.0, .y = 1.3, .z = 0.0});
    const double front =
        error(yurecheck::apply(basis, {.x = 10.0, .y = 0.0, .z = 100.0}), {.x = 0.0, .y = 1.0, .z = 0.1});
    return std::max({root, left, up, front}) <= tolerance;
}

bool unreal_is_mirror() { return std::abs(yurecheck::determinant(yurecheck::unreal_to_canonical()) + 1e-6) <= 1e-18; }

bool mirror_reverses_winding() {
    const Basis basis = yurecheck::unreal_to_canonical();
    const std::vector<Vec3> points = yurecheck::converted(basis, unreal_corner());
    const std::vector<Triangle> triangles = yurecheck::reoriented(basis, unreal_winding());
    const bool positive = std::abs(yurecheck::signed_volume(points, triangles) - sixth) <= tolerance;
    return positive && points == unit_corner() && triangles == canonical_winding();
}

bool mirror_without_reversal() {
    const std::vector<Vec3> points = yurecheck::converted(yurecheck::unreal_to_canonical(), unreal_corner());
    return std::abs(yurecheck::signed_volume(points, unreal_winding()) + sixth) <= tolerance;
}

bool rotation_keeps_winding() {
    const std::vector<Vec3> points = yurecheck::converted(quarter_turn, unit_corner());
    const std::vector<Vec3> turned = {
        {.x = 0.0, .y = 0.0, .z = 0.0},
        {.x = 0.0, .y = 1.0, .z = 0.0},
        {.x = -1.0, .y = 0.0, .z = 0.0},
        {.x = 0.0, .y = 0.0, .z = 1.0},
    };
    const bool positive = std::abs(yurecheck::signed_volume(points, canonical_winding()) - sixth) <= tolerance;
    const bool kept = yurecheck::reoriented(quarter_turn, canonical_winding()) == canonical_winding();
    return positive && kept && points == turned && yurecheck::determinant(quarter_turn) == 1.0;
}

using Case = std::pair<std::string_view, bool (*)()>;

constexpr std::array<Case, 5> cases = {
    Case{"unreal_markers", unreal_markers},
    Case{"unreal_is_mirror", unreal_is_mirror},
    Case{"mirror_reverses_winding", mirror_reverses_winding},
    Case{"mirror_without_reversal", mirror_without_reversal},
    Case{"rotation_keeps_winding", rotation_keeps_winding},
};

bool passes(std::string_view name) {
    const auto *const found = std::ranges::find(cases, name, &Case::first);
    return found != cases.end() && found->second();
}

}

int main(int argc, char **argv) {
    const std::span<char *> arguments(argv, static_cast<std::size_t>(argc));
    if (arguments.size() != 2) {
        return 1;
    }
    const std::string_view name = arguments.back();
    if (name == "unknown_case_fails") {
        return passes("no_such_case") ? 1 : 0;
    }
    return passes(name) ? 0 : 1;
}
