#pragma once

#include "yurecheck/coordinates.hpp"

#include <vector>

namespace yurecheck {

struct Quat {
    double x;
    double y;
    double z;
    double w;
    friend bool operator==(const Quat &, const Quat &) = default;
};

struct Rigid {
    Vec3 position;
    Quat rotation;
};

struct Joint {
    Vec3 translation;
    Quat rotation;
    double hit_radius;
    double stiffness;
    double gravity_power;
    Vec3 gravity_dir;
    double drag_force;
};

struct Capsule {
    Vec3 head;
    Vec3 tail;
    double radius;
};

struct Tails {
    std::vector<Vec3> previous;
    std::vector<Vec3> current;
};

struct Pose {
    std::vector<Quat> rotations;
    std::vector<Vec3> positions;
};

struct BoneFrame {
    Rigid driver{};
    Rigid center{};
    std::vector<Capsule> colliders;
};

struct BoneResult {
    Tails tails;
    Pose pose;
};

[[nodiscard]] Pose rest_pose(const std::vector<Joint> &chain, const Rigid &driver);
[[nodiscard]] Tails start(const std::vector<Joint> &chain, const BoneFrame &frame);
[[nodiscard]] BoneResult step(const std::vector<Joint> &chain, const Tails &tails, const BoneFrame &frame, double dt);

}
