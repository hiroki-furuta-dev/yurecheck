#include "cloth_rig.hpp"

#include "vec.hpp"
#include "yurecheck/bone.hpp"
#include "yurecheck/coordinates.hpp"
#include "yurecheck/job.hpp"
#include "yurecheck/rig.hpp"

#include <cstddef>
#include <string>
#include <utility>
#include <vector>

namespace yurecheck::fakes {

namespace {

constexpr double LIFT_CM = 100.0 / 16384.0;

std::vector<Vec3> patch(double lift) {
    return {
        {.x = 12.5, .y = -12.5, .z = 25.0 + lift},
        {.x = 12.5, .y = -37.5, .z = 25.0 + lift},
        {.x = 25.0, .y = -37.5, .z = 50.0 + lift},
        {.x = 25.0, .y = -12.5, .z = 50.0 + lift},
    };
}

}

ClothedRig::ClothedRig(const std::vector<JobBone> &bones, const std::vector<Vec3> &rest, Wardrobe wardrobe)
    : bones_(bones, rest), wardrobe_(std::move(wardrobe)) {}

std::size_t ClothedRig::count() const { return bones_.count(); }

Rigid ClothedRig::local(std::size_t bone) const { return bones_.local(bone); }

Rigid ClothedRig::world(std::size_t bone) const { return bones_.world(bone); }

void ClothedRig::place(std::size_t bone, const Rigid &local) { bones_.place(bone, local); }

std::vector<Vec3> ClothedRig::vertices(const std::string &mesh) const { return bones_.vertices(mesh); }

const ClothSource *ClothedRig::cloth() const { return this; }

std::vector<std::string> ClothedRig::solver_meshes() const { return wardrobe_.solver; }

std::vector<std::string> ClothedRig::render_meshes() const { return wardrobe_.render; }

std::vector<Vec3> ClothedRig::solver_vertices(const std::string &mesh) const {
    std::vector<Vec3> found = mesh == "yrcf" ? patch(0.0) : std::vector<Vec3>{};
    if (!placed().empty()) {
        found.resize(found.size() - wardrobe_.shed);
    }
    return carried(found);
}

std::vector<Vec3> ClothedRig::render_vertices(const std::string &mesh) const {
    if (mesh == "yrcf") {
        return carried(patch(LIFT_CM));
    }
    return carried({{.x = 6.25, .y = 75.0, .z = 12.5}, {.x = -12.5, .y = -6.25, .z = -25.0}});
}

const std::vector<std::size_t> &ClothedRig::placed() const { return bones_.placed(); }

std::vector<Vec3> ClothedRig::carried(const std::vector<Vec3> &offsets) const {
    const Vec3 root = world(0).position;
    std::vector<Vec3> found;
    found.reserve(offsets.size());
    for (const Vec3 &offset : offsets) {
        found.push_back(vec::add(root, offset));
    }
    return found;
}

}
