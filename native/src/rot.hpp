#pragma once

#include "vec.hpp"
#include "yurecheck/bone.hpp"
#include "yurecheck/coordinates.hpp"

#include <cmath>

namespace yurecheck::rot {

constexpr double opposite = 1e-12;
constexpr Vec3 axis_x = {.x = 1.0, .y = 0.0, .z = 0.0};
constexpr Vec3 axis_y = {.x = 0.0, .y = 1.0, .z = 0.0};
constexpr Vec3 axis_z = {.x = 0.0, .y = 0.0, .z = 1.0};

[[nodiscard]] inline Quat multiply(const Quat &first, const Quat &second) {
    return {
        .x = (((first.w * second.x) + (first.x * second.w)) + (first.y * second.z)) - (first.z * second.y),
        .y = (((first.w * second.y) - (first.x * second.z)) + (first.y * second.w)) + (first.z * second.x),
        .z = (((first.w * second.z) + (first.x * second.y)) - (first.y * second.x)) + (first.z * second.w),
        .w = (((first.w * second.w) - (first.x * second.x)) - (first.y * second.y)) - (first.z * second.z),
    };
}

[[nodiscard]] inline Quat conjugate(const Quat &value) {
    return {.x = -value.x, .y = -value.y, .z = -value.z, .w = value.w};
}

[[nodiscard]] inline Vec3 rotate(const Quat &turn, const Vec3 &value) {
    const Vec3 axis = {.x = turn.x, .y = turn.y, .z = turn.z};
    const Vec3 twice = vec::scale(vec::cross(axis, value), 2.0);
    return vec::add(vec::add(value, vec::scale(twice, turn.w)), vec::cross(axis, twice));
}

[[nodiscard]] inline Quat normalized(const Quat &value) {
    const double size =
        std::sqrt((((value.x * value.x) + (value.y * value.y)) + (value.z * value.z)) + (value.w * value.w));
    return {.x = value.x / size, .y = value.y / size, .z = value.z / size, .w = value.w / size};
}

[[nodiscard]] inline Vec3 unit(const Vec3 &value, const Vec3 &fallback) {
    const double size = vec::length(value);
    return size == 0.0 ? fallback : vec::over(value, size);
}

[[nodiscard]] inline Vec3 least(const Vec3 &value) {
    const double x = std::abs(value.x);
    const double y = std::abs(value.y);
    const double z = std::abs(value.z);
    if (x <= y && x <= z) {
        return axis_x;
    }
    return y <= z ? axis_y : axis_z;
}

[[nodiscard]] inline Quat from_to(const Vec3 &start, const Vec3 &end) {
    const double real = 1.0 + vec::dot(start, end);
    if (real < opposite) {
        const Vec3 axis = unit(vec::cross(start, least(start)), axis_x);
        return {.x = axis.x, .y = axis.y, .z = axis.z, .w = 0.0};
    }
    const Vec3 axis = vec::cross(start, end);
    return normalized({.x = axis.x, .y = axis.y, .z = axis.z, .w = real});
}

}
