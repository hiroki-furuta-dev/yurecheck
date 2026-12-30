#include "bone_vector_file.hpp"
#include "vector_file.hpp"
#include "yurecheck/bone.hpp"
#include "yurecheck/coordinates.hpp"
#include "yurecheck/reference.hpp"
#include "yurecheck/ribbon.hpp"

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <filesystem>
#include <iterator>
#include <limits>
#include <memory>
#include <optional>
#include <span>
#include <string_view>
#include <utility>
#include <vector>

namespace {

using yurecheck::Vec3;
using yurecheck::vectors::BoneStep;
using yurecheck::vectors::BoneVector;
using yurecheck::vectors::RibbonVector;

struct BoneDeleter {
    void operator()(yrc_bone *bone) const { yrc_bone_destroy(bone); }
};

struct RibbonDeleter {
    void operator()(yrc_ribbon *ribbon) const { yrc_ribbon_destroy(ribbon); }
};

using BoneHandle = std::unique_ptr<yrc_bone, BoneDeleter>;
using RibbonHandle = std::unique_ptr<yrc_ribbon, RibbonDeleter>;

template <typename Item> std::uint32_t count(const std::vector<Item> &items) {
    return static_cast<std::uint32_t>(items.size());
}

yrc_vec3 plain(const Vec3 &value) { return {.x = value.x, .y = value.y, .z = value.z}; }

yrc_quat plain(const yurecheck::Quat &value) { return {.x = value.x, .y = value.y, .z = value.z, .w = value.w}; }

yrc_rigid plain(const yurecheck::Rigid &value) {
    return {.position = plain(value.position), .rotation = plain(value.rotation)};
}

yrc_joint plain(const yurecheck::Joint &value) {
    return {
        .translation = plain(value.translation),
        .rotation = plain(value.rotation),
        .hit_radius = value.hit_radius,
        .stiffness = value.stiffness,
        .gravity_power = value.gravity_power,
        .gravity_dir = plain(value.gravity_dir),
        .drag_force = value.drag_force,
    };
}

std::vector<yrc_vec3> plain(const std::vector<Vec3> &values) {
    std::vector<yrc_vec3> found;
    std::ranges::transform(values, std::back_inserter(found), [](const Vec3 &value) { return plain(value); });
    return found;
}

std::vector<yrc_joint> plain(const std::vector<yurecheck::Joint> &values) {
    std::vector<yrc_joint> found;
    std::ranges::transform(values, std::back_inserter(found),
                           [](const yurecheck::Joint &value) { return plain(value); });
    return found;
}

bool same(const std::vector<yrc_vec3> &found, const std::vector<Vec3> &wanted) {
    return std::ranges::equal(found, wanted, [](const yrc_vec3 &one, const Vec3 &other) {
        return one.x == other.x && one.y == other.y && one.z == other.z;
    });
}

bool same(const std::vector<yrc_quat> &found, const std::vector<yurecheck::Quat> &wanted) {
    return std::ranges::equal(found, wanted, [](const yrc_quat &one, const yurecheck::Quat &other) {
        return one.x == other.x && one.y == other.y && one.z == other.z && one.w == other.w;
    });
}

BoneHandle made(const BoneVector &golden) {
    const std::vector<yrc_joint> joints = plain(golden.chain);
    yrc_bone *raw = nullptr;
    if (yrc_bone_create(YRC_ABI_MAJOR, joints.data(), count(joints), &raw) != YRC_OK) {
        return nullptr;
    }
    BoneHandle bone(raw);
    const std::vector<yrc_vec3> previous = plain(golden.tails.previous);
    const std::vector<yrc_vec3> current = plain(golden.tails.current);
    if (yrc_bone_restore(bone.get(), previous.data(), current.data(), count(current)) != YRC_OK) {
        return nullptr;
    }
    return bone;
}

std::int32_t advance(yrc_bone *bone, const BoneStep &wanted, double dt) {
    const yrc_frame frame = {.driver = plain(wanted.frame.driver), .center = plain(wanted.frame.center)};
    std::vector<yrc_capsule> colliders;
    std::ranges::transform(wanted.frame.colliders, std::back_inserter(colliders), [](const yurecheck::Capsule &value) {
        return yrc_capsule{.head = plain(value.head), .tail = plain(value.tail), .radius = value.radius};
    });
    return yrc_bone_step(bone, &frame, dt, colliders.data(), count(colliders));
}

bool agrees(const yrc_bone *bone, const BoneStep &wanted) {
    std::vector<yrc_quat> rotations(wanted.expect.rotations.size());
    std::vector<yrc_vec3> positions(wanted.expect.positions.size());
    std::vector<yrc_vec3> tails(wanted.expect_tail.size());
    const std::int32_t status =
        yrc_bone_read(bone, rotations.data(), positions.data(), count(positions), tails.data(), count(tails));
    return status == YRC_OK && same(rotations, wanted.expect.rotations) && same(positions, wanted.expect.positions) &&
           same(tails, wanted.expect_tail);
}

std::optional<std::size_t> first_mismatch(yrc_bone *bone, const BoneVector &golden, std::size_t from) {
    for (std::size_t index = from; index < golden.steps.size(); ++index) {
        const BoneStep &wanted = golden.steps.at(index);
        if (advance(bone, wanted, golden.dt) != YRC_OK || !agrees(bone, wanted)) {
            return index;
        }
    }
    return std::nullopt;
}

bool bone_matches(const std::filesystem::path &path) {
    const BoneVector golden = yurecheck::vectors::read_bone(path);
    const BoneHandle bone = made(golden);
    return bone != nullptr && !golden.steps.empty() && first_mismatch(bone.get(), golden, 0) == std::nullopt;
}

bool bone_reset_starts_from_rest(const std::filesystem::path &path) {
    const BoneVector golden = yurecheck::vectors::read_bone(path);
    const BoneHandle bone = made(golden);
    const yrc_rigid world = {
        .position = {.x = 0.0, .y = 0.0, .z = 0.0},
        .rotation = {.x = 0.0, .y = 0.0, .z = 0.0, .w = 1.0},
    };
    yrc_frame moved = {.driver = world, .center = world};
    moved.driver.position.x = 5.0;
    const yrc_frame home = {.driver = world, .center = world};
    std::vector<yrc_quat> rotations(golden.chain.size());
    std::vector<yrc_vec3> positions(golden.chain.size());
    std::vector<yrc_vec3> tails(golden.chain.size() - 1);
    const auto read = [&] {
        return yrc_bone_read(bone.get(), rotations.data(), positions.data(), count(positions), tails.data(),
                             count(tails)) == YRC_OK;
    };
    const bool away = yrc_bone_reset(bone.get(), &moved) == YRC_OK && read() && !same(tails, golden.tails.current) &&
                      positions.front().x == golden.chain.front().translation.x + 5.0;
    const bool back = yrc_bone_reset(bone.get(), &home) == YRC_OK && read() && same(tails, golden.tails.current);
    return away && back && first_mismatch(bone.get(), golden, 0) == std::nullopt;
}

bool bone_knob_changes_next_step(const std::filesystem::path &path) {
    const BoneVector golden = yurecheck::vectors::read_bone(path);
    const BoneHandle bone = made(golden);
    yrc_joint stiffer = plain(golden.chain.front());
    stiffer.stiffness += 1.0;
    yrc_joint longer = plain(golden.chain.front());
    longer.translation.y += 1.0;
    yrc_joint twisted = plain(golden.chain.front());
    twisted.rotation.w = 0.5;
    const bool refused = yrc_bone_set_joint(bone.get(), 0, &longer) == YRC_INVALID_ARGUMENT &&
                         yrc_bone_set_joint(bone.get(), 0, &twisted) == YRC_INVALID_ARGUMENT &&
                         yrc_bone_set_joint(bone.get(), count(golden.chain), &stiffer) == YRC_INVALID_ARGUMENT &&
                         yrc_bone_set_joint(bone.get(), 0, nullptr) == YRC_INVALID_ARGUMENT;
    const bool unchanged =
        advance(bone.get(), golden.steps.at(0), golden.dt) == YRC_OK && agrees(bone.get(), golden.steps.at(0));
    const bool applied = yrc_bone_set_joint(bone.get(), 0, &stiffer) == YRC_OK;
    return refused && unchanged && applied && first_mismatch(bone.get(), golden, 1) == 1;
}

bool bone_failure_keeps_state(const std::filesystem::path &path) {
    const BoneVector golden = yurecheck::vectors::read_bone(path);
    const BoneHandle bone = made(golden);
    const BoneStep &first = golden.steps.front();
    const yrc_frame frame = {.driver = plain(first.frame.driver), .center = plain(first.frame.center)};
    const std::vector<yrc_vec3> short_tails(golden.chain.size());
    std::vector<yrc_quat> rotations(golden.chain.size());
    std::vector<yrc_vec3> positions(golden.chain.size());
    std::vector<yrc_vec3> tails(golden.chain.size() - 1);
    const std::array<std::int32_t, 9> refused = {
        yrc_bone_step(bone.get(), nullptr, golden.dt, nullptr, 0),
        yrc_bone_step(bone.get(), &frame, golden.dt, nullptr, 1),
        yrc_bone_step(nullptr, &frame, golden.dt, nullptr, 0),
        yrc_bone_reset(bone.get(), nullptr),
        yrc_bone_restore(bone.get(), short_tails.data(), short_tails.data(), count(short_tails)),
        yrc_bone_restore(bone.get(), nullptr, short_tails.data(), count(tails)),
        yrc_bone_read(bone.get(), rotations.data(), positions.data(), count(positions) - 1, tails.data(), count(tails)),
        yrc_bone_read(bone.get(), rotations.data(), positions.data(), count(positions), tails.data(), count(tails) + 1),
        yrc_bone_read(bone.get(), nullptr, positions.data(), count(positions), tails.data(), count(tails)),
    };
    const bool all_refused =
        std::ranges::all_of(refused, [](std::int32_t status) { return status == YRC_INVALID_ARGUMENT; });
    return all_refused && first_mismatch(bone.get(), golden, 0) == std::nullopt;
}

bool bone_create_checks_arguments(const std::filesystem::path &path) {
    const BoneVector golden = yurecheck::vectors::read_bone(path);
    const std::vector<yrc_joint> joints = plain(golden.chain);
    yrc_bone *raw = nullptr;
    const bool other_abi = yrc_bone_create(YRC_ABI_MAJOR + 1, joints.data(), count(joints), &raw) == YRC_ABI_MISMATCH;
    const bool no_joints = yrc_bone_create(YRC_ABI_MAJOR, joints.data(), 0, &raw) == YRC_INVALID_ARGUMENT;
    const bool no_array = yrc_bone_create(YRC_ABI_MAJOR, nullptr, count(joints), &raw) == YRC_INVALID_ARGUMENT;
    const bool no_target =
        yrc_bone_create(YRC_ABI_MAJOR, joints.data(), count(joints), nullptr) == YRC_INVALID_ARGUMENT;
    yrc_bone_destroy(nullptr);
    return other_abi && no_joints && no_array && no_target && raw == nullptr && yrc_abi_major() == 1;
}

RibbonHandle made(const RibbonVector &golden) {
    std::vector<yrc_distance> constraints;
    std::ranges::transform(golden.cloth.constraints, std::back_inserter(constraints),
                           [](const yurecheck::Distance &value) {
                               return yrc_distance{
                                   .first = value.first,
                                   .second = value.second,
                                   .rest = value.rest,
                                   .compliance = value.compliance,
                               };
                           });
    const yrc_vec3 gravity = plain(golden.cloth.gravity);
    yrc_ribbon *raw = nullptr;
    const std::int32_t status =
        yrc_ribbon_create(YRC_ABI_MAJOR, golden.cloth.inverse_mass.data(), count(golden.cloth.inverse_mass),
                          constraints.data(), count(constraints), &gravity, golden.cloth.iterations, &raw);
    RibbonHandle ribbon(raw);
    const std::vector<yrc_vec3> start = plain(golden.start);
    if (status != YRC_OK || yrc_ribbon_reset(ribbon.get(), start.data(), count(start)) != YRC_OK) {
        return nullptr;
    }
    return ribbon;
}

std::int32_t advance(yrc_ribbon *ribbon, const RibbonVector &golden, std::size_t index, bool with_pins) {
    std::vector<yrc_pin> pins;
    if (with_pins) {
        std::ranges::transform(golden.frames.at(index).pins, std::back_inserter(pins), [](const yurecheck::Pin &value) {
            return yrc_pin{.index = value.index, .position = plain(value.position)};
        });
    }
    std::vector<yrc_sphere> spheres;
    std::ranges::transform(golden.spheres, std::back_inserter(spheres), [](const yurecheck::Sphere &value) {
        return yrc_sphere{.center = plain(value.center), .radius = value.radius};
    });
    return yrc_ribbon_step(ribbon, golden.dt, pins.data(), count(pins), spheres.data(), count(spheres));
}

std::optional<std::size_t> first_mismatch(yrc_ribbon *ribbon, const RibbonVector &golden) {
    std::vector<yrc_vec3> positions(golden.start.size());
    for (std::size_t index = 0; index < golden.frames.size(); ++index) {
        const bool stepped = advance(ribbon, golden, index, true) == YRC_OK &&
                             yrc_ribbon_read(ribbon, positions.data(), count(positions)) == YRC_OK;
        if (!stepped || !same(positions, golden.frames.at(index).expect)) {
            return index;
        }
    }
    return std::nullopt;
}

bool ribbon_matches(const std::filesystem::path &path) {
    const RibbonVector golden = yurecheck::vectors::read_ribbon(path);
    const RibbonHandle ribbon = made(golden);
    return ribbon != nullptr && !golden.frames.empty() && first_mismatch(ribbon.get(), golden) == std::nullopt;
}

bool ribbon_failure_keeps_state(const std::filesystem::path &path) {
    const RibbonVector golden = yurecheck::vectors::read_ribbon(path);
    const RibbonHandle ribbon = made(golden);
    std::vector<yrc_vec3> positions(golden.start.size());
    const std::array<std::int32_t, 6> refused = {
        advance(ribbon.get(), golden, 0, false),
        yrc_ribbon_step(ribbon.get(), golden.dt, nullptr, 1, nullptr, 0),
        yrc_ribbon_step(nullptr, golden.dt, nullptr, 0, nullptr, 0),
        yrc_ribbon_reset(ribbon.get(), positions.data(), count(positions) - 1),
        yrc_ribbon_read(ribbon.get(), positions.data(), count(positions) + 1),
        yrc_ribbon_read(ribbon.get(), nullptr, count(positions)),
    };
    const bool all_refused =
        std::ranges::all_of(refused, [](std::int32_t status) { return status == YRC_INVALID_ARGUMENT; });
    return all_refused && !golden.frames.front().pins.empty() && first_mismatch(ribbon.get(), golden) == std::nullopt;
}

bool ribbon_refuses_bad_dt(const std::filesystem::path &path) {
    const RibbonVector golden = yurecheck::vectors::read_ribbon(path);
    const RibbonHandle ribbon = made(golden);
    const double infinity = std::numeric_limits<double>::infinity();
    const std::array<double, 5> refused = {
        0.0, -golden.dt, std::numeric_limits<double>::quiet_NaN(), infinity, -infinity,
    };
    const bool all_refused = std::ranges::all_of(refused, [&](double dt) {
        RibbonVector changed = golden;
        changed.dt = dt;
        return advance(ribbon.get(), changed, 0, true) == YRC_INVALID_ARGUMENT;
    });
    return all_refused && first_mismatch(ribbon.get(), golden) == std::nullopt;
}

bool ribbon_create_checks_arguments(const std::filesystem::path &path) {
    const RibbonVector golden = yurecheck::vectors::read_ribbon(path);
    const std::vector<double> &weights = golden.cloth.inverse_mass;
    const yrc_vec3 gravity = plain(golden.cloth.gravity);
    const yrc_distance outside = {.first = 0, .second = count(weights), .rest = 1.0, .compliance = 0.0};
    const yrc_distance before = {.first = count(weights), .second = 0, .rest = 1.0, .compliance = 0.0};
    yrc_ribbon *raw = nullptr;
    const std::array<std::int32_t, 5> refused = {
        yrc_ribbon_create(YRC_ABI_MAJOR, weights.data(), count(weights), &outside, 1, &gravity, 1, &raw),
        yrc_ribbon_create(YRC_ABI_MAJOR, weights.data(), count(weights), &before, 1, &gravity, 1, &raw),
        yrc_ribbon_create(YRC_ABI_MAJOR, weights.data(), count(weights), nullptr, 1, &gravity, 1, &raw),
        yrc_ribbon_create(YRC_ABI_MAJOR, weights.data(), count(weights), nullptr, 0, nullptr, 1, &raw),
        yrc_ribbon_create(YRC_ABI_MAJOR, weights.data(), count(weights), nullptr, 0, &gravity, 1, nullptr),
    };
    const bool all_refused =
        std::ranges::all_of(refused, [](std::int32_t status) { return status == YRC_INVALID_ARGUMENT; });
    const bool other_abi = yrc_ribbon_create(YRC_ABI_MAJOR + 1, weights.data(), count(weights), nullptr, 0, &gravity, 1,
                                             &raw) == YRC_ABI_MISMATCH;
    yrc_ribbon_destroy(nullptr);
    return all_refused && other_abi && raw == nullptr;
}

bool bone_create_starts_from_rest(const std::filesystem::path &path) {
    const BoneVector golden = yurecheck::vectors::read_bone(path);
    const std::vector<yrc_joint> joints = plain(golden.chain);
    yrc_bone *raw = nullptr;
    const bool created = yrc_bone_create(YRC_ABI_MAJOR, joints.data(), count(joints), &raw) == YRC_OK;
    const BoneHandle bone(raw);
    std::vector<yrc_quat> rotations(joints.size());
    std::vector<yrc_vec3> positions(joints.size());
    std::vector<yrc_vec3> tails(joints.size() - 1);
    const bool read = yrc_bone_read(bone.get(), rotations.data(), positions.data(), count(positions), tails.data(),
                                    count(tails)) == YRC_OK;
    std::vector<yurecheck::Quat> rest;
    std::ranges::transform(golden.chain, std::back_inserter(rest),
                           [](const yurecheck::Joint &value) { return value.rotation; });
    const std::vector<yrc_vec3> later(positions.begin() + 1, positions.end());
    return created && read && same(tails, golden.tails.current) && same(later, golden.tails.current) &&
           same(rotations, rest) && same({positions.front()}, {golden.chain.front().translation}) &&
           first_mismatch(bone.get(), golden, 0) == std::nullopt;
}

bool ribbon_create_starts_at_origin(const std::filesystem::path &path) {
    const RibbonVector golden = yurecheck::vectors::read_ribbon(path);
    const yrc_vec3 gravity = plain(golden.cloth.gravity);
    yrc_ribbon *raw = nullptr;
    const bool created =
        yrc_ribbon_create(YRC_ABI_MAJOR, golden.cloth.inverse_mass.data(), count(golden.cloth.inverse_mass), nullptr, 0,
                          &gravity, golden.cloth.iterations, &raw) == YRC_OK;
    const RibbonHandle ribbon(raw);
    std::vector<yrc_vec3> positions(golden.start.size(), yrc_vec3{.x = 9.0, .y = 9.0, .z = 9.0});
    const bool read = yrc_ribbon_read(ribbon.get(), positions.data(), count(positions)) == YRC_OK;
    return created && read && !positions.empty() &&
           same(positions, std::vector<Vec3>(positions.size(), Vec3{.x = 0.0, .y = 0.0, .z = 0.0}));
}

bool numbers_are_fixed(const std::filesystem::path &path) {
    const bool statuses = YRC_OK == 0 && YRC_INVALID_ARGUMENT == 1 && YRC_ABI_MISMATCH == 2 && YRC_INTERNAL_ERROR == 3;
    return statuses && YRC_ABI_MAJOR == 1 && yrc_abi_major() == 1 && std::filesystem::exists(path);
}

using Case = std::pair<std::string_view, bool (*)(const std::filesystem::path &)>;

constexpr std::array<Case, 12> cases = {
    Case{"bone_create_starts_from_rest", bone_create_starts_from_rest},
    Case{"ribbon_create_starts_at_origin", ribbon_create_starts_at_origin},
    Case{"numbers_are_fixed", numbers_are_fixed},
    Case{"bone_matches", bone_matches},
    Case{"bone_reset_starts_from_rest", bone_reset_starts_from_rest},
    Case{"bone_knob_changes_next_step", bone_knob_changes_next_step},
    Case{"bone_failure_keeps_state", bone_failure_keeps_state},
    Case{"bone_create_checks_arguments", bone_create_checks_arguments},
    Case{"ribbon_matches", ribbon_matches},
    Case{"ribbon_failure_keeps_state", ribbon_failure_keeps_state},
    Case{"ribbon_refuses_bad_dt", ribbon_refuses_bad_dt},
    Case{"ribbon_create_checks_arguments", ribbon_create_checks_arguments},
};

}

int main(int argc, char **argv) {
    const std::span<char *> arguments(argv, static_cast<std::size_t>(argc));
    const std::vector<std::string_view> words(arguments.begin(), arguments.end());
    if (words.size() != 3) {
        return 1;
    }
    const bool passed = std::ranges::any_of(
        cases, [&words](const Case &entry) { return entry.first == words.at(1) && entry.second(words.at(2)); });
    return passed ? 0 : 1;
}
