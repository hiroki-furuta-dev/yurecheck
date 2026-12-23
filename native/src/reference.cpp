#include "yurecheck/reference.hpp"

#include "yurecheck/bone.hpp"
#include "yurecheck/coordinates.hpp"
#include "yurecheck/ribbon.hpp"

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <exception>
#include <iterator>
#include <memory>
#include <span>
#include <stdexcept>
#include <utility>
#include <vector>

struct yrc_bone {
    std::vector<yurecheck::Joint> chain;
    yurecheck::Tails tails;
    yurecheck::Pose pose;
};

struct yrc_ribbon {
    yurecheck::Ribbon cloth;
    yurecheck::RibbonState state;
};

namespace {

using yurecheck::Vec3;

Vec3 vec(const yrc_vec3 &value) { return {.x = value.x, .y = value.y, .z = value.z}; }

yrc_vec3 vec(const Vec3 &value) { return {.x = value.x, .y = value.y, .z = value.z}; }

yurecheck::Quat quat(const yrc_quat &value) { return {.x = value.x, .y = value.y, .z = value.z, .w = value.w}; }

yrc_quat quat(const yurecheck::Quat &value) { return {.x = value.x, .y = value.y, .z = value.z, .w = value.w}; }

yurecheck::Rigid rigid(const yrc_rigid &value) {
    return {.position = vec(value.position), .rotation = quat(value.rotation)};
}

yurecheck::Joint joint(const yrc_joint &value) {
    return {
        .translation = vec(value.translation),
        .rotation = quat(value.rotation),
        .hit_radius = value.hit_radius,
        .stiffness = value.stiffness,
        .gravity_power = value.gravity_power,
        .gravity_dir = vec(value.gravity_dir),
        .drag_force = value.drag_force,
    };
}

template <typename Item> std::span<const Item> items(const Item *first, std::uint32_t count) {
    if (first == nullptr && count != 0) {
        throw std::invalid_argument("個数が 0 でないのに、配列が渡されていない");
    }
    return {first, count};
}

template <typename Item> std::span<Item> room(Item *first, std::uint32_t count, std::size_t needed) {
    if (first == nullptr || count != needed) {
        throw std::invalid_argument("書き込み先の配列が無いか、個数が合わない");
    }
    return {first, count};
}

template <typename Item> Item &required(Item *found) {
    if (found == nullptr) {
        throw std::invalid_argument("必要な引数が渡されていない");
    }
    return *found;
}

std::vector<Vec3> points(std::span<const yrc_vec3> found) {
    std::vector<Vec3> converted;
    converted.reserve(found.size());
    std::ranges::transform(found, std::back_inserter(converted), [](const yrc_vec3 &value) { return vec(value); });
    return converted;
}

template <typename Body> std::int32_t guarded(Body body) noexcept {
    try {
        body();
        return YRC_OK;
    } catch (const std::invalid_argument &) {
        return YRC_INVALID_ARGUMENT;
    } catch (const std::out_of_range &) {
        return YRC_INVALID_ARGUMENT;
    } catch (const std::exception &) {
        return YRC_INTERNAL_ERROR;
    }
}

bool same_shape(const yurecheck::Joint &first, const yurecheck::Joint &second) {
    return first.translation == second.translation && first.rotation == second.rotation;
}

}

std::uint32_t yrc_abi_major() { return YRC_ABI_MAJOR; }

std::int32_t yrc_bone_create(std::uint32_t abi_major, const yrc_joint *joints, std::uint32_t joint_count,
                             yrc_bone **out) {
    if (abi_major != YRC_ABI_MAJOR) {
        return YRC_ABI_MISMATCH;
    }
    return guarded([&] {
        yrc_bone *&target = required(out);
        const std::span<const yrc_joint> given = items(joints, joint_count);
        if (given.empty()) {
            throw std::invalid_argument("関節が無い");
        }
        auto made = std::make_unique<yrc_bone>();
        std::ranges::transform(given, std::back_inserter(made->chain),
                               [](const yrc_joint &value) { return joint(value); });
        const yurecheck::Rigid world = {
            .position = {.x = 0.0, .y = 0.0, .z = 0.0},
            .rotation = {.x = 0.0, .y = 0.0, .z = 0.0, .w = 1.0},
        };
        made->tails = yurecheck::start(made->chain, {.driver = world, .center = world, .colliders = {}});
        made->pose = yurecheck::rest_pose(made->chain, world);
        target = made.release();
    });
}

std::int32_t yrc_bone_reset(yrc_bone *bone, const yrc_frame *frame) {
    return guarded([&] {
        yrc_bone &found = required(bone);
        const yrc_frame &given = required(frame);
        const yurecheck::Rigid from = rigid(given.driver);
        yurecheck::Tails tails =
            yurecheck::start(found.chain, {.driver = from, .center = rigid(given.center), .colliders = {}});
        found.pose = yurecheck::rest_pose(found.chain, from);
        found.tails = std::move(tails);
    });
}

std::int32_t yrc_bone_restore(yrc_bone *bone, const yrc_vec3 *previous, const yrc_vec3 *current,
                              std::uint32_t tail_count) {
    return guarded([&] {
        yrc_bone &found = required(bone);
        if (tail_count != found.chain.size() - 1) {
            throw std::invalid_argument("先端の数が合わない");
        }
        yurecheck::Tails tails = {
            .previous = points(items(previous, tail_count)),
            .current = points(items(current, tail_count)),
        };
        found.tails = std::move(tails);
    });
}

