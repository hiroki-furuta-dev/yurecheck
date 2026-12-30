#include "yurecheck/pose.hpp"

#include "yurecheck/bone.hpp"
#include "yurecheck/coordinates.hpp"

#include <cmath>
#include <stdexcept>

namespace yurecheck {

namespace {

constexpr double meter = 100.0;

Basis canonical_to_unreal() {
    return {
        .from_x = {.x = 0.0, .y = -meter, .z = 0.0},
        .from_y = {.x = 0.0, .y = 0.0, .z = meter},
        .from_z = {.x = meter, .y = 0.0, .z = 0.0},
    };
}

double opposed(double value) { return 0.0 - value; }

}

Rigid from_unreal(const Rigid &pose) {
    const Quat &turn = pose.rotation;
    return {
        .position = apply(unreal_to_canonical(), pose.position),
        .rotation = {.x = turn.y, .y = opposed(turn.z), .z = opposed(turn.x), .w = turn.w},
    };
}

Rigid to_unreal(const Rigid &pose) {
    const Quat &turn = pose.rotation;
    return {
        .position = apply(canonical_to_unreal(), pose.position),
        .rotation = {.x = opposed(turn.z), .y = turn.x, .z = opposed(turn.y), .w = turn.w},
    };
}

Affine affine(const Rigid &pose) {
    const auto &[x, y, z, w] = pose.rotation;
    const double size = (x * x) + (y * y) + (z * z) + (w * w);
    if (!std::isfinite(size) || size <= 0.0) {
        throw std::invalid_argument("回転の四元数の大きさが 0 か、有限でない。直し方: 長さのある四元数を渡す");
    }
    const double s = 2.0 / size;
    return {
        1.0 - (s * ((y * y) + (z * z))), s * ((x * y) - (w * z)),
        s * ((x * z) + (w * y)),         pose.position.x,
        s * ((x * y) + (w * z)),         1.0 - (s * ((x * x) + (z * z))),
        s * ((y * z) - (w * x)),         pose.position.y,
        s * ((x * z) - (w * y)),         s * ((y * z) + (w * x)),
        1.0 - (s * ((x * x) + (y * y))), pose.position.z,
    };
}

}
