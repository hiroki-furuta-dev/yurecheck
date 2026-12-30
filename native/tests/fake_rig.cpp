#include "fake_rig.hpp"

#include "rot.hpp"
#include "vec.hpp"
#include "yurecheck/bone.hpp"
#include "yurecheck/coordinates.hpp"
#include "yurecheck/job.hpp"

#include <cstddef>
#include <cstdint>
#include <string>
#include <vector>

namespace yurecheck::fakes {

namespace {

constexpr double centimeters = 100.0;

Vec3 unreal(const Vec3 &meters) { return vec::scale({.x = meters.z, .y = -meters.x, .z = meters.y}, centimeters); }

}

FakeRig::FakeRig(const std::vector<JobBone> &bones, const std::vector<Vec3> &rest) {
    for (const JobBone &bone : bones) {
        parents_.push_back(bone.parent);
    }
    for (const Vec3 &point : rest) {
        locals_.push_back({.position = unreal(point), .rotation = {.x = 0.0, .y = 0.0, .z = 0.0, .w = 1.0}});
    }
}

std::size_t FakeRig::count() const { return locals_.size(); }

Rigid FakeRig::local(std::size_t bone) const { return locals_.at(bone); }

Rigid FakeRig::world(std::size_t bone) const {
    Rigid found = locals_.at(bone);
    for (std::int32_t parent = parents_.at(bone); parent >= 0;) {
        const auto index = static_cast<std::size_t>(parent);
        const Rigid &above = locals_.at(index);
        found = {
            .position = vec::add(above.position, rot::rotate(above.rotation, found.position)),
            .rotation = rot::multiply(above.rotation, found.rotation),
        };
        parent = parents_.at(index);
    }
    return found;
}

void FakeRig::place(std::size_t bone, const Rigid &local) {
    placed_.push_back(bone);
    locals_.at(bone) = local;
}

std::vector<Vec3> FakeRig::vertices(const std::string &mesh) const {
    const Vec3 mark = {
        .x = static_cast<double>(mesh.size()) * centimeters,
        .y = static_cast<double>(placed_.size()) * centimeters,
        .z = centimeters / 2.0,
    };
    return {mark, locals_.at(0).position};
}

const std::vector<std::size_t> &FakeRig::placed() const { return placed_; }

}