std::int32_t yrc_bone_set_joint(yrc_bone *bone, std::uint32_t index, const yrc_joint *joint_value) {
    return guarded([&] {
        yrc_bone &found = required(bone);
        const yurecheck::Joint wanted = joint(required(joint_value));
        if (!same_shape(found.chain.at(index), wanted)) {
            throw std::invalid_argument("つまみで、関節の rest の並進と回転は変えられない");
        }
        found.chain.at(index) = wanted;
    });
}

std::int32_t yrc_bone_step(yrc_bone *bone, const yrc_frame *frame, double dt, const yrc_capsule *colliders,
                           std::uint32_t collider_count) {
    return guarded([&] {
        yrc_bone &found = required(bone);
        const yrc_frame &given = required(frame);
        yurecheck::BoneFrame around = {.driver = rigid(given.driver), .center = rigid(given.center), .colliders = {}};
        std::ranges::transform(items(colliders, collider_count), std::back_inserter(around.colliders),
                               [](const yrc_capsule &value) {
                                   return yurecheck::Capsule{
                                       .head = vec(value.head),
                                       .tail = vec(value.tail),
                                       .radius = value.radius,
                                   };
                               });
        yurecheck::BoneResult moved = yurecheck::step(found.chain, found.tails, around, dt);
        found.tails = std::move(moved.tails);
        found.pose = std::move(moved.pose);
    });
}

std::int32_t yrc_bone_read(const yrc_bone *bone, yrc_quat *rotations, yrc_vec3 *positions, std::uint32_t joint_count,
                           yrc_vec3 *tails, std::uint32_t tail_count) {
    return guarded([&] {
        const yrc_bone &found = required(bone);
        const std::span<yrc_quat> turns = room(rotations, joint_count, found.chain.size());
        const std::span<yrc_vec3> places = room(positions, joint_count, found.chain.size());
        const std::span<yrc_vec3> ends = room(tails, tail_count, found.chain.size() - 1);
        std::ranges::transform(found.pose.rotations, turns.begin(),
                               [](const yurecheck::Quat &value) { return quat(value); });
        std::ranges::transform(found.pose.positions, places.begin(), [](const Vec3 &value) { return vec(value); });
        std::ranges::transform(found.tails.current, ends.begin(), [](const Vec3 &value) { return vec(value); });
    });
}

void yrc_bone_destroy(yrc_bone *bone) { const std::unique_ptr<yrc_bone> owned(bone); }

std::int32_t yrc_ribbon_create(std::uint32_t abi_major, const double *inverse_mass, std::uint32_t particle_count,
                               const yrc_distance *constraints, std::uint32_t constraint_count, const yrc_vec3 *gravity,
                               std::uint32_t iterations, yrc_ribbon **out) {
    if (abi_major != YRC_ABI_MAJOR) {
        return YRC_ABI_MISMATCH;
    }
    return guarded([&] {
        yrc_ribbon *&target = required(out);
        const std::span<const double> weights = items(inverse_mass, particle_count);
        auto made = std::make_unique<yrc_ribbon>();
        made->cloth.inverse_mass.assign(weights.begin(), weights.end());
        made->cloth.gravity = vec(required(gravity));
        made->cloth.iterations = iterations;
        for (const yrc_distance &value : items(constraints, constraint_count)) {
            if (value.first >= particle_count || value.second >= particle_count) {
                throw std::invalid_argument("拘束が、無い頂点を指している");
            }
            made->cloth.constraints.push_back(
                {.first = value.first, .second = value.second, .rest = value.rest, .compliance = value.compliance});
        }
        made->state = yurecheck::at_rest(std::vector<Vec3>(particle_count, Vec3{.x = 0.0, .y = 0.0, .z = 0.0}));
        target = made.release();
    });
}

std::int32_t yrc_ribbon_reset(yrc_ribbon *ribbon, const yrc_vec3 *positions, std::uint32_t particle_count) {
    return guarded([&] {
        yrc_ribbon &found = required(ribbon);
        if (particle_count != found.cloth.inverse_mass.size()) {
            throw std::invalid_argument("頂点の数が合わない");
        }
        found.state = yurecheck::at_rest(points(items(positions, particle_count)));
    });
}

std::int32_t yrc_ribbon_step(yrc_ribbon *ribbon, double dt, const yrc_pin *pins, std::uint32_t pin_count,
                             const yrc_sphere *spheres, std::uint32_t sphere_count) {
    return guarded([&] {
        yrc_ribbon &found = required(ribbon);
        yurecheck::Surroundings around;
        std::ranges::transform(items(pins, pin_count), std::back_inserter(around.pins), [](const yrc_pin &value) {
            return yurecheck::Pin{.index = value.index, .position = vec(value.position)};
        });
        std::ranges::transform(items(spheres, sphere_count), std::back_inserter(around.spheres),
                               [](const yrc_sphere &value) {
                                   return yurecheck::Sphere{.center = vec(value.center), .radius = value.radius};
                               });
        found.state = yurecheck::step(found.cloth, found.state, around, dt);
    });
}

std::int32_t yrc_ribbon_read(const yrc_ribbon *ribbon, yrc_vec3 *positions, std::uint32_t particle_count) {
    return guarded([&] {
        const yrc_ribbon &found = required(ribbon);
        const std::span<yrc_vec3> places = room(positions, particle_count, found.state.positions.size());
        std::ranges::transform(found.state.positions, places.begin(), [](const Vec3 &value) { return vec(value); });
    });
}

void yrc_ribbon_destroy(yrc_ribbon *ribbon) { const std::unique_ptr<yrc_ribbon> owned(ribbon); }
