#include "yurecheck/coordinates.hpp"

#include "vec.hpp"

#include <algorithm>
#include <iterator>
#include <vector>

namespace yurecheck {

namespace {

constexpr double centimeter = 0.01;

}

Basis unreal_to_canonical() {
    return {
        .from_x = {.x = 0.0, .y = 0.0, .z = centimeter},
        .from_y = {.x = -centimeter, .y = 0.0, .z = 0.0},
        .from_z = {.x = 0.0, .y = centimeter, .z = 0.0},
    };
}

Vec3 apply(const Basis &basis, const Vec3 &point) {
    return vec::add(vec::add(vec::scale(basis.from_x, point.x), vec::scale(basis.from_y, point.y)),
                    vec::scale(basis.from_z, point.z));
}

double determinant(const Basis &basis) { return vec::dot(basis.from_x, vec::cross(basis.from_y, basis.from_z)); }

std::vector<Vec3> converted(const Basis &basis, const std::vector<Vec3> &points) {
    std::vector<Vec3> found;
    found.reserve(points.size());
    std::ranges::transform(points, std::back_inserter(found),
                           [&basis](const Vec3 &point) { return apply(basis, point); });
    return found;
}

std::vector<Triangle> reoriented(const Basis &basis, const std::vector<Triangle> &triangles) {
    if (determinant(basis) >= 0.0) {
        return triangles;
    }
    std::vector<Triangle> found;
    found.reserve(triangles.size());
    std::ranges::transform(triangles, std::back_inserter(found), [](const Triangle &triangle) {
        return Triangle{std::get<0>(triangle), std::get<2>(triangle), std::get<1>(triangle)};
    });
    return found;
}

double signed_volume(const std::vector<Vec3> &points, const std::vector<Triangle> &triangles) {
    double total = 0.0;
    for (const Triangle &triangle : triangles) {
        total += vec::dot(points.at(std::get<0>(triangle)),
                          vec::cross(points.at(std::get<1>(triangle)), points.at(std::get<2>(triangle))));
    }
    return total / 6.0;
}

}
