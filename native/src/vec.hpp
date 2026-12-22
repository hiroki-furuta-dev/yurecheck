#pragma once

#include "yurecheck/coordinates.hpp"

#include <cmath>

namespace yurecheck::vec {

[[nodiscard]] inline Vec3 add(const Vec3 &first, const Vec3 &second) {
    return {.x = first.x + second.x, .y = first.y + second.y, .z = first.z + second.z};
}

[[nodiscard]] inline Vec3 sub(const Vec3 &first, const Vec3 &second) {
    return {.x = first.x - second.x, .y = first.y - second.y, .z = first.z - second.z};
}

[[nodiscard]] inline Vec3 scale(const Vec3 &value, double factor) {
    return {.x = value.x * factor, .y = value.y * factor, .z = value.z * factor};
}

[[nodiscard]] inline Vec3 over(const Vec3 &value, double divisor) {
    return {.x = value.x / divisor, .y = value.y / divisor, .z = value.z / divisor};
}

[[nodiscard]] inline double dot(const Vec3 &first, const Vec3 &second) {
    return ((first.x * second.x) + (first.y * second.y)) + (first.z * second.z);
}

[[nodiscard]] inline double length(const Vec3 &value) { return std::sqrt(dot(value, value)); }

[[nodiscard]] inline Vec3 cross(const Vec3 &first, const Vec3 &second) {
    return {
        .x = (first.y * second.z) - (first.z * second.y),
        .y = (first.z * second.x) - (first.x * second.z),
        .z = (first.x * second.y) - (first.y * second.x),
    };
}

}
