#pragma once

#include <array>
#include <cstdint>
#include <vector>

namespace yurecheck {

struct Vec3 {
    double x;
    double y;
    double z;
    friend bool operator==(const Vec3 &, const Vec3 &) = default;
};

using Triangle = std::array<std::uint32_t, 3>;

struct Basis {
    Vec3 from_x;
    Vec3 from_y;
    Vec3 from_z;
};

[[nodiscard]] Basis unreal_to_canonical();
[[nodiscard]] Vec3 apply(const Basis &basis, const Vec3 &point);
[[nodiscard]] double determinant(const Basis &basis);
[[nodiscard]] std::vector<Vec3> converted(const Basis &basis, const std::vector<Vec3> &points);
[[nodiscard]] std::vector<Triangle> reoriented(const Basis &basis, const std::vector<Triangle> &triangles);
[[nodiscard]] double signed_volume(const std::vector<Vec3> &points, const std::vector<Triangle> &triangles);

}
